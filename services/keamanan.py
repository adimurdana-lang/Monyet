import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from models.lokasi import Lokasi
from services.database import Database
from services.waktu import sekarang, sekarang_iso


class ValidasiKeamanan:
    """
    Class khusus untuk menangani validasi keamanan aplikasi:
    1. Geofencing radius area Uluwatu & Sangeh (server-side)
    2. CSRF Token
    3. Honeypot anti-bot
    4. Rate limiting per perangkat (1 laporan aktif + cooldown) & blokir perangkat prank
    5. Validasi upload foto aman (ekstensi, ukuran, dan magic bytes)

    Batas dan blokir diikat ke ID perangkat (cookie session), bukan alamat IP,
    karena wifi publik dan operator seluler (CGNAT) membuat banyak pengunjung
    berbagi satu IP. Blokir tingkat IP hanya dipakai sebagai eskalasi jika
    banyak perangkat dari IP yang sama berulah (misalnya menghapus cookie).
    """

    AREA_WISATA = {
        "uluwatu": {
            "kode": "uluwatu",
            "nama": "Pura Luhur Uluwatu",
            "pusat": Lokasi(-8.8291, 115.0849),
            "radius_meter": 1500.0,
        },
        "sangeh": {
            "kode": "sangeh",
            "nama": "Sangeh Monkey Forest",
            "pusat": Lokasi(-8.4816, 115.2066),
            "radius_meter": 1000.0,
        },
        "undiksha": {
            "kode": "undiksha",
            "nama": "Undiksha Denpasar (Sesetan)",
            "pusat": Lokasi(-8.7056, 115.2189),
            "radius_meter": 1000.0,
        },
    }

    # Titik preset untuk tombol simulasi lokasi saat pengujian/presentasi di laptop
    PRESET_SIMULASI = {
        "uluwatu_pura": {
            "label": "Uluwatu (Area Pura)",
            "lat": -8.8291,
            "lng": 115.0849,
        },
        "uluwatu_parkir": {
            "label": "Uluwatu (Area Parkir)",
            "lat": -8.8276,
            "lng": 115.0876,
        },
        "sangeh_pura": {
            "label": "Sangeh (Area Pura)",
            "lat": -8.4816,
            "lng": 115.2066,
        },
        "sangeh_gerbang": {
            "label": "Sangeh (Gerbang Masuk)",
            "lat": -8.4833,
            "lng": 115.2054,
        },
        "undiksha_auditorium": {
            "label": "Undiksha Denpasar (Auditorium)",
            "lat": -8.70595,
            "lng": 115.21865,
        },
        "undiksha_pegok": {
            "label": "Undiksha Denpasar (Lapangan Pegok)",
            "lat": -8.70525,
            "lng": 115.21944,
        },
        "luar_area": {
            "label": "Denpasar (Di Luar Area)",
            "lat": -8.6500,
            "lng": 115.2167,
        },
    }

    COOLDOWN_DETIK = 120  # Jeda 2 menit setelah laporan selesai sebelum melapor lagi
    DURASI_BLOKIR_JAM = 24
    BATAS_WARNING_BATAL = 3
    BATAS_BAN_BATAL = 5
    WINDOW_BATAL_MENIT = 60
    DURASI_BLOKIR_BATAL_JAM = 1
    BATAS_AKTIF_PER_IP = 5  # Longgar: satu IP bisa dipakai banyak pengunjung sekaligus
    BATAS_PERANGKAT_NAKAL_PER_IP = 3  # Perangkat diblokir dalam 24 jam sebelum IP ikut diblokir
    BATAS_GAGAL_LOGIN = 5
    DURASI_KUNCI_LOGIN_MENIT = 10
    SIMPAN_JEJAK_JAM = 24  # Lama ID perangkat/riwayat disimpan sebelum dibersihkan
    MAKS_UKURAN_FOTO = 10 * 1024 * 1024  # 10 MB
    EKSTENSI_FOTO = {".jpg", ".jpeg", ".png", ".webp"}

    def __init__(self, db: Database):
        self._db = db

    # ------------------------------------------
    # Login petugas (disimpan di database agar tahan restart & multi-worker)
    # ------------------------------------------

    def _batas_kunci_login(self) -> str:
        return (sekarang() - timedelta(minutes=self.DURASI_KUNCI_LOGIN_MENIT)).isoformat(
            timespec="seconds"
        )

    def cek_kunci_login(self, ip_address: str) -> tuple[bool, str | None]:
        """Mengunci login sementara selama 10 menit jika gagal >= 5 kali."""
        with self._db.get_koneksi() as conn:
            jumlah = conn.execute(
                "SELECT COUNT(*) FROM gagal_login WHERE ip_address = ? AND created_at > ?;",
                (ip_address, self._batas_kunci_login()),
            ).fetchone()[0]
        if jumlah >= self.BATAS_GAGAL_LOGIN:
            return False, "Terlalu banyak percobaan. Coba lagi dalam beberapa menit."
        return True, None

    def catat_gagal_login(self, ip_address: str) -> None:
        with self._db.get_koneksi() as conn:
            conn.execute(
                "INSERT INTO gagal_login (ip_address, created_at) VALUES (?, ?);",
                (ip_address, sekarang_iso()),
            )

    def reset_gagal_login(self, ip_address: str) -> None:
        with self._db.get_koneksi() as conn:
            conn.execute("DELETE FROM gagal_login WHERE ip_address = ?;", (ip_address,))

    # ------------------------------------------
    # Geofencing, CSRF, honeypot
    # ------------------------------------------

    def deteksi_area(self, lokasi: Lokasi) -> dict | None:
        """Mengecek apakah koordinat masuk dalam radius Uluwatu atau Sangeh."""
        for info in self.AREA_WISATA.values():
            jarak = lokasi.hitung_jarak_ke(info["pusat"])
            if jarak <= info["radius_meter"]:
                return {
                    "kode": info["kode"],
                    "nama": info["nama"],
                    "jarak_pusat": jarak,
                }
        return None

    @staticmethod
    def buat_csrf_token() -> str:
        return secrets.token_hex(24)

    @staticmethod
    def buat_perangkat_id() -> str:
        return secrets.token_hex(16)

    @staticmethod
    def cek_csrf(token_form: str | None, token_session: str | None) -> bool:
        if not token_form or not token_session:
            return False
        return secrets.compare_digest(token_form, token_session)

    @staticmethod
    def cek_honeypot(nilai_field: str | None) -> bool:
        """Jika field tersembunyi terisi, kemungkinan besar adalah bot."""
        return not (nilai_field and nilai_field.strip())

    # ------------------------------------------
    # Blokir & batas laporan
    # ------------------------------------------

    def cek_blokir(self, perangkat_id: str, ip_address: str) -> tuple[bool, str | None]:
        """
        Mengembalikan (aman, pesan_error).
        Baris dengan perangkat_id hanya memblokir perangkat itu; baris tanpa
        perangkat_id adalah blokir tingkat IP (eskalasi atau data lama).
        """
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                """
                SELECT alasan, blocked_until
                FROM blokir_ip
                WHERE blocked_until > ?
                  AND (
                        (perangkat_id IS NOT NULL AND perangkat_id = ?)
                     OR (perangkat_id IS NULL AND ip_address = ?)
                  )
                ORDER BY id DESC
                LIMIT 1;
                """,
                (sekarang_iso(), perangkat_id, ip_address),
            ).fetchone()

        if row:
            return (
                False,
                f"Akses pelaporan perangkat Anda diblokir sementara hingga {row['blocked_until'].replace('T', ' ')} "
                f"karena: {row['alasan']}.",
            )
        return True, None

    def cek_batas_laporan(
        self, perangkat_id: str, ip_address: str
    ) -> tuple[bool, str | None, int | None]:
        """
        Mencegah spam:
        - Maksimal 1 laporan aktif (menunggu / diproses) per perangkat.
        - Maksimal BATAS_AKTIF_PER_IP laporan aktif per IP (rem kasar untuk bot).
        - Cooldown singkat setelah laporan perangkat ini selesai.
        Mengembalikan (aman, pesan_error, id_laporan_aktif_milik_perangkat_ini).
        id hanya diisi jika laporan itu memang dibuat oleh perangkat yang sama.
        """
        with self._db.get_koneksi() as conn:
            aktif = conn.execute(
                """
                SELECT id FROM laporan
                WHERE perangkat_id = ? AND status IN ('menunggu', 'diproses')
                ORDER BY id DESC
                LIMIT 1;
                """,
                (perangkat_id,),
            ).fetchone()

            if aktif:
                return (
                    False,
                    "Anda masih memiliki laporan yang sedang ditangani. Silakan pantau status laporan Anda.",
                    aktif["id"],
                )

            aktif_ip = conn.execute(
                """
                SELECT COUNT(*) FROM laporan
                WHERE ip_pelapor = ? AND status IN ('menunggu', 'diproses');
                """,
                (ip_address,),
            ).fetchone()[0]

            if aktif_ip >= self.BATAS_AKTIF_PER_IP:
                return (
                    False,
                    "Terlalu banyak laporan aktif dari jaringan ini. Coba lagi sebentar lagi.",
                    None,
                )

            terakhir = conn.execute(
                """
                SELECT selesai_at FROM log_selesai
                WHERE perangkat_id = ?
                ORDER BY id DESC
                LIMIT 1;
                """,
                (perangkat_id,),
            ).fetchone()

        if terakhir:
            waktu_terakhir = datetime.fromisoformat(terakhir["selesai_at"])
            selisih = (sekarang() - waktu_terakhir).total_seconds()
            if selisih < self.COOLDOWN_DETIK:
                sisa = int(self.COOLDOWN_DETIK - selisih)
                return (
                    False,
                    f"Mohon tunggu {sisa} detik sebelum mengirim laporan baru.",
                    None,
                )

        return True, None, None

    def _simpan_blokir(
        self,
        ip_address: str,
        perangkat_id: str | None,
        area_wisata: str | None,
        alasan: str,
        durasi_jam: int,
    ) -> None:
        mulai = sekarang()
        sampai = mulai + timedelta(hours=durasi_jam)
        with self._db.get_koneksi() as conn:
            conn.execute(
                """
                INSERT INTO blokir_ip (ip_address, perangkat_id, area_wisata, alasan, blocked_until, created_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    ip_address,
                    perangkat_id,
                    area_wisata,
                    alasan,
                    sampai.isoformat(timespec="seconds"),
                    mulai.isoformat(timespec="seconds"),
                ),
            )

    def blokir_perangkat(
        self,
        perangkat_id: str | None,
        ip_address: str,
        area_wisata: str | None,
        alasan: str,
        durasi_jam: int | None = None,
    ) -> None:
        """
        Memblokir satu perangkat. Jika laporan lama tidak punya ID perangkat,
        jatuh ke blokir IP seperti perilaku sebelumnya.
        Jika sudah banyak perangkat dari IP yang sama diblokir, IP ikut diblokir.
        """
        jam = durasi_jam if durasi_jam is not None else self.DURASI_BLOKIR_JAM
        self._simpan_blokir(ip_address, perangkat_id, area_wisata, alasan, jam)
        if not perangkat_id:
            return

        batas_waktu = (sekarang() - timedelta(hours=24)).isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            jumlah_perangkat = conn.execute(
                """
                SELECT COUNT(DISTINCT perangkat_id) FROM blokir_ip
                WHERE ip_address = ? AND perangkat_id IS NOT NULL AND created_at > ?;
                """,
                (ip_address, batas_waktu),
            ).fetchone()[0]
            sudah_blokir_ip = conn.execute(
                """
                SELECT 1 FROM blokir_ip
                WHERE ip_address = ? AND perangkat_id IS NULL AND blocked_until > ?
                LIMIT 1;
                """,
                (ip_address, sekarang_iso()),
            ).fetchone()

        if jumlah_perangkat >= self.BATAS_PERANGKAT_NAKAL_PER_IP and not sudah_blokir_ip:
            self._simpan_blokir(
                ip_address,
                None,
                area_wisata,
                f"{jumlah_perangkat} perangkat dari jaringan ini diblokir dalam 24 jam",
                self.DURASI_BLOKIR_JAM,
            )

    def catat_pembatalan(self, perangkat_id: str | None, ip_address: str) -> None:
        with self._db.get_koneksi() as conn:
            conn.execute(
                "INSERT INTO riwayat_batal (ip_address, perangkat_id, created_at) VALUES (?, ?, ?);",
                (ip_address, perangkat_id, sekarang_iso()),
            )

    def hitung_pembatalan_terakhir(self, perangkat_id: str | None, ip_address: str) -> int:
        batas_waktu = (
            sekarang() - timedelta(minutes=self.WINDOW_BATAL_MENIT)
        ).isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            if perangkat_id:
                jumlah = conn.execute(
                    "SELECT COUNT(*) FROM riwayat_batal WHERE perangkat_id = ? AND created_at > ?;",
                    (perangkat_id, batas_waktu),
                ).fetchone()[0]
            else:
                jumlah = conn.execute(
                    "SELECT COUNT(*) FROM riwayat_batal WHERE ip_address = ? AND created_at > ?;",
                    (ip_address, batas_waktu),
                ).fetchone()[0]
        return int(jumlah)

    def evaluasi_pembatalan(
        self, perangkat_id: str | None, ip_address: str, area_wisata: str | None = None
    ) -> tuple[str, str]:
        jumlah = self.hitung_pembatalan_terakhir(perangkat_id, ip_address)
        if jumlah >= self.BATAS_BAN_BATAL:
            self.blokir_perangkat(
                perangkat_id,
                ip_address,
                area_wisata,
                f"Membuat dan membatalkan laporan {jumlah}x dalam {self.WINDOW_BATAL_MENIT} menit",
                durasi_jam=self.DURASI_BLOKIR_BATAL_JAM,
            )
            return (
                "error",
                f"Perangkatmu diblokir sementara selama {self.DURASI_BLOKIR_BATAL_JAM} jam "
                f"karena membatalkan laporan {jumlah} kali dalam {self.WINDOW_BATAL_MENIT} menit.",
            )
        if jumlah >= self.BATAS_WARNING_BATAL:
            sisa = self.BATAS_BAN_BATAL - jumlah
            return (
                "warning",
                f"Peringatan ({jumlah}/{self.BATAS_BAN_BATAL}): membatalkan laporan {sisa} kali lagi "
                f"dalam {self.WINDOW_BATAL_MENIT} menit akan membuat perangkatmu diblokir sementara.",
            )
        return "sukses", "Laporan dibatalkan."

    def bersihkan_data_kedaluwarsa(self) -> None:
        """Menghapus jejak perangkat/IP yang sudah tidak diperlukan (privasi pengunjung)."""
        batas = (sekarang() - timedelta(hours=self.SIMPAN_JEJAK_JAM)).isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            conn.execute(
                """
                UPDATE log_selesai SET ip_pelapor = '', perangkat_id = NULL
                WHERE selesai_at < ? AND (ip_pelapor != '' OR perangkat_id IS NOT NULL);
                """,
                (batas,),
            )
            conn.execute("DELETE FROM riwayat_batal WHERE created_at < ?;", (batas,))
            conn.execute("DELETE FROM gagal_login WHERE created_at < ?;", (batas,))
            conn.execute("DELETE FROM blokir_ip WHERE blocked_until < ?;", (sekarang_iso(),))

    # ------------------------------------------
    # Upload foto
    # ------------------------------------------

    def validasi_dan_simpan_foto(
        self, file_storage, folder_upload: Path
    ) -> tuple[str | None, str | None]:
        """
        Memvalidasi ekstensi, ukuran, dan header biner (magic bytes) foto,
        lalu menyimpannya dengan nama acak (UUID).
        Mengembalikan (nama_file_tersimpan, pesan_error).
        """
        if not file_storage or not file_storage.filename:
            return None, None

        ekstensi = Path(file_storage.filename).suffix.lower()
        if ekstensi not in self.EKSTENSI_FOTO:
            return None, "Format foto harus JPG, JPEG, PNG, atau WEBP."

        konten = file_storage.read(self.MAKS_UKURAN_FOTO + 1)
        if len(konten) > self.MAKS_UKURAN_FOTO:
            return None, "Ukuran foto terlalu besar (maksimal 10 MB)."

        if not self._cek_magic_bytes_gambar(konten):
            return None, "File yang diunggah bukan gambar yang valid."

        folder_upload.mkdir(parents=True, exist_ok=True)
        nama_aman = f"{uuid.uuid4().hex}{ekstensi}"
        (folder_upload / nama_aman).write_bytes(konten)
        return nama_aman, None

    @staticmethod
    def _cek_magic_bytes_gambar(data: bytes) -> bool:
        if len(data) < 12:
            return False
        is_jpeg = data.startswith(b"\xff\xd8\xff")
        is_png = data.startswith(b"\x89PNG\r\n\x1a\n")
        is_webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        return is_jpeg or is_png or is_webp
