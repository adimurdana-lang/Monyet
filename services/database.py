import sqlite3
from pathlib import Path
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
        password_awal_pawang: password untuk 4 akun pawang awal jika tabel masih kosong.
        None berarti tidak membuat akun apa pun (dipakai di produksi tanpa password yang diatur).
        """
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inisialisasi_tabel()
        self._migrasi_kolom()
        self._bersihkan_pawang_lama()
        if password_awal_pawang:
            self._isi_data_awal_pawang(password_awal_pawang)

    def get_koneksi(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _inisialisasi_tabel(self) -> None:
        with self.get_koneksi() as conn:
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
                    ip_pelapor TEXT NOT NULL,
                    perangkat_id TEXT,
                    id_pawang INTEGER,
                    jarak_pawang REAL,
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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS gagal_login (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ip_address TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _migrasi_kolom(self) -> None:
        """Menambah kolom baru pada database lama yang dibuat sebelum kolom tersebut ada."""
        kolom_baru = {
            "pawang": [("gps_updated_at", "TEXT")],
            "laporan": [
                ("perangkat_id", "TEXT"),
                ("nama_pelapor", "TEXT NOT NULL DEFAULT 'Pengunjung'"),
                ("pelapor_gps_updated_at", "TEXT"),
            ],
            "log_selesai": [
                ("perangkat_id", "TEXT"),
                ("nama_pelapor", "TEXT NOT NULL DEFAULT 'Pengunjung'"),
            ],
            "riwayat_batal": [("perangkat_id", "TEXT")],
            "blokir_ip": [("perangkat_id", "TEXT"), ("area_wisata", "TEXT")],
        }
        with self.get_koneksi() as conn:
            for tabel, daftar in kolom_baru.items():
                ada = {r["name"] for r in conn.execute(f"PRAGMA table_info({tabel});")}
                for nama, tipe in daftar:
                    if nama not in ada:
                        conn.execute(f"ALTER TABLE {tabel} ADD COLUMN {nama} {tipe};")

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
        with self.get_koneksi() as conn:
            password_hash = generate_password_hash(password)
            conn.executemany(
                """
                INSERT OR IGNORE INTO pawang (nama, username, password_hash, area_tugas, pos_jaga, lat, lng, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'tersedia');
                """,
                [
                    (nama, username, password_hash, area, pos, lat, lng)
                    for nama, username, area, pos, lat, lng in DATA_PAWANG_AWAL
                ],
            )

    def akun_masih_password_demo(self) -> list[str]:
        """Daftar username yang masih memakai password demo publik."""
        with self.get_koneksi() as conn:
            rows = conn.execute("SELECT username, password_hash FROM pawang;").fetchall()
        return [r["username"] for r in rows if check_password_hash(r["password_hash"], PASSWORD_DEMO)]
