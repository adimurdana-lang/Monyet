import os
import subprocess
import sys

from conftest import (
    PNG_KECIL,
    ROOT,
    buat_klien,
    csrf,
    id_dari_redirect,
    kirim_laporan,
    login_pawang,
)


# ---------- Laporan diikat ke perangkat, bukan IP ----------


def test_dua_perangkat_satu_ip_tidak_saling_lihat_laporan(app):
    a = buat_klien(app, ip="36.80.1.1")
    b = buat_klien(app, ip="36.80.1.1")

    id_a = id_dari_redirect(kirim_laporan(a))
    assert id_a

    # B (perangkat berbeda meski satu IP) tidak boleh melihat laporan A via /status, /status/<id>, maupun /api/status
    assert "Belum ada laporan" in b.get("/status", follow_redirects=True).get_data(as_text=True)
    assert b.get(f"/status/{id_a}").status_code == 302
    assert a.get(f"/status/{id_a}").status_code == 302
    assert b.post("/api/status", headers={"X-CSRF-Token": csrf(b)}).status_code == 404
    assert b.get("/api/status").status_code == 405
    resp_a = a.get("/status")
    assert resp_a.status_code == 200
    assert "Estimasi waktu tiba" in resp_a.get_data(as_text=True)

    id_b = id_dari_redirect(kirim_laporan(b))
    assert id_b and id_a != id_b, "perangkat kedua harus bisa membuat laporannya sendiri"


def test_perangkat_lain_tidak_bisa_membatalkan_laporan(app):
    a = buat_klien(app, ip="36.80.1.1")
    b = buat_klien(app, ip="36.80.1.1")
    id_a = id_dari_redirect(kirim_laporan(a))

    b.post("/status/batal", data={"csrf_token": csrf(b)})
    b.post(f"/status/{id_a}/batal", data={"csrf_token": csrf(b)})
    assert app_aktif(id_a), "laporan A tidak boleh terhapus oleh perangkat B"


def test_perangkat_sama_diarahkan_ke_laporannya_sendiri(app):
    a = buat_klien(app)
    id_pertama = id_dari_redirect(kirim_laporan(a))
    id_kedua = id_dari_redirect(kirim_laporan(a))
    assert id_kedua == id_pertama


def test_batas_laporan_aktif_per_ip(app):
    from app import keamanan

    for _ in range(keamanan.BATAS_AKTIF_PER_IP):
        assert id_dari_redirect(kirim_laporan(buat_klien(app, ip="36.80.2.2")))
    ditolak = kirim_laporan(buat_klien(app, ip="36.80.2.2"))
    assert id_dari_redirect(ditolak) is None


# ---------- Blokir laporan palsu ----------


def test_laporan_palsu_hanya_memblokir_perangkat_pelapor(app):
    pawang = login_pawang(app)
    iseng = buat_klien(app, ip="36.80.3.3")
    id_palsu = id_dari_redirect(kirim_laporan(iseng))

    pawang.post(f"/petugas/aksi/{id_palsu}", data={"csrf_token": csrf(pawang), "aksi": "palsu"})

    assert id_dari_redirect(kirim_laporan(iseng)) is None, "perangkat iseng harus terblokir"
    tetangga = buat_klien(app, ip="36.80.3.3")
    assert id_dari_redirect(kirim_laporan(tetangga)), "pengunjung lain di IP sama tetap bisa melapor"


def test_ip_diblokir_setelah_banyak_perangkat_berulah(app):
    from app import keamanan

    pawang = login_pawang(app)
    for _ in range(keamanan.BATAS_PERANGKAT_NAKAL_PER_IP):
        iseng = buat_klien(app, ip="36.80.4.4")
        id_palsu = id_dari_redirect(kirim_laporan(iseng))
        pawang.post(f"/petugas/aksi/{id_palsu}", data={"csrf_token": csrf(pawang), "aksi": "palsu"})

    baru = buat_klien(app, ip="36.80.4.4")
    assert id_dari_redirect(kirim_laporan(baru)) is None


def test_buka_blokir_hanya_di_area_sendiri(app):
    pawang_uluwatu = login_pawang(app, "made_uluwatu")
    pawang_sangeh = login_pawang(app, "nyoman_sangeh", ip="10.9.9.8")
    iseng = buat_klien(app)
    id_palsu = id_dari_redirect(kirim_laporan(iseng))
    pawang_uluwatu.post(
        f"/petugas/aksi/{id_palsu}", data={"csrf_token": csrf(pawang_uluwatu), "aksi": "palsu"}
    )

    from app import database

    with database.get_koneksi() as conn:
        blokir_id = conn.execute("SELECT id FROM blokir_ip").fetchone()[0]

    pawang_sangeh.post(f"/petugas/hapus-blokir/{blokir_id}", data={"csrf_token": csrf(pawang_sangeh)})
    with database.get_koneksi() as conn:
        assert conn.execute("SELECT COUNT(*) FROM blokir_ip").fetchone()[0] == 1

    pawang_uluwatu.post(
        f"/petugas/hapus-blokir/{blokir_id}", data={"csrf_token": csrf(pawang_uluwatu)}
    )
    with database.get_koneksi() as conn:
        assert conn.execute("SELECT COUNT(*) FROM blokir_ip").fetchone()[0] == 0


# ---------- Foto ----------


def test_foto_hanya_untuk_pemilik_dan_petugas_area(app):
    a = buat_klien(app)
    id_a = id_dari_redirect(kirim_laporan(a, foto=PNG_KECIL))

    from app import database

    with database.get_koneksi() as conn:
        nama = conn.execute("SELECT foto_filename FROM laporan WHERE id = ?", (id_a,)).fetchone()[0]

    assert a.get(f"/foto/{nama}").status_code == 200
    assert buat_klien(app, ip="36.80.5.5").get(f"/foto/{nama}").status_code == 404
    assert login_pawang(app, "made_uluwatu").get(f"/foto/{nama}").status_code == 200
    assert login_pawang(app, "nyoman_sangeh", ip="10.9.9.7").get(f"/foto/{nama}").status_code == 404
    assert a.get("/foto/..%2Fdatabase.db").status_code == 404
    assert a.get(f"/static/uploads/{nama}").status_code == 404


# ---------- Login petugas ----------


def test_kunci_login_tersimpan_di_database(app):
    klien = buat_klien(app, ip="10.7.7.7")
    for _ in range(5):
        klien.post(
            "/petugas/login",
            data={"csrf_token": csrf(klien), "username": "made_uluwatu", "password": "salah"},
        )

    from app import keamanan

    boleh, _ = keamanan.cek_kunci_login("10.7.7.7")
    assert not boleh

    # Password benar pun ditolak selama terkunci
    resp = klien.post(
        "/petugas/login",
        data={"csrf_token": csrf(klien), "username": "made_uluwatu", "password": "pawang123"},
    )
    assert resp.headers["Location"].endswith("/petugas/login")


# ---------- Mode produksi ----------


def _impor_app(tmp_path, **env_tambahan):
    env = {k: v for k, v in os.environ.items() if k not in ("FLASK_SECRET_KEY", "PAWANG_PASSWORD_AWAL")}
    env.update(DATA_DIR=str(tmp_path), RENDER="1", **env_tambahan)
    kode = "import app; print(len(app.database.akun_masih_password_demo()), app.sistem.ambil_semua_pawang().__len__())"
    return subprocess.run(
        [sys.executable, "-c", kode], cwd=ROOT, env=env, capture_output=True, text=True
    )


def test_produksi_wajib_secret_key(tmp_path):
    hasil = _impor_app(tmp_path)
    assert hasil.returncode != 0
    assert "FLASK_SECRET_KEY" in hasil.stderr


def test_produksi_tanpa_password_awal_tidak_membuat_akun_demo(tmp_path):
    hasil = _impor_app(tmp_path, FLASK_SECRET_KEY="x" * 64)
    assert hasil.returncode == 0, hasil.stderr
    assert hasil.stdout.split() == ["0", "0"]


def test_produksi_dengan_password_awal(tmp_path):
    hasil = _impor_app(tmp_path, FLASK_SECRET_KEY="x" * 64, PAWANG_PASSWORD_AWAL="rahasia-panjang-123")
    assert hasil.returncode == 0, hasil.stderr
    assert hasil.stdout.split() == ["0", "5"]


def test_area_undiksha_denpasar_hanya_adi_murdana(app):
    klien = buat_klien(app, ip="36.80.6.6")
    resp = klien.get("/api/cek-lokasi?lat=-8.70595&lng=115.21865")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["valid"] is True
    assert data["area_kode"] == "undiksha"
    assert len(data["daftar_pawang"]) == 1
    assert data["pawang_terdekat"]["nama"] == "Adi Murdana"

    # Titik luar area Denpasar Utara tetap ditolak geofencing
    luar = klien.get("/api/cek-lokasi?lat=-8.6500&lng=115.2167").get_json()
    assert luar["valid"] is False


def test_live_tracking_dua_arah_nama_pelapor_dan_multi_foto(app):
    import io

    # Belum login -> 401
    tamu = buat_klien(app, ip="36.80.7.1")
    assert tamu.post("/petugas/api/lokasi", json={"lat": -8.70525, "lng": 115.21944}).status_code == 401
    assert tamu.get("/petugas/api/live-tracking").status_code == 401

    # Adi Murdana login dan kirim GPS tanpa CSRF -> 403
    adi = login_pawang(app, "adi_undiksha", ip="10.9.9.11")
    assert adi.post("/petugas/api/lokasi", json={"lat": -8.70525, "lng": 115.21944}).status_code == 403

    tok_adi = csrf(adi)
    # Koordinat tidak valid -> 400
    assert (
        adi.post(
            "/petugas/api/lokasi",
            json={"lat": 999, "lng": 115.21944},
            headers={"X-CSRF-Token": tok_adi},
        ).status_code
        == 400
    )

    # Adi aktifkan GPS live dari Lapangan Pegok
    res_gps = adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70525, "lng": 115.21944},
        headers={"X-CSRF-Token": tok_adi},
    )
    assert res_gps.status_code == 200
    assert res_gps.get_json()["dalam_area"] is True

    # 4 foto ditolak (maks 3 foto)
    pelapor = buat_klien(app, ip="36.80.7.2")
    tok_user = csrf(pelapor)
    resp_4foto = pelapor.post(
        "/lapor",
        data={
            "csrf_token": tok_user,
            "website": "",
            "nama_pelapor": "Budi Santoso",
            "jenis_barang": "HP",
            "warna_baju": "Hitam",
            "lat": "-8.70595",
            "lng": "115.21865",
            "foto": [
                (io.BytesIO(PNG_KECIL), f"f{i}.png") for i in range(4)
            ],
        },
        content_type="multipart/form-data",
    )
    assert id_dari_redirect(resp_4foto) is None

    # 3 foto diterima beserta nama pelapor
    resp_3foto = pelapor.post(
        "/lapor",
        data={
            "csrf_token": tok_user,
            "website": "",
            "nama_pelapor": "Budi Santoso",
            "jenis_barang": "HP",
            "warna_baju": "Hitam",
            "lat": "-8.70595",
            "lng": "115.21865",
            "foto": [
                (io.BytesIO(PNG_KECIL), f"f{i}.png") for i in range(3)
            ],
        },
        content_type="multipart/form-data",
    )
    id_lap = id_dari_redirect(resp_3foto)
    assert id_lap is not None

    from app import database
    from models import Laporan

    with database.get_koneksi() as conn:
        foto_raw = conn.execute("SELECT foto_filename FROM laporan WHERE id = ?", (id_lap,)).fetchone()[0]
    daftar_foto = Laporan.parse_daftar_foto(foto_raw)
    assert len(daftar_foto) == 3
    for fn in daftar_foto:
        assert pelapor.get(f"/foto/{fn}").status_code == 200
        assert adi.get(f"/foto/{fn}").status_code == 200
        assert tamu.get(f"/foto/{fn}").status_code == 404

    # Nama pelapor tampil di halaman status & dashboard petugas
    assert "Budi Santoso" in pelapor.get("/status").get_data(as_text=True)
    assert "Budi Santoso" in adi.get("/petugas/dashboard").get_data(as_text=True)

    # User pindah lokasi -> update live tracking ke backend
    assert (
        tamu.post(
            "/api/status/lokasi",
            json={"lat": -8.70560, "lng": 115.21890},
            headers={"X-CSRF-Token": csrf(tamu)},
        ).status_code
        == 404
    )
    res_user_move = pelapor.post(
        "/api/status/lokasi",
        json={"lat": -8.70560, "lng": 115.21890},
        headers={"X-CSRF-Token": tok_user},
    )
    assert res_user_move.status_code == 200

    # Peta live di dashboard pawang langsung menerima koordinat terbaru user & nama pelapor
    live_dash = adi.get("/petugas/api/live-tracking").get_json()
    assert live_dash["pawang"]["nama"] == "Adi Murdana"
    assert live_dash["pawang"]["gps_live"] is True
    assert len(live_dash["laporan"]) == 1
    assert live_dash["laporan"][0]["nama_pelapor"] == "Budi Santoso"
    assert abs(live_dash["laporan"][0]["lat"] - (-8.70560)) < 1e-6
    assert abs(live_dash["laporan"][0]["lng"] - 115.21890) < 1e-6

    # Adi ambil laporan & bergerak mendekat -> user menerima posisi live terbaru Adi
    adi.post(f"/petugas/aksi/{id_lap}", data={"csrf_token": tok_adi, "aksi": "ambil"})
    st_awal = pelapor.post("/api/status", headers={"X-CSRF-Token": tok_user}).get_json()
    assert st_awal["status"] == "diproses"
    assert st_awal["pawang_gps_live"] is True

    adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70555, "lng": 115.21895},
        headers={"X-CSRF-Token": tok_adi},
    )
    st_gerak = pelapor.post("/api/status", headers={"X-CSRF-Token": tok_user}).get_json()
    assert st_gerak["jarak_pawang"] < st_awal["jarak_pawang"]

    # Saat Adi logout, GPS live otomatis nonaktif
    adi.post("/petugas/logout", data={"csrf_token": tok_adi})
    st_after = pelapor.post("/api/status", headers={"X-CSRF-Token": tok_user}).get_json()
    assert st_after["pawang_gps_live"] is False


def test_debug_tidak_menyala_secara_default():
    teks = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "debug=True" not in teks


def test_security_headers_dan_gzip(app):
    klien = buat_klien(app)
    resp = klien.get("/", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in resp.headers.get("Content-Security-Policy", "")
    assert resp.headers.get("Content-Encoding") == "gzip"


def test_open_redirect_ganti_bahasa_ditolak(app):
    klien = buat_klien(app)
    for referer in (
        "http://localhost//evil.com/phish",
        "http://localhost/\\evil.com",
        "https://evil.com/login",
    ):
        resp = klien.get("/lang/en", headers={"Referer": referer})
        assert resp.status_code == 302
        assert resp.headers["Location"] in ("/", "http://localhost/")


def test_rotasi_csrf_saat_login_dan_logout(app):
    klien = buat_klien(app, ip="10.8.8.1")
    klien.get("/petugas/login")
    tok_awal = csrf(klien)
    resp_login = klien.post(
        "/petugas/login",
        data={"csrf_token": tok_awal, "username": "adi_undiksha", "password": "pawang123"},
    )
    assert resp_login.headers["Location"].endswith("/petugas/dashboard")
    tok_login = csrf(klien)
    assert tok_login != tok_awal

    klien.post("/petugas/logout", data={"csrf_token": tok_login})
    tok_logout = csrf(klien)
    assert tok_logout != tok_login


def test_kunci_login_per_username_lintas_ip(app):
    from app import keamanan

    for idx in range(keamanan.BATAS_GAGAL_LOGIN_USERNAME):
        k = buat_klien(app, ip=f"10.6.0.{idx + 1}")
        k.get("/petugas/login")
        k.post(
            "/petugas/login",
            data={"csrf_token": csrf(k), "username": "adi_undiksha", "password": "salah"},
        )

    k_baru = buat_klien(app, ip="10.6.9.99")
    k_baru.get("/petugas/login")
    resp = k_baru.post(
        "/petugas/login",
        data={"csrf_token": csrf(k_baru), "username": "adi_undiksha", "password": "pawang123"},
    )
    assert resp.headers["Location"].endswith("/petugas/login")


def test_auto_kompres_foto_dan_tolak_polyglot(app):
    import io
    from PIL import Image

    # 1. File polyglot / rusak dengan header PNG palsu harus ditolak
    k1 = buat_klien(app, ip="36.80.8.1")
    polyglot = b"\x89PNG\r\n\x1a\n<script>alert(1)</script>"
    resp_palsu = kirim_laporan(k1, foto=polyglot)
    assert id_dari_redirect(resp_palsu) is None

    # 2. Foto resolusi besar (2200x1600) otomatis diperkecil ke <= 1280px & dikompres
    buf = io.BytesIO()
    img_besar = Image.new("RGB", (2200, 1600), color=(40, 120, 90))
    img_besar.save(buf, format="PNG")
    raw_bytes = buf.getvalue()

    k2 = buat_klien(app, ip="36.80.8.2")
    id_ok = id_dari_redirect(kirim_laporan(k2, foto=raw_bytes))
    assert id_ok is not None

    from app import UPLOAD_DIR, database

    with database.get_koneksi() as conn:
        nama = conn.execute("SELECT foto_filename FROM laporan WHERE id = ?", (id_ok,)).fetchone()[0]
    assert nama.endswith(".jpg")
    hasil_path = UPLOAD_DIR / nama
    with Image.open(hasil_path) as hasil_img:
        assert max(hasil_img.size) <= 1280
        assert hasil_img.format == "JPEG"
    resp_foto = k2.get(f"/foto/{nama}")
    assert resp_foto.status_code == 200
    assert resp_foto.headers.get("Content-Type") == "image/jpeg"
    assert resp_foto.headers.get("X-Content-Type-Options") == "nosniff"


def test_gps_pelapor_di_luar_batas_ditolak(app):
    k = buat_klien(app, ip="36.80.8.3")
    id_lap = id_dari_redirect(kirim_laporan(k))
    assert id_lap is not None
    resp = k.post(
        "/api/status/lokasi",
        json={"lat": 35.6895, "lng": 139.6917},
        headers={"X-CSRF-Token": csrf(k)},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "out_of_bounds"


def test_live_tracking_gabungan_versi_dan_sqlite_wal(app):
    from app import database

    with database.get_koneksi() as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        idx_names = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index';").fetchall()
        }
    assert mode.lower() == "wal"
    assert "idx_laporan_area_status" in idx_names

    adi = login_pawang(app, "adi_undiksha", ip="10.9.9.12")
    data = adi.get("/petugas/api/live-tracking").get_json()
    assert "versi" in data
    assert "pawang_tersedia" in data
    assert "tugas_menunggu" in data


def test_log_selesai_hanya_petugas_get_dan_blokir_url_status_id(app):
    pelapor = buat_klien(app, ip="36.80.9.1")
    orang_lain = buat_klien(app, ip="36.80.9.2")
    id_lap = id_dari_redirect(kirim_laporan(pelapor))
    assert id_lap is not None

    # Akses /status/6 atau /status/<id_lap> ditolak untuk semua pengunjung (termasuk pelapornya)
    for klien in (orang_lain, pelapor):
        r6 = klien.get("/status/6")
        assert r6.status_code == 302
        assert r6.headers["Location"] in ("/", "http://localhost/")
        r_id = klien.get(f"/status/{id_lap}")
        assert r_id.status_code == 302
        assert r_id.headers["Location"] in ("/", "http://localhost/")

    # GET /api/status, GET /api/status/6, dan GET /petugas/api/log tanpa login ditolak
    assert pelapor.get("/api/status").status_code == 405
    assert pelapor.get("/api/status/6").status_code == 404
    assert orang_lain.get("/petugas/api/log").status_code == 401

    # Petugas menyelesaikan laporan -> log masuk log_selesai
    pawang = login_pawang(app, "made_uluwatu", ip="10.9.9.21")
    pawang.post(f"/petugas/aksi/{id_lap}", data={"csrf_token": csrf(pawang), "aksi": "selesai"})

    # User/pelapor tidak boleh bisa membaca log selesai lewat /status atau /api/status:
    # hanya layar penutup tanpa rincian, lalu diarahkan ke riwayat miliknya sendiri
    st_page = pelapor.get("/status")
    assert st_page.status_code == 200
    html_tutup = st_page.get_data(as_text=True)
    for rincian in ("Hitam", "I Made Surya", f"#{id_lap}"):
        assert rincian not in html_tutup
    assert pelapor.get("/status").headers["Location"].endswith("/riwayat")

    # Set ulang penanda sesi pelapor untuk memastikan /api/status setelah selesai hanya kembalikan cleared
    r_api = pelapor.post("/api/status", headers={"X-CSRF-Token": csrf(pelapor)})
    assert r_api.status_code == 404

    # Petugas terautentikasi dapat mengambil log selesai via GET /petugas/api/log (bukan POST)
    assert pawang.post("/petugas/api/log", data={"csrf_token": csrf(pawang)}).status_code == 405
    res_log = pawang.get("/petugas/api/log")
    assert res_log.status_code == 200
    body = res_log.get_json()
    assert len(body["log_selesai"]) == 1
    entri = body["log_selesai"][0]
    assert entri["laporan_id"] == id_lap
    assert "perangkat_id" not in entri
    assert "ip_pelapor" not in entri


def test_pawang_luar_area_tidak_dibocorkan_ke_pengunjung(app):
    undiksha_titik = {"lat": "-8.70595", "lng": "115.21865"}

    def lapor_undiksha(klien):
        return klien.post(
            "/lapor",
            data={
                "csrf_token": csrf(klien),
                "website": "",
                "jenis_barang": "HP",
                "warna_baju": "Hitam",
                **undiksha_titik,
            },
        )

    # 1. Pengunjung di luar area terdaftar (Tabanan & Denpasar luar area) ditolak tanpa daftar pawang
    tamu = buat_klien(app, ip="36.80.10.1")
    tabanan = tamu.get("/api/cek-lokasi?lat=-8.5413&lng=115.1252").get_json()
    assert tabanan["valid"] is False
    assert "daftar_pawang" not in tabanan

    denpasar_luar = tamu.get("/api/cek-lokasi?lat=-8.6500&lng=115.2167").get_json()
    assert denpasar_luar["valid"] is False
    assert "daftar_pawang" not in denpasar_luar

    # 2. Pawang Undiksha (adi_undiksha) mengirim GPS di Tabanan -> pengunjung di Undiksha Denpasar
    # tidak boleh melihat lokasi pawang di Tabanan.
    adi = login_pawang(app, "adi_undiksha", ip="10.9.9.51")
    tok_adi = csrf(adi)
    res_tabanan = adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.5413, "lng": 115.1252},
        headers={"X-CSRF-Token": tok_adi},
    )
    assert res_tabanan.status_code == 200
    assert res_tabanan.get_json()["dalam_area"] is False

    cek_undiksha = tamu.get("/api/cek-lokasi?lat=-8.70595&lng=115.21865").get_json()
    assert cek_undiksha["valid"] is True
    assert cek_undiksha["daftar_pawang"] == []
    assert cek_undiksha["pawang_terdekat"] is None
    assert cek_undiksha["jumlah_tersedia"] == 0

    # 3. Laporan baru masuk antrean (tidak ditugaskan ke pawang yang berada di Tabanan)
    id_lap = id_dari_redirect(lapor_undiksha(tamu))
    assert id_lap is not None
    st_antre = tamu.post("/api/status", headers={"X-CSRF-Token": csrf(tamu)}).get_json()
    assert st_antre["status"] == "menunggu"
    assert st_antre["id_pawang"] is None
    assert st_antre["pawang_lat"] is None
    assert st_antre["pawang_lng"] is None
    assert st_antre["pawang_gps_live"] is False

    # 4. Saat pawang kembali ke dalam area Undiksha Denpasar, barulah muncul di cek-lokasi
    res_masuk = adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70525, "lng": 115.21944},
        headers={"X-CSRF-Token": tok_adi},
    )
    assert res_masuk.get_json()["dalam_area"] is True

    cek_lagi = tamu.get("/api/cek-lokasi?lat=-8.70595&lng=115.21865").get_json()
    assert [p["nama"] for p in cek_lagi["daftar_pawang"]] == ["Adi Murdana"]
    assert cek_lagi["jumlah_tersedia"] == 1

    # 5. Jika pawang sudah ditugaskan ('menunggu') lalu keluar ke Tabanan, tugas dilepas otomatis
    pelapor2 = buat_klien(app, ip="36.80.10.2")
    id_lap2 = id_dari_redirect(lapor_undiksha(pelapor2))
    assert id_lap2 is not None
    st2_awal = pelapor2.post("/api/status", headers={"X-CSRF-Token": csrf(pelapor2)}).get_json()
    assert st2_awal["id_pawang"] is not None

    adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.5413, "lng": 115.1252},
        headers={"X-CSRF-Token": tok_adi},
    )
    st2_lepas = pelapor2.post("/api/status", headers={"X-CSRF-Token": csrf(pelapor2)}).get_json()
    assert st2_lepas["id_pawang"] is None
    assert st2_lepas["pawang_lat"] is None
    assert st2_lepas["pawang_lng"] is None


# ---------- helper ----------


def app_aktif(laporan_id: int) -> bool:
    from app import sistem

    return sistem.laporan_masih_aktif(laporan_id)
