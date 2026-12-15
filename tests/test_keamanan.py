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
    id_b = id_dari_redirect(kirim_laporan(b))

    assert id_a and id_b and id_a != id_b, "perangkat kedua harus bisa membuat laporannya sendiri"

    # B tidak boleh membuka status atau API status laporan A
    assert b.get(f"/status/{id_a}").status_code == 302
    assert b.get(f"/api/status/{id_a}").status_code == 404
    assert a.get(f"/status/{id_a}").status_code == 200


def test_perangkat_lain_tidak_bisa_membatalkan_laporan(app):
    a = buat_klien(app, ip="36.80.1.1")
    b = buat_klien(app, ip="36.80.1.1")
    id_a = id_dari_redirect(kirim_laporan(a))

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
    assert hasil.stdout.split() == ["0", "6"]


def test_area_undiksha_denpasar_geofencing_dan_pawang(app):
    klien = buat_klien(app, ip="36.80.6.6")
    resp = klien.get("/api/cek-lokasi?lat=-8.70595&lng=115.21865")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["valid"] is True
    assert data["area_kode"] == "undiksha"
    assert len(data["daftar_pawang"]) == 2
    assert data["pawang_terdekat"]["nama"] == "I Putu Gede"

    # Titik luar area Denpasar Utara tetap ditolak geofencing
    luar = klien.get("/api/cek-lokasi?lat=-8.6500&lng=115.2167").get_json()
    assert luar["valid"] is False


def test_pawang_gps_live_dan_komang_otw_realtime(app):
    # Belum login -> 401
    tamu = buat_klien(app, ip="36.80.7.1")
    assert tamu.post("/petugas/api/lokasi", json={"lat": -8.70525, "lng": 115.21944}).status_code == 401

    # Komang login dan kirim GPS tanpa CSRF -> 403
    komang = login_pawang(app, "komang_undiksha", ip="10.9.9.11")
    assert komang.post("/petugas/api/lokasi", json={"lat": -8.70525, "lng": 115.21944}).status_code == 403

    tok = csrf(komang)
    # Koordinat tidak valid -> 400
    assert (
        komang.post(
            "/petugas/api/lokasi",
            json={"lat": 999, "lng": 115.21944},
            headers={"X-CSRF-Token": tok},
        ).status_code
        == 400
    )

    # Komang aktifkan GPS live dari Lapangan Pegok (lebih jauh dari Putu yg offline di Auditorium)
    res_gps = komang.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70525, "lng": 115.21944},
        headers={"X-CSRF-Token": tok},
    )
    assert res_gps.status_code == 200
    assert res_gps.get_json()["dalam_area"] is True

    # User di Auditorium Undiksha melapor -> otomatis diprioritaskan ke Komang (GPS live aktif)
    pelapor = buat_klien(app, ip="36.80.7.2")
    cek = pelapor.get("/api/cek-lokasi?lat=-8.70595&lng=115.21865").get_json()
    assert cek["valid"] is True
    assert cek["pawang_terdekat"]["nama"] == "I Komang Adi"
    assert any(p["nama"] == "I Komang Adi" and p["gps_live"] is True for p in cek["daftar_pawang"])

    resp_lapor = pelapor.post(
        "/lapor",
        data={
            "csrf_token": csrf(pelapor),
            "website": "",
            "jenis_barang": "HP",
            "warna_baju": "Hitam",
            "lat": "-8.70595",
            "lng": "115.21865",
        },
        content_type="multipart/form-data",
    )
    id_lap = id_dari_redirect(resp_lapor)
    assert id_lap is not None

    # Komang klik Menuju lokasi (OTW)
    komang.post(f"/petugas/aksi/{id_lap}", data={"csrf_token": tok, "aksi": "ambil"})
    st_awal = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_awal["status"] == "diproses"
    assert st_awal["pawang_gps_live"] is True
    assert st_awal["nama_pawang"] == "I Komang Adi"
    jarak_awal = st_awal["jarak_pawang"]

    # Komang berjalan makin dekat ke user -> posisi & jarak di /api/status/<id> ikut berubah live
    res_gerak = komang.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70585, "lng": 115.21868},
        headers={"X-CSRF-Token": tok},
    )
    assert res_gerak.status_code == 200
    st_gerak = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_gerak["pawang_gps_live"] is True
    assert abs(st_gerak["pawang_lat"] - (-8.70585)) < 1e-6
    assert abs(st_gerak["pawang_lng"] - 115.21868) < 1e-6
    assert st_gerak["jarak_pawang"] < jarak_awal

    # Saat Komang logout, GPS live otomatis nonaktif
    komang.post("/petugas/logout", data={"csrf_token": tok})
    st_after = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_after["pawang_gps_live"] is False


def test_debug_tidak_menyala_secara_default():
    teks = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "debug=True" not in teks


# ---------- helper ----------


def app_aktif(laporan_id: int) -> bool:
    from app import sistem

    return sistem.laporan_masih_aktif(laporan_id)
