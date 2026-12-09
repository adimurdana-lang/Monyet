import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from models.lokasi import Lokasi
from services.database import Database


class ValidasiKeamanan:
    """
    Class khusus untuk menangani validasi keamanan aplikasi:
    1. Geofencing radius area Uluwatu & Sangeh (server-side)
    2. CSRF Token
    3. Honeypot anti-bot
    4. Rate limiting (1 laporan aktif + cooldown) & blokir IP prank
    5. Validasi upload foto aman (ekstensi, ukuran, dan magic bytes)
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
    MAKS_UKURAN_FOTO = 10 * 1024 * 1024  # 10 MB
    EKSTENSI_FOTO = {".jpg", ".jpeg", ".png", ".webp"}

    def __init__(self, db: Database):
        self._db = db
        self._gagal_login: dict[str, list[datetime]] = {}

    def _riwayat_gagal_login(self, ip_address: str) -> list[datetime]:
        batas_waktu = datetime.now() - timedelta(minutes=10)
        return [
            t for t in self._gagal_login.get(ip_address, []) if t > batas_waktu
        ]

    def cek_kunci_login(self, ip_address: str) -> tuple[bool, str | None]:
        """Mengunci login sementara selama 10 menit jika gagal >= 5 kali."""
        riwayat = self._riwayat_gagal_login(ip_address)
        if riwayat:
            self._gagal_login[ip_address] = riwayat
        else:
            self._gagal_login.pop(ip_address, None)

        if len(riwayat) >= 5:
            return False, "Terlalu banyak percobaan. Coba lagi dalam beberapa menit."
        return True, None

    def catat_gagal_login(self, ip_address: str) -> None:
        riwayat = self._riwayat_gagal_login(ip_address)
        riwayat.append(datetime.now())
        self._gagal_login[ip_address] = riwayat

    def reset_gagal_login(self, ip_address: str) -> None:
        self._gagal_login.pop(ip_address, None)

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
    def cek_csrf(token_form: str | None, token_session: str | None) -> bool:
        if not token_form or not token_session:
            return False
        return secrets.compare_digest(token_form, token_session)

    @staticmethod
    def cek_honeypot(nilai_field: str | None) -> bool:
        """Jika field tersembunyi terisi, kemungkinan besar adalah bot."""
        return not (nilai_field and nilai_field.strip())

    def cek_blokir_ip(self, ip_address: str) -> tuple[bool, str | None]:
        """Mengembalikan (aman: bool, pesan_error: str | None)."""
        sekarang = datetime.now().isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                """
                SELECT alasan, blocked_until
                FROM blokir_ip
                WHERE ip_address = ? AND blocked_until > ?
                ORDER BY id DESC
                LIMIT 1;
                """,
                (ip_address, sekarang),
            ).fetchone()

        if row:
            return (
                False,
                f"Akses pelaporan perangkat Anda diblokir sementara hingga {row['blocked_until'].replace('T', ' ')} "
                f"karena: {row['alasan']}.",
            )
        return True, None

    def cek_batas_laporan(self, ip_address: str) -> tuple[bool, str | None, int | None]:
        """
        Mencegah spam:
        - Maksimal 1 laporan aktif (menunggu / diproses) per IP.
        - Cooldown singkat setelah laporan selesai.
        Mengembalikan (aman, pesan_error, id_laporan_aktif).
        """
        with self._db.get_koneksi() as conn:
            aktif = conn.execute(
                """
                SELECT id FROM laporan
                WHERE ip_pelapor = ? AND status IN ('menunggu', 'diproses')
                ORDER BY id DESC
                LIMIT 1;
                """,
                (ip_address,),
            ).fetchone()

            if aktif:
                return (
                    False,
                    "Anda masih memiliki laporan yang sedang ditangani. Silakan pantau status laporan Anda.",
                    aktif["id"],
                )

            terakhir = conn.execute(
                """
                SELECT selesai_at FROM log_selesai
                WHERE ip_pelapor = ?
                ORDER BY id DESC
                LIMIT 1;
                """,
                (ip_address,),
            ).fetchone()

        if terakhir:
            waktu_terakhir = datetime.fromisoformat(terakhir["selesai_at"])
            selisih = (datetime.now() - waktu_terakhir).total_seconds()
            if selisih < self.COOLDOWN_DETIK:
                sisa = int(self.COOLDOWN_DETIK - selisih)
                return (
                    False,
                    f"Mohon tunggu {sisa} detik sebelum mengirim laporan baru.",
                    None,
                )

        return True, None, None

    def blokir_ip_sementara(
        self, ip_address: str, alasan: str, durasi_jam: int | None = None
    ) -> None:
        sekarang = datetime.now()
        jam = durasi_jam if durasi_jam is not None else self.DURASI_BLOKIR_JAM
        sampai = sekarang + timedelta(hours=jam)
        with self._db.get_koneksi() as conn:
            conn.execute(
                """
                INSERT INTO blokir_ip (ip_address, alasan, blocked_until, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (
                    ip_address,
                    alasan,
                    sampai.isoformat(timespec="seconds"),
                    sekarang.isoformat(timespec="seconds"),
                ),
            )

    def catat_pembatalan(self, ip_address: str) -> None:
        sekarang = datetime.now().isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            conn.execute(
                "INSERT INTO riwayat_batal (ip_address, created_at) VALUES (?, ?);",
                (ip_address, sekarang),
            )

    def hitung_pembatalan_terakhir(self, ip_address: str) -> int:
        batas_waktu = (
            datetime.now() - timedelta(minutes=self.WINDOW_BATAL_MENIT)
        ).isoformat(timespec="seconds")
        with self._db.get_koneksi() as conn:
            jumlah = conn.execute(
                """
                SELECT COUNT(*) FROM riwayat_batal
                WHERE ip_address = ? AND created_at > ?;
                """,
                (ip_address, batas_waktu),
            ).fetchone()[0]
        return int(jumlah)

    def evaluasi_pembatalan(self, ip_address: str) -> tuple[str, str]:
        jumlah = self.hitung_pembatalan_terakhir(ip_address)
        if jumlah >= self.BATAS_BAN_BATAL:
            self.blokir_ip_sementara(
                ip_address,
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
