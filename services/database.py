import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash


class Database:
    """
    Class pengelola koneksi SQLite, pembuatan tabel, dan data awal pawang demo.
    Menggunakan parameterized query (?) untuk mencegah SQL Injection.
    """

    def __init__(self, db_path: str | Path):
        self._db_path = Path(db_path)
        self._inisialisasi_tabel()
        self._isi_data_awal_pawang()

    def get_koneksi(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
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
                    status TEXT NOT NULL DEFAULT 'tersedia'
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS laporan (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    area_wisata TEXT NOT NULL,
                    jenis_barang TEXT NOT NULL,
                    warna_baju TEXT NOT NULL,
                    ciri_pakaian TEXT DEFAULT '',
                    catatan TEXT DEFAULT '',
                    foto_filename TEXT,
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    ip_pelapor TEXT NOT NULL,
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
                    jenis_barang TEXT NOT NULL,
                    warna_baju TEXT NOT NULL,
                    ciri_pakaian TEXT DEFAULT '',
                    catatan TEXT DEFAULT '',
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    ip_pelapor TEXT NOT NULL,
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
                    created_at TEXT NOT NULL
                );
                """
            )

    def _isi_data_awal_pawang(self) -> None:
        """Mengisi 4 akun pawang demo (2 Uluwatu, 2 Sangeh) jika tabel masih kosong."""
        with self.get_koneksi() as conn:
            jumlah = conn.execute("SELECT COUNT(*) FROM pawang").fetchone()[0]
            if jumlah > 0:
                return

            password_demo = generate_password_hash("pawang123")
            data_pawang = [
                (
                    "I Made Surya",
                    "made_uluwatu",
                    password_demo,
                    "uluwatu",
                    "Pos Pura Utama Uluwatu",
                    -8.8290,
                    115.0851,
                    "tersedia",
                ),
                (
                    "I Wayan Darma",
                    "wayan_uluwatu",
                    password_demo,
                    "uluwatu",
                    "Pos Pintu Masuk & Parkir Uluwatu",
                    -8.8275,
                    115.0878,
                    "tersedia",
                ),
                (
                    "I Nyoman Putra",
                    "nyoman_sangeh",
                    password_demo,
                    "sangeh",
                    "Pos Pura Bukit Sari Sangeh",
                    -8.4815,
                    115.2068,
                    "tersedia",
                ),
                (
                    "I Ketut Arta",
                    "ketut_sangeh",
                    password_demo,
                    "sangeh",
                    "Pos Gerbang Hutan Sangeh",
                    -8.4834,
                    115.2053,
                    "tersedia",
                ),
            ]
            conn.executemany(
                """
                INSERT INTO pawang (nama, username, password_hash, area_tugas, pos_jaga, lat, lng, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                data_pawang,
            )
