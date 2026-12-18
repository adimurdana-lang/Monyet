import math
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from werkzeug.security import check_password_hash

from models.laporan import Laporan
from models.lokasi import Lokasi
from models.user import Pawang, Pelapor
from services.database import Database
from services.i18n import ambil_teks, terjemahkan_nilai
from services.keamanan import ValidasiKeamanan
from services.notifikasi import Notifikasi
from services.waktu import sekarang, sekarang_iso


class SistemPawang:
    """
    Class layanan utama (Service/Controller logic) yang mengoordinasikan:
    - Pencarian pawang terdekat (ala Gojek) di Uluwatu / Sangeh
    - Pembuatan dan pembaruan status laporan
    - Autentikasi dan aksi pawang di lapangan
    """

    def __init__(
        self,
        db: Database,
        keamanan: ValidasiKeamanan,
        upload_dir: Path | None = None,
        notifikasi: Notifikasi | None = None,
    ):
        self._db = db
        self._keamanan = keamanan
        self._upload_dir = upload_dir
        self._notifikasi = notifikasi

    def _hapus_file_foto(self, foto_filename: str | None) -> None:
        if not foto_filename or not self._upload_dir:
            return
        for nama in Laporan.parse_daftar_foto(foto_filename):
            target = self._upload_dir / nama
            if target.exists() and target.is_file():
                target.unlink(missing_ok=True)

    PAWANG_GPS_AKTIF_MENIT = 5
    AUTO_REASSIGN_DETIK = 120
    BATAS_MENUNGGU_JAM = 6  # Laporan 'menunggu' lebih lama dari ini ditutup otomatis
    BATAS_SABAR_MENIT = 20  # Setelah ini pelapor boleh minta pawang lain / batal tanpa catatan
    # Petugas 'tersedia' yang tidak terdengar kabarnya dianggap tidak bertugas lagi. Dengan
    # notifikasi aktif aplikasinya memang boleh ditutup, jadi batasnya kira-kira satu hari kerja.
    BATAS_TANPA_KABAR = timedelta(minutes=3)
    BATAS_TANPA_KABAR_NOTIF = timedelta(hours=12)
    BATAS_TUGAS_TANPA_KABAR = timedelta(minutes=45)
    JEDA_CATAT_HADIR_DETIK = 30

    @staticmethod
    def _waktu_lalu(selisih: timedelta) -> str:
        return (sekarang() - selisih).isoformat(timespec="seconds")

    @staticmethod
    def gps_masih_aktif(gps_updated_at: str | None) -> bool:
        """Mengembalikan True jika pawang mengirim GPS asli dalam 5 menit terakhir."""
        if not gps_updated_at:
            return False
        try:
            waktu = datetime.fromisoformat(gps_updated_at)
        except ValueError:
            return False
        return (sekarang() - waktu).total_seconds() <= SistemPawang.PAWANG_GPS_AKTIF_MENIT * 60

    @staticmethod
    def _row_ke_pawang(row) -> Pawang:
        gps_at = row["gps_updated_at"] if "gps_updated_at" in row.keys() else None
        return Pawang(
            user_id=row["id"],
            nama=row["nama"],
            username=row["username"],
            area_tugas=row["area_tugas"],
            posisi=Lokasi(row["lat"], row["lng"]),
            status=row["status"],
            pos_jaga=row["pos_jaga"],
            gps_updated_at=gps_at,
        )

    @staticmethod
    def _row_ke_laporan(row) -> Laporan:
        nama_pelapor = (
            row["nama_pelapor"]
            if "nama_pelapor" in row.keys() and row["nama_pelapor"]
            else "Pengunjung"
        )
        return Laporan(
            laporan_id=row["id"],
            area_wisata=row["area_wisata"],
            nama_pelapor=nama_pelapor,
            jenis_barang=row["jenis_barang"],
            warna_baju=row["warna_baju"],
            ciri_pakaian=row["ciri_pakaian"] or "",
            lokasi_kejadian=Lokasi(row["lat"], row["lng"]),
            ip_pelapor=row["ip_pelapor"],
            catatan=row["catatan"] or "",
            foto_filename=row["foto_filename"],
            status=row["status"],
            id_pawang=row["id_pawang"],
            jarak_pawang=row["jarak_pawang"],
            perangkat_id=row["perangkat_id"],
        )

    def ambil_semua_pawang(self, area: str | None = None) -> list[Pawang]:
        with self._db.get_koneksi() as conn:
            if area:
                rows = conn.execute(
                    "SELECT * FROM pawang WHERE area_tugas = ? ORDER BY id ASC;",
                    (area.lower(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM pawang ORDER BY id ASC;").fetchall()
        return [self._row_ke_pawang(r) for r in rows]

    def pawang_boleh_ditampilkan(
        self, pawang: Pawang, lokasi_pelapor: Lokasi, area: str
    ) -> tuple[bool, float]:
        """
        Lokasi pawang hanya boleh diungkap ke pelapor jika:
        1. Pawang aktif (bukan offline)
        2. Posisi pawang berada di dalam radius area yang didaftarkan
        3. Posisi pelapor dekat dengan pawang (<= radius area tersebut)
        """
        jarak = pawang.posisi.hitung_jarak_ke(lokasi_pelapor)
        if pawang.status == Pawang.STATUS_OFFLINE:
            return False, jarak
        if not self._keamanan.dalam_area_terdaftar(pawang.posisi, area):
            return False, jarak
        if jarak > self._keamanan.jarak_maks_reveal(area):
            return False, jarak
        return True, jarak

    def cari_pawang_terdekat(
        self, lokasi_pelapor: Lokasi, area: str
    ) -> tuple[Pawang | None, float | None]:
        """
        Mencari 1 pawang berstatus 'tersedia' yang dekat dan berada di dalam area terdaftar.
        Jika ada pawang yang sedang berbagi GPS live (mis. perangkat testing nyata),
        pawang dengan GPS live diprioritaskan agar pelacakan OTW mengikuti petugas asli.
        """
        daftar_pawang = self.ambil_semua_pawang(area=area)
        tersedia = [
            p
            for p in daftar_pawang
            if p.is_tersedia() and self.pawang_boleh_ditampilkan(p, lokasi_pelapor, area)[0]
        ]
        if not tersedia:
            return None, None

        live = [p for p in tersedia if self.gps_masih_aktif(p.gps_updated_at)]
        pool = live if live else tersedia
        kandidat = [(p, p.posisi.hitung_jarak_ke(lokasi_pelapor)) for p in pool]
        kandidat.sort(key=lambda item: item[1])
        return kandidat[0]

    def perbarui_lokasi_pawang(self, pawang: Pawang, lokasi: Lokasi) -> dict:
        """
        Menyimpan koordinat GPS live dari perangkat petugas dan memperbarui
        jarak laporan aktifnya tanpa mengubah updated_at agar dashboard tidak reload.
        Jika petugas keluar dari area tugasnya, laporan berstatus 'menunggu' miliknya
        otomatis dilepas agar tidak mengikat atau membocorkan posisi luar area.
        """
        waktu = sekarang_iso()
        pawang.perbarui_posisi(lokasi, waktu)
        dalam_area = self._keamanan.dalam_area_terdaftar(lokasi, pawang.area_tugas)

        jarak_aktif = None
        with self._db.get_koneksi() as conn:
            conn.execute(
                "UPDATE pawang SET lat = ?, lng = ?, gps_updated_at = ? WHERE id = ?;",
                (lokasi.lat, lokasi.lng, waktu, pawang.id),
            )
            aktif = conn.execute(
                """
                SELECT id, lat, lng, status
                FROM laporan
                WHERE id_pawang = ? AND status IN ('menunggu', 'diproses');
                """,
                (pawang.id,),
            ).fetchall()
            for row in aktif:
                jarak_baru = lokasi.hitung_jarak_ke(Lokasi(row["lat"], row["lng"]))
                conn.execute(
                    "UPDATE laporan SET jarak_pawang = ? WHERE id = ?;",
                    (jarak_baru, row["id"]),
                )
                if row["status"] == Laporan.STATUS_DIPROSES or jarak_aktif is None:
                    jarak_aktif = jarak_baru

        if not dalam_area:
            self.alihkan_laporan_menunggu_dari_pawang(pawang.id)

        return {
            "ok": True,
            "lat": lokasi.lat,
            "lng": lokasi.lng,
            "gps_updated_at": waktu,
            "dalam_area": dalam_area,
            "jarak_aktif": jarak_aktif,
        }

    def matikan_gps_pawang(self, pawang_id: int) -> None:
        """Menandai GPS live petugas tidak lagi aktif saat petugas logout."""
        with self._db.get_koneksi() as conn:
            conn.execute(
                "UPDATE pawang SET gps_updated_at = NULL WHERE id = ?;",
                (pawang_id,),
            )

    def mulai_bertugas(self, pawang: Pawang) -> None:
        """Setelah offline, petugas mulai lagi dari pos jaga (bukan posisi GPS terakhir)."""
        with self._db.get_koneksi() as conn:
            conn.execute(
                "UPDATE pawang SET terakhir_aktif = ? WHERE id = ?;", (sekarang_iso(), pawang.id)
            )
        if pawang.status != Pawang.STATUS_OFFLINE:
            return
        if self.sedang_menangani_laporan(pawang.id):
            self.ubah_status_pawang(pawang, Pawang.STATUS_SIBUK)
            return
        pos_awal = self._db.koordinat_pos_awal(pawang.username)
        if pos_awal:
            with self._db.get_koneksi() as conn:
                conn.execute(
                    "UPDATE pawang SET lat = ?, lng = ? WHERE id = ?;", (*pos_awal, pawang.id)
                )
        self.ubah_status_pawang(pawang, Pawang.STATUS_TERSEDIA)

    def selesai_bertugas(self, pawang: Pawang) -> None:
        """Saat logout: GPS dimatikan dan laporan yang menunggu dialihkan ke petugas lain."""
        self.matikan_gps_pawang(pawang.id)
        self.ubah_status_pawang(pawang, Pawang.STATUS_OFFLINE)

    def catat_kehadiran(self, pawang_id: int) -> None:
        """Dipanggil di setiap request petugas: tanda bahwa aplikasinya masih terbuka."""
        with self._db.get_koneksi() as conn:
            row = conn.execute("SELECT * FROM pawang WHERE id = ?;", (pawang_id,)).fetchone()
        if not row:
            return
        if row["status"] == Pawang.STATUS_OFFLINE:
            self.mulai_bertugas(self._row_ke_pawang(row))
            return
        batas = self._waktu_lalu(timedelta(seconds=self.JEDA_CATAT_HADIR_DETIK))
        if not row["terakhir_aktif"] or row["terakhir_aktif"] < batas:
            with self._db.get_koneksi() as conn:
                conn.execute(
                    "UPDATE pawang SET terakhir_aktif = ? WHERE id = ?;", (sekarang_iso(), pawang_id)
                )

    def rapikan_antrean(self) -> None:
        """Membereskan hal yang lewat batas waktu. Ikut berjalan di request siapa pun."""
        self._lepas_tugas_pawang_hilang()
        self._istirahatkan_pawang_hilang()
        self._tutup_laporan_basi()

    def _lepas_tugas_pawang_hilang(self) -> None:
        batas = self._waktu_lalu(self.BATAS_TUGAS_TANPA_KABAR)
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT l.* FROM laporan l
                JOIN pawang p ON p.id = l.id_pawang
                WHERE l.status = 'diproses' AND l.updated_at < ?
                  AND COALESCE(p.terakhir_aktif, '') < ?;
                """,
                (batas, batas),
            ).fetchall()
        for row in rows:
            self._lepas_tugas(row, Pawang.STATUS_OFFLINE)

    def _lepas_tugas(self, row, status_pawang: str) -> bool:
        """Mengembalikan laporan 'diproses' ke antrean lalu mencarikan pawang lain."""
        laporan = self._row_ke_laporan(row)
        laporan.lepaskan()
        with self._db.get_koneksi() as conn:
            cursor = conn.execute(
                """
                UPDATE laporan SET status = ?, updated_at = ?
                WHERE id = ? AND status = 'diproses' AND id_pawang = ?;
                """,
                (laporan.status, sekarang_iso(), laporan.id, laporan.id_pawang),
            )
        if cursor.rowcount == 0:
            return False
        self._beri_tahu(laporan.id_pawang, row, "push_lepas_judul", "push_lepas_isi")
        self.alihkan_laporan_menunggu_dari_pawang(laporan.id_pawang)
        pawang = self.ambil_pawang_by_id(laporan.id_pawang)
        if pawang and pawang.status == Pawang.STATUS_SIBUK:
            self.ubah_status_pawang(pawang, status_pawang)
        return True

    def _istirahatkan_pawang_hilang(self) -> None:
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT * FROM pawang p
                WHERE status = 'tersedia' AND terakhir_aktif IS NOT NULL
                  AND terakhir_aktif < CASE
                        WHEN EXISTS (SELECT 1 FROM langganan_notif n WHERE n.pawang_id = p.id)
                        THEN ? ELSE ? END;
                """,
                (
                    self._waktu_lalu(self.BATAS_TANPA_KABAR_NOTIF),
                    self._waktu_lalu(self.BATAS_TANPA_KABAR),
                ),
            ).fetchall()
        for row in rows:
            self.selesai_bertugas(self._row_ke_pawang(row))

    def _beri_tahu(self, pawang_id: int | None, row, kunci_judul: str, kunci_isi: str) -> None:
        """Notifikasi ke HP pawang. Sengaja tanpa nama dan koordinat pelapor."""
        if not self._notifikasi or not pawang_id:
            return
        nomor, warna = Laporan.nomor_angkat(row["id"]), Laporan.warna_angkat(row["id"])

        def buat_pesan(lang: str) -> dict:
            t = ambil_teks(lang)
            isian = {
                "{barang}": terjemahkan_nilai(row["jenis_barang"], lang),
                "{n}": str(nomor),
                "{warna}": terjemahkan_nilai(warna, lang).lower(),
                "{d}": str(round(row["jarak_pawang"] or 0)),
            }

            def isi(teks: str) -> str:
                for tanda, nilai in isian.items():
                    teks = teks.replace(tanda, nilai)
                return teks

            return {
                "judul": isi(t[kunci_judul]),
                "isi": isi(t[kunci_isi]),
                "url": "/petugas/dashboard",
                "tag": f"laporan-{row['id']}",
            }

        self._notifikasi.kirim(pawang_id, buat_pesan)

    def _beri_tahu_tugas_baru(self, laporan_id: int) -> None:
        with self._db.get_koneksi() as conn:
            row = conn.execute("SELECT * FROM laporan WHERE id = ?;", (laporan_id,)).fetchone()
        if row:
            self._beri_tahu(row["id_pawang"], row, "push_baru_judul", "push_baru_isi")

    @classmethod
    def sudah_terlalu_lama(cls, row) -> bool:
        """True jika pelapor sudah menunggu di luar batas wajar, jadi bukan salahnya bila mundur."""
        mulai = "updated_at" if row["status"] == Laporan.STATUS_DIPROSES else "created_at"
        return row[mulai] < cls._waktu_lalu(timedelta(minutes=cls.BATAS_SABAR_MENIT))

    def minta_pawang_lain(self, laporan_id: int) -> bool:
        with self._db.get_koneksi() as conn:
            row = conn.execute("SELECT * FROM laporan WHERE id = ?;", (laporan_id,)).fetchone()
        if not row or row["status"] != Laporan.STATUS_DIPROSES or not self.sudah_terlalu_lama(row):
            return False
        return self._lepas_tugas(row, Pawang.STATUS_TERSEDIA)

    def _tutup_laporan_basi(self) -> None:
        """Menutup laporan 'menunggu' yang terlalu lama agar antrean tidak menumpuk selamanya."""
        batas = self._waktu_lalu(timedelta(hours=self.BATAS_MENUNGGU_JAM))
        with self._db.get_koneksi() as conn:
            basi = conn.execute(
                "SELECT * FROM laporan WHERE status = 'menunggu' AND created_at < ?;",
                (batas,),
            ).fetchall()
        for row in basi:
            with self._db.get_koneksi() as conn:
                terhapus = self._hapus_laporan(conn, row)
                if terhapus:
                    self._catat_riwayat(conn, row, Laporan.STATUS_KEDALUWARSA)
            if terhapus:
                self._hapus_file_foto(row["foto_filename"])

    def buat_laporan(
        self,
        pelapor: Pelapor,
        area_wisata: str,
        jenis_barang: str,
        catatan: str,
        lokasi: Lokasi,
        foto_filename: str | None = None,
        lokasi_manual: bool = False,
    ) -> Laporan | None:
        """Menyimpan laporan baru. None jika perangkat ini ternyata sudah punya laporan aktif."""
        laporan = Laporan(
            area_wisata=area_wisata,
            nama_pelapor=pelapor.nama,
            jenis_barang=jenis_barang,
            warna_baju=pelapor.warna_baju,
            ciri_pakaian=pelapor.ciri_pakaian,
            lokasi_kejadian=lokasi,
            ip_pelapor=pelapor.ip_address,
            catatan=catatan,
            foto_filename=foto_filename,
            perangkat_id=pelapor.perangkat_id,
        )

        self._keamanan.bersihkan_data_kedaluwarsa()

        pawang_terdekat, jarak = self.cari_pawang_terdekat(lokasi, area_wisata)
        if pawang_terdekat is not None and jarak is not None:
            laporan.tugaskan_pawang(pawang_terdekat.id, jarak)

        waktu = sekarang_iso()
        with self._db.get_koneksi() as conn:
            # Cek + simpan dalam satu perintah agar dua kiriman bersamaan tidak lolos keduanya.
            cursor = conn.execute(
                """
                INSERT INTO laporan (
                    area_wisata, nama_pelapor, jenis_barang, warna_baju, ciri_pakaian, catatan,
                    foto_filename, lat, lng, pelapor_gps_updated_at, lokasi_manual, ip_pelapor,
                    perangkat_id, id_pawang, jarak_pawang, status, created_at, updated_at
                )
                SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM laporan
                    WHERE perangkat_id = ? AND status IN ('menunggu', 'diproses')
                );
                """,
                (
                    laporan.area_wisata,
                    laporan.nama_pelapor,
                    laporan.jenis_barang,
                    laporan.warna_baju,
                    laporan.ciri_pakaian,
                    laporan.catatan,
                    laporan.foto_filename,
                    laporan.lokasi_kejadian.lat,
                    laporan.lokasi_kejadian.lng,
                    waktu,
                    int(lokasi_manual),
                    laporan.ip_pelapor,
                    laporan.perangkat_id,
                    laporan.id_pawang,
                    laporan.jarak_pawang,
                    laporan.status,
                    waktu,
                    waktu,
                    laporan.perangkat_id,
                ),
            )
        if cursor.rowcount == 0:
            self._hapus_file_foto(foto_filename)
            return None
        laporan.id = cursor.lastrowid
        self._beri_tahu_tugas_baru(laporan.id)
        return laporan

    def perbarui_lokasi_pelapor(self, laporan_id: int, lokasi: Lokasi) -> dict | None:
        """
        Memperbarui koordinat GPS live dari pelapor saat pelapor berpindah lokasi,
        serta menghitung ulang jarak ke pawang tanpa mengubah updated_at agar
        dashboard petugas tidak reload penuh.
        """
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                """
                SELECT l.id, l.area_wisata, l.status, l.updated_at, l.id_pawang,
                       p.lat AS pawang_lat, p.lng AS pawang_lng,
                       p.gps_updated_at AS pawang_gps_updated_at
                FROM laporan l
                LEFT JOIN pawang p ON l.id_pawang = p.id
                WHERE l.id = ? AND l.status IN ('menunggu', 'diproses');
                """,
                (laporan_id,),
            ).fetchone()
            if not row:
                return None

            info_area = self._keamanan.AREA_WISATA.get(row["area_wisata"])
            if info_area:
                batas_jarak = max(info_area["radius_meter"] * 5.0, 5000.0)
                if lokasi.hitung_jarak_ke(info_area["pusat"]) > batas_jarak:
                    return {"ok": False, "error": "out_of_bounds"}

            waktu = sekarang_iso()
            jarak_baru = None
            if row["pawang_lat"] is not None and row["pawang_lng"] is not None:
                jarak_baru = Lokasi(row["pawang_lat"], row["pawang_lng"]).hitung_jarak_ke(lokasi)

            conn.execute(
                """
                UPDATE laporan
                SET lat = ?, lng = ?, pelapor_gps_updated_at = ?, jarak_pawang = COALESCE(?, jarak_pawang)
                WHERE id = ?;
                """,
                (lokasi.lat, lokasi.lng, waktu, jarak_baru, laporan_id),
            )

        gps_live = self.gps_masih_aktif(row["pawang_gps_updated_at"])
        eta = self.hitung_eta(jarak_baru, row["status"], row["updated_at"], gps_live=gps_live)
        return {
            "ok": True,
            "lat": lokasi.lat,
            "lng": lokasi.lng,
            "pelapor_gps_updated_at": waktu,
            "jarak_pawang": jarak_baru,
            **eta,
        }

    @staticmethod
    def hitung_eta(
        jarak_meter: float | None,
        status: str = Laporan.STATUS_MENUNGGU,
        updated_at: str | None = None,
        gps_live: bool = False,
    ) -> dict:
        """Menghitung estimasi waktu tiba pawang berdasarkan jarak dan status laporan."""
        if jarak_meter is None or status == Laporan.STATUS_SELESAI:
            return {
                "eta_menit": None,
                "eta_sisa_menit": None,
                "eta_jam_tiba": None,
                "eta_detik_total": None,
                "eta_berlalu_detik": 0,
            }

        if status == Laporan.STATUS_DIPROSES:
            eta_menit = Lokasi.estimasi_menit_dari_jarak(jarak_meter, buffer_menit=0)
            eta_detik_total = eta_menit * 60
            if gps_live:
                berlalu = 0
                eta_sisa_menit = 0 if jarak_meter < 20 else eta_menit
                eta_jam_tiba = (sekarang() + timedelta(minutes=eta_sisa_menit)).strftime("%H:%M")
            else:
                try:
                    waktu_mulai = datetime.fromisoformat(updated_at) if updated_at else sekarang()
                except ValueError:
                    waktu_mulai = sekarang()
                berlalu = max(0, int((sekarang() - waktu_mulai).total_seconds()))
                sisa_detik = max(0, eta_detik_total - berlalu)
                eta_sisa_menit = 0 if sisa_detik == 0 else math.ceil(sisa_detik / 60)
                eta_jam_tiba = (waktu_mulai + timedelta(minutes=eta_menit)).strftime("%H:%M")
        else:
            eta_menit = Lokasi.estimasi_menit_dari_jarak(jarak_meter, buffer_menit=1)
            eta_detik_total = eta_menit * 60
            berlalu = 0
            eta_sisa_menit = eta_menit
            eta_jam_tiba = (sekarang() + timedelta(minutes=eta_menit)).strftime("%H:%M")

        return {
            "eta_menit": eta_menit,
            "eta_sisa_menit": eta_sisa_menit,
            "eta_jam_tiba": eta_jam_tiba,
            "eta_detik_total": eta_detik_total,
            "eta_berlalu_detik": berlalu,
        }

    def _format_detail_laporan(self, row) -> dict:
        data = dict(row)
        data["nama_pelapor"] = data.get("nama_pelapor") or "Pengunjung"
        data["daftar_foto"] = Laporan.parse_daftar_foto(data.get("foto_filename"))
        data["nomor_angkat"] = Laporan.nomor_angkat(data["id"])
        data["warna_angkat"] = Laporan.warna_angkat(data["id"])
        data["terlalu_lama"] = self.sudah_terlalu_lama(data)
        data["boleh_ganti_pawang"] = (
            data["terlalu_lama"] and data["status"] == Laporan.STATUS_DIPROSES
        )
        gps_live = self.gps_masih_aktif(data.get("pawang_gps_updated_at"))
        data["pawang_gps_live"] = gps_live
        data["pelapor_gps_live"] = self.gps_masih_aktif(data.get("pelapor_gps_updated_at"))
        if data.get("pawang_lat") is not None and data.get("pawang_lng") is not None:
            pos_pawang = Lokasi(data["pawang_lat"], data["pawang_lng"])
            pos_pelapor = Lokasi(data["lat"], data["lng"])
            jarak_skrg = pos_pawang.hitung_jarak_ke(pos_pelapor)
            area_kode = data.get("area_wisata") or ""
            if (
                self._keamanan.dalam_area_terdaftar(pos_pawang, area_kode)
                and jarak_skrg <= self._keamanan.jarak_maks_reveal(area_kode)
            ):
                data["jarak_pawang"] = jarak_skrg
            else:
                # Jangan bocorkan koordinat pawang yang sedang di luar area terdaftar.
                data["pawang_lat"] = None
                data["pawang_lng"] = None
                data["pawang_gps_live"] = False
                data["jarak_pawang"] = None
                gps_live = False
        data.update(
            self.hitung_eta(
                data.get("jarak_pawang"),
                data.get("status", Laporan.STATUS_MENUNGGU),
                data.get("updated_at"),
                gps_live=gps_live,
            )
        )
        return data

    def coba_auto_reassign(self, laporan_id: int, paksa: bool = False) -> dict | None:
        """
        Mengalihkan laporan berstatus 'menunggu' ke pawang tersedia berikutnya
        bila sudah melewati batas waktu AUTO_REASSIGN_DETIK atau diminta manual.
        """
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM laporan WHERE id = ? AND status = 'menunggu';",
                (laporan_id,),
            ).fetchone()
        if not row:
            return None

        if not paksa:
            try:
                berlalu = (sekarang() - datetime.fromisoformat(row["updated_at"])).total_seconds()
            except ValueError:
                berlalu = 0
            if berlalu < self.AUTO_REASSIGN_DETIK:
                return None

        area = row["area_wisata"]
        current_id = row["id_pawang"]
        lokasi = Lokasi(row["lat"], row["lng"])
        tersedia = [
            p
            for p in self.ambil_semua_pawang(area)
            if p.is_tersedia()
            and p.id != current_id
            and self.pawang_boleh_ditampilkan(p, lokasi, area)[0]
        ]
        if not tersedia:
            return {"reassigned": False, "reason": "no_other_handler"} if paksa else None

        riwayat_ids = set()
        for tok in str(row["reassigned_from"] or "").split(","):
            tok = tok.strip()
            if tok.isdigit():
                riwayat_ids.add(int(tok))
        if current_id is not None:
            riwayat_ids.add(int(current_id))

        belum_dicoba = [p for p in tersedia if p.id not in riwayat_ids]
        kandidat_pool = belum_dicoba if belum_dicoba else tersedia
        live = [p for p in kandidat_pool if self.gps_masih_aktif(p.gps_updated_at)]
        pool = live if live else kandidat_pool

        kandidat = [(p, p.posisi.hitung_jarak_ke(lokasi)) for p in pool]
        kandidat.sort(key=lambda item: item[1])
        terpilih, jarak_baru = kandidat[0]

        if not belum_dicoba and current_id is not None:
            riwayat_str = str(current_id)
        else:
            riwayat_str = ",".join(str(x) for x in sorted(riwayat_ids))

        waktu = sekarang_iso()
        with self._db.get_koneksi() as conn:
            cursor = conn.execute(
                """
                UPDATE laporan
                SET id_pawang = ?, jarak_pawang = ?, reassigned_from = ?, updated_at = ?
                WHERE id = ? AND status = 'menunggu';
                """,
                (terpilih.id, jarak_baru, riwayat_str, waktu, laporan_id),
            )
            if cursor.rowcount == 0:
                return None
        self._beri_tahu_tugas_baru(laporan_id)

        return {
            "reassigned": True,
            "id_pawang": terpilih.id,
            "nama_pawang": terpilih.nama,
            "pos_pawang": terpilih.pos_jaga,
            "jarak_pawang": jarak_baru,
        }

    def alihkan_laporan_menunggu_dari_pawang(self, pawang_id: int) -> int:
        """
        Saat pawang tidak lagi tersedia (sibuk atau logout), laporan 'menunggu' miliknya
        otomatis dialihkan ke pawang tersedia lain (atau dikembalikan ke antrean).
        """
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                "SELECT * FROM laporan WHERE id_pawang = ? AND status = 'menunggu';",
                (pawang_id,),
            ).fetchall()
        if not rows:
            return 0

        jumlah = 0
        waktu = sekarang_iso()
        for row in rows:
            hasil = self.coba_auto_reassign(row["id"], paksa=True)
            if hasil and hasil.get("reassigned"):
                jumlah += 1
                continue
            with self._db.get_koneksi() as conn:
                conn.execute(
                    """
                    UPDATE laporan
                    SET id_pawang = NULL, jarak_pawang = NULL, updated_at = ?
                    WHERE id = ? AND id_pawang = ? AND status = 'menunggu';
                    """,
                    (waktu, row["id"], pawang_id),
                )
            jumlah += 1
        return jumlah

    def ambil_laporan_aktif_perangkat(self, perangkat_id: str | None) -> dict | None:
        """Mengambil laporan yang masih aktif ('menunggu'/'diproses') milik perangkat_id ini saja."""
        if not perangkat_id:
            return None
        query = """
            SELECT l.*, p.nama AS nama_pawang, p.pos_jaga AS pos_pawang,
                   p.lat AS pawang_lat, p.lng AS pawang_lng,
                   p.gps_updated_at AS pawang_gps_updated_at
            FROM laporan l
            LEFT JOIN pawang p ON l.id_pawang = p.id
            WHERE l.perangkat_id = ? AND l.status IN ('menunggu', 'diproses')
            ORDER BY l.id DESC
            LIMIT 1;
        """
        with self._db.get_koneksi() as conn:
            row = conn.execute(query, (perangkat_id,)).fetchone()
        if not row:
            return None
        if row["status"] == Laporan.STATUS_MENUNGGU:
            res = self.coba_auto_reassign(row["id"], paksa=False)
            if res and res.get("reassigned"):
                with self._db.get_koneksi() as conn:
                    row = conn.execute(query, (perangkat_id,)).fetchone()
        return self._format_detail_laporan(row) if row else None

    def id_laporan_aktif_perangkat(self, perangkat_id: str | None) -> int | None:
        if not perangkat_id:
            return None
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                """
                SELECT id FROM laporan
                WHERE perangkat_id = ? AND status IN ('menunggu', 'diproses')
                ORDER BY id DESC
                LIMIT 1;
                """,
                (perangkat_id,),
            ).fetchone()
        return int(row["id"]) if row else None

    def laporan_masih_aktif(self, laporan_id: int) -> bool:
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT 1 FROM laporan WHERE id = ? AND status IN ('menunggu', 'diproses') LIMIT 1;",
                (laporan_id,),
            ).fetchone()
        return row is not None

    def login_pawang(self, username: str, password: str) -> Pawang | None:
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM pawang WHERE username = ?;",
                (username.strip(),),
            ).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            return self._row_ke_pawang(row)
        return None

    def ambil_pawang_by_id(self, pawang_id: int) -> Pawang | None:
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM pawang WHERE id = ?;", (pawang_id,)
            ).fetchone()
        return self._row_ke_pawang(row) if row else None

    def ubah_status_pawang(self, pawang: Pawang, status_baru: str) -> None:
        pawang.ubah_status(status_baru)
        with self._db.get_koneksi() as conn:
            conn.execute(
                "UPDATE pawang SET status = ? WHERE id = ?;",
                (pawang.status, pawang.id),
            )
        if status_baru != Pawang.STATUS_TERSEDIA:
            self.alihkan_laporan_menunggu_dari_pawang(pawang.id)

    def sedang_menangani_laporan(self, pawang_id: int) -> bool:
        """Mengembalikan True jika petugas sedang menangani laporan berstatus 'diproses'."""
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT 1 FROM laporan WHERE id_pawang = ? AND status = 'diproses' LIMIT 1;",
                (pawang_id,),
            ).fetchone()
        return row is not None

    def _buka_status_jika_kosong(self, pawang: Pawang) -> None:
        """Kembali 'tersedia' setelah tugas ditutup, kecuali petugas sudah logout di tengah tugas."""
        if pawang.status == Pawang.STATUS_SIBUK and not self.sedang_menangani_laporan(pawang.id):
            self.ubah_status_pawang(pawang, Pawang.STATUS_TERSEDIA)

    def ambil_laporan_untuk_pawang(self, pawang: Pawang) -> list[dict]:
        """
        Menampilkan laporan aktif di area yang sama: seluruh laporan 'menunggu'
        plus laporan 'diproses' yang sedang ditangani pawang ini. Yang menunggu paling
        lama tampil lebih dulu agar tidak terpotong LIMIT saat antrean panjang.
        """
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT l.*, p.nama AS nama_pawang
                FROM laporan l
                LEFT JOIN pawang p ON l.id_pawang = p.id
                WHERE l.area_wisata = ?
                  AND l.status IN ('menunggu', 'diproses')
                  AND (l.status = 'menunggu' OR l.id_pawang = ?)
                ORDER BY
                    CASE l.status
                        WHEN 'diproses' THEN 1
                        ELSE 2
                    END,
                    l.id ASC
                LIMIT 30;
                """,
                (pawang.area_tugas, pawang.id),
            ).fetchall()

        hasil = []
        for row in rows:
            item = dict(row)
            item["nama_pelapor"] = item.get("nama_pelapor") or "Pengunjung"
            item["daftar_foto"] = Laporan.parse_daftar_foto(item.get("foto_filename"))
            item["nomor_angkat"] = Laporan.nomor_angkat(item["id"])
            item["warna_angkat"] = Laporan.warna_angkat(item["id"])
            item["pelapor_gps_live"] = self.gps_masih_aktif(item.get("pelapor_gps_updated_at"))
            titik_laporan = Lokasi(row["lat"], row["lng"])
            jarak_skrg = pawang.posisi.hitung_jarak_ke(titik_laporan)
            item["jarak_sekarang"] = jarak_skrg
            item["eta_menit"] = Lokasi.estimasi_menit_dari_jarak(jarak_skrg, buffer_menit=0)
            hasil.append(item)
        return hasil

    def versi_dashboard(self, pawang: Pawang) -> str:
        """Mengembalikan sidik versi ringkas agar dashboard hanya reload jika ada perubahan."""
        with self._db.get_koneksi() as conn:
            lap = conn.execute(
                """
                SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), '') AS t
                FROM laporan
                WHERE area_wisata = ?;
                """,
                (pawang.area_tugas,),
            ).fetchone()
            selesai_n = conn.execute(
                "SELECT COUNT(*) FROM log_selesai WHERE area_wisata = ?;",
                (pawang.area_tugas,),
            ).fetchone()[0]
            blok = conn.execute(
                "SELECT COUNT(*) FROM blokir_ip WHERE area_wisata = ? OR area_wisata IS NULL;",
                (pawang.area_tugas,),
            ).fetchone()[0]
            row_p = conn.execute(
                "SELECT status FROM pawang WHERE id = ?;", (pawang.id,)
            ).fetchone()
        status_p = row_p["status"] if row_p else pawang.status
        return f"{lap['n']}-{lap['t']}-{selesai_n}-{blok}-{status_p}"

    @staticmethod
    def _hapus_laporan(conn, row) -> bool:
        """Menghapus laporan hanya jika statusnya belum berubah sejak `row` dibaca."""
        cursor = conn.execute(
            "DELETE FROM laporan WHERE id = ? AND status = ?;", (row["id"], row["status"])
        )
        return cursor.rowcount > 0

    @staticmethod
    def _catat_riwayat(conn, row, hasil: str, nama_pawang: str = "") -> None:
        """Menyimpan ringkasan laporan yang ditutup untuk halaman Riwayat milik pengunjung."""
        if not row["perangkat_id"]:
            return
        conn.execute(
            """
            INSERT INTO riwayat_laporan (
                perangkat_id, area_wisata, jenis_barang, hasil, nama_pawang, created_at, ditutup_at,
                laporan_id, warna_baju, ciri_pakaian, catatan, diambil_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                row["perangkat_id"],
                row["area_wisata"],
                row["jenis_barang"],
                hasil,
                nama_pawang,
                row["created_at"],
                sekarang_iso(),
                row["id"],
                row["warna_baju"],
                row["ciri_pakaian"] or "",
                row["catatan"] or "",
                # updated_at laporan 'diproses' adalah saat pawang mengambil tugasnya
                row["updated_at"] if row["status"] == Laporan.STATUS_DIPROSES else None,
            ),
        )

    def ambil_riwayat_perangkat(self, perangkat_id: str | None) -> list[dict]:
        if not perangkat_id:
            return []
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT * FROM riwayat_laporan
                WHERE perangkat_id = ?
                ORDER BY id DESC
                LIMIT 30;
                """,
                (perangkat_id,),
            ).fetchall()
        hasil = []
        for row in rows:
            data = dict(row)
            if data["laporan_id"]:  # Riwayat lama belum menyimpan nomor laporannya
                data["nomor_angkat"] = Laporan.nomor_angkat(data["laporan_id"])
                data["warna_angkat"] = Laporan.warna_angkat(data["laporan_id"])
            lama = datetime.fromisoformat(row["ditutup_at"]) - datetime.fromisoformat(row["created_at"])
            data["durasi_menit"] = max(1, round(lama.total_seconds() / 60))
            hasil.append(data)
        return hasil

    def proses_aksi_laporan(
        self, pawang: Pawang, laporan_id: int, aksi: str
    ) -> tuple[bool, str]:
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM laporan WHERE id = ?;", (laporan_id,)
            ).fetchone()

        if not row:
            return False, "Laporan tidak ditemukan."

        if row["area_wisata"] != pawang.area_tugas:
            return False, "Anda hanya dapat menangani laporan di area tugas Anda."

        if row["status"] == Laporan.STATUS_DIPROSES and row["id_pawang"] != pawang.id:
            return False, "Laporan ini sedang ditangani pawang lain."

        if row["status"] == Laporan.STATUS_MENUNGGU and self.sedang_menangani_laporan(pawang.id):
            return (
                False,
                "Selesaikan laporan yang sedang kamu tangani dulu sebelum memproses laporan lain.",
            )

        laporan = self._row_ke_laporan(row)
        waktu = sekarang_iso()

        try:
            if aksi == "ambil":
                laporan.mulai_tangani(pawang.id)
                jarak_baru = pawang.posisi.hitung_jarak_ke(laporan.lokasi_kejadian)
                with self._db.get_koneksi() as conn:
                    cursor = conn.execute(
                        """
                        UPDATE laporan
                        SET status = ?, id_pawang = ?, jarak_pawang = ?, updated_at = ?
                        WHERE id = ? AND status = 'menunggu';
                        """,
                        (laporan.status, pawang.id, jarak_baru, waktu, laporan.id),
                    )
                    if cursor.rowcount == 0:
                        return False, "Laporan ini sudah diambil pawang lain."
                self.ubah_status_pawang(pawang, Pawang.STATUS_SIBUK)
                return True, f"Laporan #{laporan.id} sekarang kamu tangani."

            if aksi == "selesai":
                laporan.tandai_selesai()
                with self._db.get_koneksi() as conn:
                    if not self._hapus_laporan(conn, row):
                        return False, "Laporan sudah ditutup sebelumnya."
                    self._catat_riwayat(conn, row, laporan.status, pawang.nama)
                    conn.execute(
                        """
                        INSERT INTO log_selesai (
                            laporan_id, area_wisata, nama_pelapor, jenis_barang, warna_baju,
                            ciri_pakaian, catatan, lat, lng, ip_pelapor, perangkat_id,
                            nama_pawang, created_at, selesai_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            laporan.id,
                            row["area_wisata"],
                            laporan.nama_pelapor,
                            row["jenis_barang"],
                            row["warna_baju"],
                            row["ciri_pakaian"] or "",
                            row["catatan"] or "",
                            row["lat"],
                            row["lng"],
                            row["ip_pelapor"],
                            row["perangkat_id"],
                            pawang.nama,
                            row["created_at"],
                            waktu,
                        ),
                    )
                self._hapus_file_foto(row["foto_filename"])
                if row["status"] == Laporan.STATUS_DIPROSES:
                    self._buka_status_jika_kosong(pawang)
                return True, f"Laporan #{laporan.id} selesai ditangani dan dibersihkan dari antrean."

            if aksi == "palsu":
                laporan.tandai_palsu()
                with self._db.get_koneksi() as conn:
                    if not self._hapus_laporan(conn, row):
                        return False, "Laporan sudah ditutup sebelumnya."
                    self._catat_riwayat(conn, row, laporan.status)
                self._hapus_file_foto(row["foto_filename"])
                if row["status"] == Laporan.STATUS_DIPROSES:
                    self._buka_status_jika_kosong(pawang)
                self._keamanan.blokir_perangkat(
                    laporan.perangkat_id,
                    laporan.ip_pelapor,
                    laporan.area_wisata,
                    f"Laporan #{laporan.id} ditandai palsu oleh {pawang.nama}",
                )
                return (
                    True,
                    f"Laporan #{laporan.id} ditandai palsu, dihapus dari antrean, dan perangkat diblokir 24 jam.",
                )

            return False, "Aksi tidak dikenali."
        except ValueError as err:
            return False, str(err)

    def batalkan_laporan_pelapor(self, laporan_id: int) -> tuple[bool, str, str]:
        """Membatalkan laporan oleh pelapor, menghapus dari tabel aktif, dan mengevaluasi batas spam."""
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM laporan WHERE id = ?;", (laporan_id,)
            ).fetchone()

        if not row:
            return False, "error", "Laporan tidak ditemukan."

        status_sebelumnya = row["status"]
        laporan = self._row_ke_laporan(row)
        try:
            laporan.batalkan()
        except ValueError as err:
            return False, "error", str(err)

        with self._db.get_koneksi() as conn:
            cursor = conn.execute(
                """
                DELETE FROM laporan
                WHERE id = ? AND status IN ('menunggu', 'diproses');
                """,
                (laporan.id,),
            )
            if cursor.rowcount == 0:
                return False, "error", "Laporan sudah ditutup sebelumnya."
            self._catat_riwayat(conn, row, laporan.status)

        self._hapus_file_foto(row["foto_filename"])

        if laporan.id_pawang and status_sebelumnya == Laporan.STATUS_DIPROSES:
            pawang = self.ambil_pawang_by_id(laporan.id_pawang)
            if pawang:
                self._buka_status_jika_kosong(pawang)
        self._beri_tahu(laporan.id_pawang, row, "push_batal_judul", "push_batal_isi")

        if self.sudah_terlalu_lama(row):
            return True, "sukses", "Laporan dibatalkan."

        self._keamanan.catat_pembatalan(laporan.perangkat_id, laporan.ip_pelapor)
        kategori, pesan = self._keamanan.evaluasi_pembatalan(
            laporan.perangkat_id, laporan.ip_pelapor, laporan.area_wisata
        )
        return True, kategori, pesan

    def ambil_log_selesai(self, area: str, limit: int = 20) -> list[dict]:
        """Mengambil log laporan yang sudah selesai ditangani di area tertentu."""
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT * FROM log_selesai
                WHERE area_wisata = ?
                ORDER BY id DESC
                LIMIT ?;
                """,
                (area.lower(), limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def ambil_penutupan(self, laporan_id: object, perangkat_id: str | None) -> dict | None:
        """Hasil akhir laporan milik perangkat ini, untuk layar penutup."""
        if type(laporan_id) is not int or not perangkat_id:
            return None
        with self._db.get_koneksi() as conn:
            row = conn.execute(
                "SELECT * FROM riwayat_laporan WHERE laporan_id = ? AND perangkat_id = ? LIMIT 1;",
                (laporan_id, perangkat_id),
            ).fetchone()
        return dict(row) if row else None

    def ringkasan_area(self, area: str) -> dict:
        """Mengembalikan ringkasan jumlah laporan aktif & selesai untuk dashboard petugas."""
        with self._db.get_koneksi() as conn:
            aktif_n = conn.execute(
                "SELECT COUNT(*) FROM laporan WHERE area_wisata = ? AND status IN ('menunggu', 'diproses');",
                (area.lower(),),
            ).fetchone()[0]
            selesai_n = conn.execute(
                "SELECT COUNT(*) FROM log_selesai WHERE area_wisata = ?;",
                (area.lower(),),
            ).fetchone()[0]
        return {
            "aktif": int(aktif_n),
            "selesai": int(selesai_n),
        }

    def ambil_daftar_blokir(self, area: str) -> list[dict]:
        """Blokir aktif di area petugas (blokir lama tanpa area tetap terlihat semua petugas)."""
        sekarang = sekarang_iso()
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT * FROM blokir_ip
                WHERE blocked_until > ?
                  AND (area_wisata = ? OR area_wisata IS NULL)
                ORDER BY id DESC;
                """,
                (sekarang, area.lower()),
            ).fetchall()
        return [dict(r) for r in rows]

    def hapus_blokir_ip(self, blokir_id: int, area: str) -> bool:
        with self._db.get_koneksi() as conn:
            cursor = conn.execute(
                "DELETE FROM blokir_ip WHERE id = ? AND (area_wisata = ? OR area_wisata IS NULL);",
                (blokir_id, area.lower()),
            )
        return cursor.rowcount > 0

    def foto_boleh_dilihat(
        self, foto_filename: str, perangkat_id: str | None, pawang: Pawang | None
    ) -> bool:
        """Foto hanya untuk perangkat pelapor pemilik laporan aktif atau petugas di area laporan."""
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                """
                SELECT area_wisata, perangkat_id, foto_filename
                FROM laporan
                WHERE status IN ('menunggu', 'diproses') AND foto_filename LIKE ?;
                """,
                (f"%{foto_filename}%",),
            ).fetchall()
        for row in rows:
            if foto_filename not in Laporan.parse_daftar_foto(row["foto_filename"]):
                continue
            if pawang and pawang.area_tugas == row["area_wisata"]:
                return True
            if (
                perangkat_id
                and row["perangkat_id"]
                and secrets.compare_digest(str(row["perangkat_id"]), str(perangkat_id))
            ):
                return True
        return False
