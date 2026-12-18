import base64
import io
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Database & foto test disimpan di folder sementara, bukan instance/ milik developer.
_DATA_DIR = tempfile.mkdtemp(prefix="sipawang-test-")
os.environ["DATA_DIR"] = _DATA_DIR
os.environ.pop("RENDER", None)
os.environ.pop("SIPAWANG_ENV", None)

import app as app_module  # noqa: E402

ULUWATU = {"lat": "-8.8291", "lng": "115.0849"}
PNG_KECIL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture(autouse=True)
def db_bersih():
    with app_module.database.get_koneksi() as conn:
        for tabel in ("laporan", "log_selesai", "blokir_ip", "riwayat_batal", "riwayat_laporan", "gagal_login", "langganan_notif"):
            conn.execute(f"DELETE FROM {tabel};")
        conn.execute("UPDATE pawang SET status = 'tersedia', terakhir_aktif = NULL;")
    yield


@pytest.fixture
def app():
    app_module.app.config["TESTING"] = True
    return app_module.app


def buat_klien(app, ip="10.0.0.1"):
    """Satu klien = satu browser/perangkat (cookie jar sendiri)."""
    klien = app.test_client()
    klien.environ_base["REMOTE_ADDR"] = ip
    klien.get("/")
    return klien


def csrf(klien) -> str:
    with klien.session_transaction() as s:
        return s["csrf_token"]


def kirim_laporan(klien, foto: bytes | None = None):
    data = {
        "csrf_token": csrf(klien),
        "website": "",
        "jenis_barang": "HP",
        "warna_baju": "Hitam",
        **ULUWATU,
    }
    if foto is not None:
        data["foto"] = (io.BytesIO(foto), "situasi.png")
    return klien.post("/lapor", data=data, content_type="multipart/form-data")


def id_dari_redirect(resp) -> int | None:
    lokasi = resp.headers.get("Location", "")
    if not lokasi.rstrip("/").endswith("/status"):
        return None
    from http.cookies import SimpleCookie

    serializer = app_module.app.session_interface.get_signing_serializer(app_module.app)
    for header in resp.headers.getlist("Set-Cookie"):
        jar = SimpleCookie()
        jar.load(header)
        if "session" in jar:
            data = serializer.loads(jar["session"].value)
            pid = data.get("perangkat_id")
            return app_module.sistem.id_laporan_aktif_perangkat(pid)
    return None


def login_pawang(app, username="made_uluwatu", ip="10.9.9.9"):
    klien = buat_klien(app, ip=ip)
    klien.get("/petugas/login")
    resp = klien.post(
        "/petugas/login",
        data={"csrf_token": csrf(klien), "username": username, "password": "pawang123"},
    )
    assert resp.headers["Location"].endswith("/petugas/dashboard")
    return klien
