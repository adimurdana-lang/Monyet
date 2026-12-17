from contextlib import contextmanager
import sqlite3
from pathlib import Path
from flask import g, has_request_context
from werkzeug.security import check_password_hash, generate_password_hash

PASSWORD_DEMO = "pawang123"

DATA_PAWANG_AWAL = [
    ("I Made Surya", "made_uluwatu", "uluwatu", "Pos Pura Utama Uluwatu", -8.8290, 115.0851),
    ("I Wayan Darma", "wayan_uluwatu", "uluwatu", "Pos Pintu Masuk & Parkir Uluwatu", -8.8275, 115.0878),
    ("I Nyoman Putra", "nyoman_sangeh", "sangeh", "Pos Pura Bukit Sari Sangeh", -8.4815, 115.2068),
    ("I Ketut Arta", "ketut_sangeh", "sangeh", "Pos Gerbang Hutan Sangeh", -8.4834, 115.2053),
    ("Adi Murdana", "adi_undiksha", "undiksha", "Pos Kampus Undiksha Denpasar", -8.70585, 115.21865),
]

PAWANG_DIHAPUS = ("putu_undiksha", "komang_undiksha")


class Database:
    """
    Class pengelola koneksi SQLite, pembuatan tabel, dan data awal pawang.
    Menggunakan parameterized query (?) untuk mencegah SQL Injection.
    """

    def __init__(self, db_path: str | Path, password_awal_pawang: str | None = None):
        """
        password_awal_pawang: password untuk 5 akun pawang awal jika username belum ada.
        None berarti tidak membuat akun apa pun (dipakai di produksi tanpa password yang diatur).
        """
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inisialisasi_tabel()
        self._migrasi_kolom()
        self._inisialisasi_indeks()
        self._bersihkan_pawang_lama()
        if password_awal_pawang:
            self._isi_data_awal_pawang(password_awal_pawang)

    def _buka_koneksi_baru(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.execute("PRAGMA cache_size = -4000;")
        return conn

    @contextmanager
    def get_koneksi(self):
        """
        Mengembalikan koneksi SQLite yang otomatis commit/rollback.
        Di dalam request Flask, 1 koneksi dipakai ulang sepanjang request lalu ditutup
        saat teardown agar hemat CPU/IO di server spesifikasi rendah.
        """
        if has_request_context():
            conn = getattr(g, "_sipawang_db_conn", None)
            if conn is None:
                conn = self._buka_koneksi_baru()
                g._sipawang_db_conn = conn
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            return

        conn = self._buka_koneksi_baru()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def tutup_koneksi_request(_exc=None) -> None:
        conn = g.pop("_sipawang_db_conn", None)
        if conn is not None:
            conn.close()

    def _inisialisasi_tabel(self) -> None:
        with self.get_koneksi() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pawang (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nama TEXT NOT NULL,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    area_tugas TEXT NOT NULL,
                    pos_jaga TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    gps_updated_at TEXT,
                    terakhir_aktif TEXT,
                    status TEXT NOT NULL DEFAULT 'tersedia'
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS laporan (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    area_wisata TEXT NOT NULL,
                    nama_pelapor TEXT NOT NULL DEFAULT 'Pengunjung',
                    jenis_barang TEXT NOT NULL,
                    warna_baju TEXT NOT NULL,
                    ciri_pakaian TEXT DEFAULT '',
                    catatan TEXT DEFAULT '',
                    foto_filename TEXT,
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    pelapor_gps_updated_at TEXT,
                    lokasi_manual INTEGER NOT NULL DEFAULT 0,
                    ip_pelapor TEXT NOT NULL,
                    perangkat_id TEXT,
                    id_pawang INTEGER,
                    jarak_pawang REAL,
                    reassigned_from TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'menunggu',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (id_pawang) REFERENCES pawang(id)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS blokir_ip (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ip_address TEXT NOT NULL,
                    perangkat_id TEXT,
                    area_wisata TEXT,
                    alasan TEXT NOT NULL,
                    blocked_until TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS log_selesai (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    laporan_id INTEGER NOT NULL,
                    area_wisata TEXT NOT NULL,
                    nama_pelapor TEXT NOT NULL DEFAULT 'Pengunjung',
                    jenis_barang TEXT NOT NULL,
                    warna_baju TEXT NOT NULL,
                    ciri_pakaian TEXT DEFAULT '',
                    catatan TEXT DEFAULT '',
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    ip_pelapor TEXT NOT NULL,
                    perangkat_id TEXT,
                    nama_pawang TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    selesai_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS riwayat_batal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ip_address TEXT NOT NULL,
                    perangkat_id TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Riwayat yang dibaca pengunjung: sengaja tanpa nama, IP, koordinat, dan foto.
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS riwayat_laporan (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    perangkat_id TEXT NOT NULL,
                    area_wisata TEXT NOT NULL,
                    jenis_barang TEXT NOT NULL,
                    hasil TEXT NOT NULL,
                    nama_pawang TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    ditutup_at TEXT NOT NULL,
                    laporan_id INTEGER,
                    warna_baju TEXT NOT NULL DEFAULT '',
                    ciri_pakaian TEXT NOT NULL DEFAULT '',
                    catatan TEXT NOT NULL DEFAULT '',
                    diambil_at TEXT
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langganan_notif (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pawang_id INTEGER NOT NULL,
                    endpoint TEXT NOT NULL UNIQUE,
                    p256dh TEXT NOT NULL,
                    auth TEXT NOT NULL,
                    lang TEXT NOT NULL DEFAULT 'id',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (pawang_id) REFERENCES pawang(id) ON DELETE CASCADE
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS gagal_login (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ip_address TEXT NOT NULL,
                    username TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )

    def _migrasi_kolom(self) -> None:
        """Menambah kolom baru pada database lama yang dibuat sebelum kolom tersebut ada."""
        kolom_baru = {
            "pawang": [("gps_updated_at", "TEXT"), ("terakhir_aktif", "TEXT")],
            "riwayat_laporan": [
                ("laporan_id", "INTEGER"),
                ("warna_baju", "TEXT NOT NULL DEFAULT ''"),
                ("ciri_pakaian", "TEXT NOT NULL DEFAULT ''"),
                ("catatan", "TEXT NOT NULL DEFAULT ''"),
                ("diambil_at", "TEXT"),
            ],
            "laporan": [
                ("perangkat_id", "TEXT"),
                ("nama_pelapor", "TEXT NOT NULL DEFAULT 'Pengunjung'"),
                ("pelapor_gps_updated_at", "TEXT"),
                ("reassigned_from", "TEXT DEFAULT ''"),
                ("lokasi_manual", "INTEGER NOT NULL DEFAULT 0"),
            ],
            "log_selesai": [
                ("perangkat_id", "TEXT"),
                ("nama_pelapor", "TEXT NOT NULL DEFAULT 'Pengunjung'"),
            ],
            "riwayat_batal": [("perangkat_id", "TEXT")],
            "blokir_ip": [("perangkat_id", "TEXT"), ("area_wisata", "TEXT")],
            "gagal_login": [("username", "TEXT DEFAULT ''")],
        }
        with self.get_koneksi() as conn:
            for tabel, daftar in kolom_baru.items():
                ada = {r["name"] for r in conn.execute(f"PRAGMA table_info({tabel});")}
                for nama, tipe in daftar:
                    if nama not in ada:
                        conn.execute(f"ALTER TABLE {tabel} ADD COLUMN {nama} {tipe};")

    def _inisialisasi_indeks(self) -> None:
        """Indeks SQLite agar polling dashboard, geofencing, dan cek keamanan tetap cepat."""
        indeks = (
            "CREATE INDEX IF NOT EXISTS idx_pawang_area_status ON pawang(area_tugas, status);",
            "CREATE INDEX IF NOT EXISTS idx_laporan_area_status ON laporan(area_wisata, status, id DESC);",
            "CREATE INDEX IF NOT EXISTS idx_laporan_perangkat_status ON laporan(perangkat_id, status);",
            "CREATE INDEX IF NOT EXISTS idx_laporan_ip_status ON laporan(ip_pelapor, status);",
            "CREATE INDEX IF NOT EXISTS idx_laporan_pawang_status ON laporan(id_pawang, status);",
            "CREATE INDEX IF NOT EXISTS idx_blokir_aktif ON blokir_ip(blocked_until, perangkat_id, ip_address);",
            "CREATE INDEX IF NOT EXISTS idx_blokir_area ON blokir_ip(area_wisata, blocked_until);",
            "CREATE INDEX IF NOT EXISTS idx_log_selesai_area ON log_selesai(area_wisata, id DESC);",
            "CREATE INDEX IF NOT EXISTS idx_log_selesai_lap ON log_selesai(laporan_id);",
            "CREATE INDEX IF NOT EXISTS idx_log_selesai_perangkat ON log_selesai(perangkat_id, id DESC);",
            "CREATE INDEX IF NOT EXISTS idx_riwayat_batal_perangkat ON riwayat_batal(perangkat_id, created_at);",
            "CREATE INDEX IF NOT EXISTS idx_riwayat_laporan_perangkat ON riwayat_laporan(perangkat_id, id DESC);",
            "CREATE INDEX IF NOT EXISTS idx_gagal_login_ip ON gagal_login(ip_address, created_at);",
            "CREATE INDEX IF NOT EXISTS idx_gagal_login_user ON gagal_login(username, created_at);",
        )
        with self.get_koneksi() as conn:
            for sql in indeks:
                conn.execute(sql)

    def _bersihkan_pawang_lama(self) -> None:
        """Menghapus akun pawang Undiksha lama yang digantikan oleh Adi Murdana (adi_undiksha)."""
        placeholders = ",".join("?" for _ in PAWANG_DIHAPUS)
        with self.get_koneksi() as conn:
            conn.execute(
                f"UPDATE laporan SET id_pawang = NULL WHERE id_pawang IN (SELECT id FROM pawang WHERE username IN ({placeholders}));",
                PAWANG_DIHAPUS,
            )
            conn.execute(
                f"DELETE FROM pawang WHERE username IN ({placeholders});",
                PAWANG_DIHAPUS,
            )

    def _isi_data_awal_pawang(self, password: str) -> None:
        """Mengisi 5 akun pawang (2 Uluwatu, 2 Sangeh, 1 Undiksha Denpasar) bila username belum ada."""
        # Di server sungguhan petugas baru bertugas setelah login; akun demo langsung siap dicoba.
        status = "tersedia" if password == PASSWORD_DEMO else "offline"
        with self.get_koneksi() as conn:
            password_hash = generate_password_hash(password)
            conn.executemany(
                """
                INSERT OR IGNORE INTO pawang (nama, username, password_hash, area_tugas, pos_jaga, lat, lng, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (nama, username, password_hash, area, pos, lat, lng, status)
                    for nama, username, area, pos, lat, lng in DATA_PAWANG_AWAL
                ],
            )

    @staticmethod
    def koordinat_pos_awal(username: str) -> tuple[float, float] | None:
        """Mengembalikan koordinat pos jaga bawaan petugas untuk fitur simulasi lokasi."""
        u = (username or "").strip().lower()
        for _nama, uname, _area, _pos, lat, lng in DATA_PAWANG_AWAL:
            if uname == u:
                return (lat, lng)
        return None

    def akun_masih_password_demo(self) -> list[str]:
        """Daftar username yang masih memakai password demo publik."""
        with self.get_koneksi() as conn:
            rows = conn.execute("SELECT username, password_hash FROM pawang;").fetchall()
        return [r["username"] for r in rows if check_password_hash(r["password_hash"], PASSWORD_DEMO)]
