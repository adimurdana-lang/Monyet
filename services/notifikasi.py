import base64
import json
import os
import re
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import WebPushException, webpush

from services.database import Database
from services.waktu import sekarang_iso


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Notifikasi:
    """
    Class layanan Web Push untuk HP petugas: menyimpan langganan per perangkat dan
    mengirim pesan terenkripsi lewat layanan push milik browser (Google, Mozilla, Apple, Microsoft).
    """

    # Server hanya mau mengirim ke layanan push resmi, bukan ke alamat bebas dari klien (anti-SSRF).
    POLA_HOST = re.compile(
        r"(fcm\.googleapis\.com|web\.push\.apple\.com|updates\.push\.services\.mozilla\.com"
        r"|[a-z0-9-]+\.notify\.windows\.com)"
    )
    POLA_KUNCI = re.compile(r"[A-Za-z0-9_-]{16,120}={0,2}")
    MASA_BERLAKU_DETIK = 600  # Panggilan yang telat lebih dari 10 menit sudah tidak berguna

    def __init__(self, db: Database, file_kunci: Path, kontak: str):
        self._db = db
        self._kontak = kontak
        self._kunci_privat = self._muat_kunci(file_kunci)
        angka = int.from_bytes(base64.urlsafe_b64decode(self._kunci_privat + "="), "big")
        self.kunci_publik = _b64url(
            ec.derive_private_key(angka, ec.SECP256R1())
            .public_key()
            .public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        )

    @staticmethod
    def _muat_kunci(file_kunci: Path) -> str:
        """Kunci server (VAPID) dibuat sekali lalu disimpan di DATA_DIR, seperti secret_key."""
        if not file_kunci.exists():
            angka = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
            file_kunci.parent.mkdir(parents=True, exist_ok=True)
            file_kunci.write_text(_b64url(angka.to_bytes(32, "big")), encoding="utf-8")
            if os.name != "nt":
                file_kunci.chmod(0o600)
        return file_kunci.read_text(encoding="utf-8").strip()

    def simpan_langganan(self, pawang_id: int, data: object, lang: str) -> int | None:
        """Mendaftarkan satu perangkat petugas. None jika datanya tidak sah."""
        if not isinstance(data, dict) or not isinstance(data.get("keys"), dict):
            return None
        endpoint = data.get("endpoint")
        p256dh, auth = data["keys"].get("p256dh"), data["keys"].get("auth")
        if not all(isinstance(x, str) for x in (endpoint, p256dh, auth)) or len(endpoint) > 1000:
            return None
        try:
            alamat = urlsplit(endpoint)
        except ValueError:
            return None
        # netloc ikut memuat port & user, jadi keduanya otomatis ditolak
        if alamat.scheme != "https" or not self.POLA_HOST.fullmatch(alamat.netloc):
            return None
        if not self.POLA_KUNCI.fullmatch(p256dh) or not self.POLA_KUNCI.fullmatch(auth):
            return None
        with self._db.get_koneksi() as conn:
            conn.execute(
                """
                INSERT INTO langganan_notif (pawang_id, endpoint, p256dh, auth, lang, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(endpoint) DO UPDATE SET
                    pawang_id = excluded.pawang_id, p256dh = excluded.p256dh,
                    auth = excluded.auth, lang = excluded.lang;
                """,
                (pawang_id, endpoint, p256dh, auth, lang, sekarang_iso()),
            )
            row = conn.execute(
                "SELECT id FROM langganan_notif WHERE endpoint = ?;", (endpoint,)
            ).fetchone()
        return int(row["id"])

    def hapus_langganan(self, langganan_id: object) -> None:
        if type(langganan_id) is not int:
            return
        with self._db.get_koneksi() as conn:
            conn.execute("DELETE FROM langganan_notif WHERE id = ?;", (langganan_id,))

    def kirim(self, pawang_id: int, buat_pesan, langganan_id: int | None = None) -> None:
        """
        Mengirim ke semua perangkat pawang (atau satu langganan saja) tanpa menahan request.
        buat_pesan(lang) mengembalikan dict judul, isi, url, dan tag.
        """
        with self._db.get_koneksi() as conn:
            rows = conn.execute(
                "SELECT * FROM langganan_notif WHERE pawang_id = ? AND (? IS NULL OR id = ?);",
                (pawang_id, langganan_id, langganan_id),
            ).fetchall()
        if rows:
            self._di_latar(self._kirim_semua, [(dict(r), buat_pesan(r["lang"])) for r in rows])

    @staticmethod
    def _di_latar(fungsi, *args) -> None:
        threading.Thread(target=fungsi, args=args, daemon=True).start()

    def _kirim_semua(self, daftar: list[tuple[dict, dict]]) -> None:
        for langganan, pesan in daftar:
            try:
                webpush(
                    subscription_info={
                        "endpoint": langganan["endpoint"],
                        "keys": {"p256dh": langganan["p256dh"], "auth": langganan["auth"]},
                    },
                    data=json.dumps(pesan),
                    vapid_private_key=self._kunci_privat,
                    vapid_claims={"sub": self._kontak},
                    ttl=self.MASA_BERLAKU_DETIK,
                    headers={"Urgency": "high"},
                    timeout=8,
                )
            except Exception as err:  # Gagal kirim tidak boleh menghentikan perangkat lain
                kode = getattr(getattr(err, "response", None), "status_code", None)
                if isinstance(err, WebPushException) and kode in (404, 410):
                    self.hapus_langganan(langganan["id"])
                else:
                    print(f"Notifikasi gagal: {type(err).__name__} {kode or ''}", file=sys.stderr)
