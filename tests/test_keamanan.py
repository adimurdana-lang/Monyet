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
    assert "Budi Santoso" in pelapor.get(f"/status/{id_lap}").get_data(as_text=True)
    assert "Budi Santoso" in adi.get("/petugas/dashboard").get_data(as_text=True)

    # User pindah lokasi -> update live tracking ke backend
    assert (
        tamu.post(
            f"/api/status/{id_lap}/lokasi",
            json={"lat": -8.70560, "lng": 115.21890},
            headers={"X-CSRF-Token": csrf(tamu)},
        ).status_code
        == 404
    )
    res_user_move = pelapor.post(
        f"/api/status/{id_lap}/lokasi",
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
    st_awal = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_awal["status"] == "diproses"
    assert st_awal["pawang_gps_live"] is True

    adi.post(
        "/petugas/api/lokasi",
        json={"lat": -8.70555, "lng": 115.21895},
        headers={"X-CSRF-Token": tok_adi},
    )
    st_gerak = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_gerak["jarak_pawang"] < st_awal["jarak_pawang"]

    # Saat Adi logout, GPS live otomatis nonaktif
    adi.post("/petugas/logout", data={"csrf_token": tok_adi})
    st_after = pelapor.get(f"/api/status/{id_lap}").get_json()
    assert st_after["pawang_gps_live"] is False


def test_debug_tidak_menyala_secara_default():
    teks = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "debug=True" not in teks


# ---------- helper ----------


def app_aktif(laporan_id: int) -> bool:
    from app import sistem

    return sistem.laporan_masih_aktif(laporan_id)
