"""Tes pawang yang menghilang, jalan keluar pengunjung, detail riwayat, PWA, dan notifikasi."""

import base64
import json
from datetime import timedelta

import pytest
from conftest import buat_klien, csrf, id_dari_redirect, kirim_laporan, login_pawang
from test_alur_laporan import _tuakan_laporan, aksi, baca, data_pawang, tulis

from services.waktu import sekarang


def lalu(**selisih):
    return (sekarang() - timedelta(**selisih)).isoformat(timespec="seconds")


def menghilang(username, **selisih):
    tulis("UPDATE pawang SET terakhir_aktif = ? WHERE username = ?", lalu(**selisih), username)


def cek_status(klien):
    return klien.post("/api/status", headers={"X-CSRF-Token": csrf(klien)}).get_json()


# ---------- 1. Batas 6 jam berlaku walau tidak ada pawang ----------


def test_laporan_kedaluwarsa_tertutup_saat_pengunjung_memantau(app):
    from app import sistem

    klien = buat_klien(app)
    _tuakan_laporan(id_dari_redirect(kirim_laporan(klien)), sistem.BATAS_MENUNGGU_JAM + 1)
    assert cek_status(klien)["status"] == "cleared"
    html = klien.get("/status").get_data(as_text=True)
    assert "Belum ada pawang yang sempat datang" in html
    assert klien.get("/").status_code == 200


# ---------- 2. Pawang menerima tugas lalu menghilang ----------


def test_pengunjung_bisa_minta_pawang_lain_setelah_lama_menunggu(app):
    made = login_pawang(app)
    klien = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(klien))
    aksi(made, id_lap, "ambil")

    assert cek_status(klien)["boleh_ganti_pawang"] is False
    assert "/status/ganti-pawang" not in klien.get("/status").get_data(as_text=True)
    klien.post("/status/ganti-pawang", data={"csrf_token": csrf(klien)})
    assert baca("SELECT status FROM laporan")[0]["status"] == "diproses"

    tulis("UPDATE laporan SET updated_at = ?", lalu(minutes=21))
    assert cek_status(klien)["boleh_ganti_pawang"] is True
    assert "/status/ganti-pawang" in klien.get("/status").get_data(as_text=True)
    klien.post("/status/ganti-pawang", data={"csrf_token": csrf(klien)})
    lap = baca("SELECT status, id_pawang FROM laporan")[0]
    assert lap == {"status": "menunggu", "id_pawang": data_pawang("wayan_uluwatu")["id"]}
    assert data_pawang("made_uluwatu")["status"] == "tersedia"


def test_batal_setelah_lama_menunggu_bukan_pelanggaran(app):
    klien = buat_klien(app)
    kirim_laporan(klien)
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert baca("SELECT COUNT(*) n FROM riwayat_batal")[0]["n"] == 1

    kirim_laporan(klien)
    tulis("UPDATE laporan SET created_at = ?", lalu(minutes=21))
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert baca("SELECT id FROM laporan") == []
    assert baca("SELECT COUNT(*) n FROM riwayat_batal")[0]["n"] == 1


def test_tugas_dilepas_saat_pawang_menghilang_lama(app):
    made = login_pawang(app)
    klien = buat_klien(app)
    aksi(made, id_dari_redirect(kirim_laporan(klien)), "ambil")
    tulis("UPDATE laporan SET updated_at = ?", lalu(minutes=50))

    menghilang("made_uluwatu", minutes=30)
    assert cek_status(klien)["status"] == "diproses"

    menghilang("made_uluwatu", minutes=46)
    st = cek_status(klien)
    assert st["status"] == "menunggu" and st["nama_pawang"] == "I Wayan Darma"
    assert data_pawang("made_uluwatu")["status"] == "offline"


# ---------- 3. Pengunjung yang diblokir diberi tahu lebih dulu ----------


def test_beranda_menjelaskan_blokir_sebelum_form_diisi(app):
    klien = buat_klien(app)
    aksi(login_pawang(app), id_dari_redirect(kirim_laporan(klien)), "palsu")
    html = klien.get("/").get_data(as_text=True)
    assert "diblokir sementara hingga" in html and 'id="btn-kirim"' not in html


# ---------- 4. Pawang yang menutup browser ----------


def test_pawang_tanpa_kabar_jadi_offline_lalu_kembali(app):
    made = login_pawang(app)
    menghilang("made_uluwatu", minutes=2)
    buat_klien(app)
    assert data_pawang("made_uluwatu")["status"] == "tersedia"

    klien = buat_klien(app)
    kirim_laporan(klien)
    menghilang("made_uluwatu", minutes=4)
    assert cek_status(klien)["nama_pawang"] == "I Wayan Darma"
    assert data_pawang("made_uluwatu")["status"] == "offline"

    made.get("/petugas/api/live-tracking")
    assert data_pawang("made_uluwatu")["status"] == "tersedia"


def test_login_setelah_lama_tidak_aktif_langsung_bertugas(app):
    menghilang("made_uluwatu", days=2)
    tulis("UPDATE pawang SET status = 'offline' WHERE username = 'made_uluwatu'")
    login_pawang(app)
    buat_klien(app)
    assert data_pawang("made_uluwatu")["status"] == "tersedia"


def test_pawang_dengan_notifikasi_tetap_bertugas_walau_aplikasi_ditutup(app, kiriman):
    made = login_pawang(app)
    langganan(made)
    menghilang("made_uluwatu", hours=2)
    buat_klien(app)
    assert data_pawang("made_uluwatu")["status"] == "tersedia"

    menghilang("made_uluwatu", hours=13)
    buat_klien(app)
    assert data_pawang("made_uluwatu")["status"] == "offline"


# ---------- Detail riwayat ----------


def test_detail_riwayat_berisi_waktu_dan_pakaian(app):
    klien = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(klien))
    tulis("UPDATE laporan SET catatan = 'Dekat gapura', ciri_pakaian = 'Kaos', created_at = '2026-12-17T10:00:00'")
    tulis("UPDATE laporan SET created_at = ?", lalu(minutes=3))
    made = login_pawang(app)
    aksi(made, id_lap, "ambil")
    aksi(made, id_lap, "selesai")
    klien.get("/status")
    html = klien.get("/riwayat").get_data(as_text=True)
    for isi in ('<dialog id="riwayat-1"', 'data-buka="riwayat-1"', "Uluwatu", "I Made Surya", "Dekat gapura", "Kaos", "Hitam", "Dilaporkan", "Pawang berangkat", "Selesai"):
        assert isi in html, isi


def test_detail_riwayat_menandai_isian_yang_dikosongkan(app):
    klien = buat_klien(app)
    kirim_laporan(klien)
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert klien.get("/riwayat").get_data(as_text=True).count("Tidak diisi") == 2  # ciri & patokan

    # Baris dari versi lama tidak menyimpan detail, jadi tidak boleh dibilang "tidak diisi".
    tulis("UPDATE riwayat_laporan SET laporan_id = NULL, warna_baju = ''")
    assert "Tidak diisi" not in klien.get("/riwayat").get_data(as_text=True)


def test_detail_riwayat_tanpa_waktu_berangkat_jika_tidak_pernah_diambil(app):
    klien = buat_klien(app)
    kirim_laporan(klien)
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert "Pawang berangkat" not in klien.get("/riwayat").get_data(as_text=True)


# ---------- PWA ----------


@pytest.mark.parametrize("halaman,mulai", [("/", "/"), ("/petugas/login", "/petugas")])
def test_manifest_sesuai_peran(app, halaman, mulai):
    klien = buat_klien(app)
    html = klien.get(halaman).get_data(as_text=True)
    alamat = html.split('rel="manifest" href="')[1].split('"')[0]
    resp = klien.get(alamat)
    manifest = json.loads(resp.get_data(as_text=True))
    assert resp.mimetype == "application/manifest+json"
    assert manifest["start_url"] == mulai and manifest["display"] == "standalone"
    assert {i["sizes"] for i in manifest["icons"]} >= {"192x192", "512x512"}
    for ikon in manifest["icons"]:
        assert klien.get(ikon["src"]).status_code == 200


def test_service_worker_di_akar_dan_halaman_offline(app):
    klien = buat_klien(app)
    sw = klien.get("/sw.js")
    assert sw.status_code == 200 and sw.mimetype in ("text/javascript", "application/javascript")
    assert "no-cache" in sw.headers["Cache-Control"]
    assert klien.get("/static/offline.html").status_code == 200


# ---------- 5. Notifikasi pawang ----------

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"


@pytest.fixture
def kiriman(monkeypatch):
    """Menangkap notifikasi yang dikirim, tanpa jaringan dan tanpa thread."""
    from services import notifikasi

    terkirim = []
    monkeypatch.setattr(notifikasi.Notifikasi, "_di_latar", staticmethod(lambda fn, *a: fn(*a)))
    monkeypatch.setattr(
        notifikasi,
        "webpush",
        lambda **k: terkirim.append((k["subscription_info"]["endpoint"], json.loads(k["data"]))),
    )
    return terkirim


def langganan(klien, endpoint=ENDPOINT):
    return klien.post(
        "/petugas/api/notif",
        json={"endpoint": endpoint, "keys": {"p256dh": "B" * 87, "auth": "A" * 22}},
        headers={"X-CSRF-Token": csrf(klien)},
    )


def test_laporan_baru_mengirim_notifikasi_tanpa_data_pribadi(app, kiriman):
    made = login_pawang(app)
    assert langganan(made).status_code == 200
    kiriman.clear()
    kirim_laporan(buat_klien(app))
    assert len(kiriman) == 1
    _, isi = kiriman[0]
    assert "HP" in isi["judul"] and isi["url"] == "/petugas/dashboard"
    assert "nomor" in isi["isi"]
    assert "Pengunjung" not in json.dumps(isi) and "-8.8" not in json.dumps(isi)


def test_notifikasi_menyusul_saat_laporan_dialihkan_dan_dibatalkan(app, kiriman):
    made, wayan = login_pawang(app), login_pawang(app, "wayan_uluwatu", ip="10.9.9.8")
    langganan(made)
    langganan(wayan, ENDPOINT + "-wayan")
    klien = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(klien))
    kiriman.clear()

    made.post("/petugas/status-diri", data={"csrf_token": csrf(made), "status": "sibuk"})
    assert [e for e, _ in kiriman] == [ENDPOINT + "-wayan"]

    aksi(wayan, id_lap, "ambil")
    kiriman.clear()
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert len(kiriman) == 1 and "dibatalkan" in kiriman[0][1]["judul"].lower()


def test_langganan_ditolak_tanpa_login_csrf_atau_alamat_asing(app, kiriman):
    assert langganan(buat_klien(app)).status_code == 401
    made = login_pawang(app)
    tanpa_csrf = made.post("/petugas/api/notif", json={"endpoint": ENDPOINT})
    assert tanpa_csrf.status_code == 403
    for alamat in (
        "http://fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "https://fcm.googleapis.com.jahat.test/x",
        "https://jahat.test/fcm.googleapis.com",
        "https://u@fcm.googleapis.com:8443/x",
        5,
    ):
        assert langganan(made, alamat).status_code == 400, alamat
    assert baca("SELECT id FROM langganan_notif") == []


def test_logout_menghapus_langganan_perangkat_itu_saja(app, kiriman):
    hp, laptop = login_pawang(app), login_pawang(app, ip="10.9.9.7")
    langganan(hp)
    langganan(laptop, ENDPOINT + "-laptop")
    hp.post("/petugas/logout", data={"csrf_token": csrf(hp)})
    assert [r["endpoint"] for r in baca("SELECT endpoint FROM langganan_notif")] == [ENDPOINT + "-laptop"]


def test_langganan_mati_dihapus_dan_kegagalan_tidak_mengganggu_laporan(app, kiriman, monkeypatch):
    from services import notifikasi

    made = login_pawang(app)
    langganan(made)

    class Resp:
        status_code = 410

    def gagal(**_k):
        raise notifikasi.WebPushException("hilang", response=Resp())

    monkeypatch.setattr(notifikasi, "webpush", gagal)
    assert kirim_laporan(buat_klien(app)).status_code == 302
    assert baca("SELECT id FROM langganan_notif") == []


def test_isi_notifikasi_terenkripsi_dan_bisa_dibuka_browser(app, monkeypatch):
    """Memakai pywebpush asli: hanya kunci milik browser yang bisa membaca isinya."""
    import http_ece
    import pywebpush
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    from app import notifikasi as layanan
    from services import notifikasi

    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    kunci = ec.generate_private_key(ec.SECP256R1())
    publik = kunci.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    rahasia = b"0123456789abcdef"
    tertangkap = []

    class Resp:
        status_code = 201
        reason = "Created"
        text = ""

    def post(url, **k):
        tertangkap.append((url, k["data"], k["headers"]))
        return Resp()

    monkeypatch.setattr(notifikasi.Notifikasi, "_di_latar", staticmethod(lambda fn, *a: fn(*a)))
    monkeypatch.setattr(pywebpush.requests, "post", post)
    made = login_pawang(app)
    resp = made.post(
        "/petugas/api/notif",
        json={"endpoint": ENDPOINT, "keys": {"p256dh": b64(publik), "auth": b64(rahasia)}},
        headers={"X-CSRF-Token": csrf(made)},
    )
    assert resp.status_code == 200
    url, data, header = tertangkap[0]
    assert url == ENDPOINT
    assert layanan.kunci_publik in {k.lower(): v for k, v in header.items()}["authorization"]
    isi = json.loads(http_ece.decrypt(data, private_key=kunci, auth_secret=rahasia, version="aes128gcm"))
    assert isi["judul"] == "Notifikasi aktif"
