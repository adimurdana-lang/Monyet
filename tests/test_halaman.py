from conftest import PNG_KECIL, buat_klien, csrf, id_dari_redirect, kirim_laporan, login_pawang


def test_halaman_utama_memuat_leaflet_dengan_sri(app):
    html = buat_klien(app).get("/").get_data(as_text=True)
    assert 'integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="' in html


def test_status_dan_dashboard_dirender(app):
    a = buat_klien(app)
    id_a = id_dari_redirect(kirim_laporan(a, foto=PNG_KECIL))
    status = a.get("/status").get_data(as_text=True)
    assert "/foto/" in status and "/static/uploads/" not in status

    pawang = login_pawang(app)
    pawang.post(f"/petugas/aksi/{id_a}", data={"csrf_token": csrf(pawang), "aksi": "palsu"})
    dash = pawang.get("/petugas/dashboard")
    assert dash.status_code == 200
    assert "Perangkat " in dash.get_data(as_text=True)
    assert pawang.get("/petugas/api/versi").status_code == 200


def test_form_dropdown_dan_kirim_multi_barang(app):
    from conftest import ULUWATU

    klien = buat_klien(app)
    resp = klien.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "badge-free" not in html
    assert ">--" not in html
    assert "--<" not in html
    assert "initCustomSelects();" in html
    assert "jalankanGps();" in html
    assert '<select id="select-lokasi"' in html
    assert '<select id="select-barang"' in html
    assert '<select id="warna_baju"' in html
    assert '<select id="select-jenis-pakaian"' in html
    assert '<select id="select-aksesori-pakaian"' in html

    css = (app.static_folder and ( __import__("pathlib").Path(app.static_folder) / "css" / "style.css").read_text(encoding="utf-8")) or ""
    assert ".hp-field {" in css
    assert ".cselect-menu {" in css

    # Kirim 1 barang + dropdown ciri pakaian dengan salah satu dropdown dibiarkan kosong ("")
    resp_single = klien.post(
        "/lapor",
        data={
            "csrf_token": csrf(klien),
            "website": "",
            "jenis_barang": "Kacamata",
            "warna_baju": "Biru",
            "ciri_pakaian": ["Kaos", ""],
            **ULUWATU,
        },
    )
    id_single = id_dari_redirect(resp_single)
    assert id_single is not None
    status_single = klien.get("/status").get_data(as_text=True)
    assert "Kacamata" in status_single
    assert "Biru" in status_single
    assert "Kaos" in status_single

    # Perangkat baru kirim multi-barang termasuk "Lainnya" + 2 dropdown ciri pakaian
    klien2 = buat_klien(app, ip="10.0.0.2")
    resp_multi = klien2.post(
        "/lapor",
        data={
            "csrf_token": csrf(klien2),
            "website": "",
            "jenis_barang": ["HP", "Lainnya"],
            "barang_lainnya": "Dompet kulit",
            "warna_baju": "Hitam",
            "ciri_pakaian": ["Kemeja", "Bawa Ransel"],
            **ULUWATU,
        },
    )
    id_multi = id_dari_redirect(resp_multi)
    assert id_multi is not None
    status_multi = klien2.get("/status").get_data(as_text=True)
    assert "HP, Lainnya (Dompet kulit)" in status_multi
    assert "Kemeja, Bawa Ransel" in status_multi


def test_halaman_status_kosong_dan_redirect_aktif(app):
    klien = buat_klien(app)
    kosong = klien.get("/status", follow_redirects=True)
    assert kosong.status_code == 200
    assert "Belum ada laporan" in kosong.get_data(as_text=True)

    id_lapor = id_dari_redirect(kirim_laporan(klien))
    assert id_lapor is not None
    aktif = klien.get("/status")
    assert aktif.status_code == 200
    assert "Estimasi waktu tiba" in aktif.get_data(as_text=True)
    tolak_id = klien.get(f"/status/{id_lapor}")
    assert tolak_id.status_code == 302
    assert tolak_id.headers["Location"] in ("/", "http://localhost/")


def test_perhitungan_eta_dan_rute_biru(app):
    from datetime import timedelta
    from models.laporan import Laporan
    from models.lokasi import Lokasi
    from services.sistem_pawang import SistemPawang
    from services.waktu import sekarang

    assert Lokasi.estimasi_menit_dari_jarak(25, buffer_menit=0) == 1
    assert Lokasi.estimasi_menit_dari_jarak(300, buffer_menit=0) == 5
    assert Lokasi.estimasi_menit_dari_jarak(300, buffer_menit=1) == 6
    assert Lokasi.estimasi_menit_dari_jarak(300, buffer_menit=0, sudah_jarak_rute=True) == 4
    assert Lokasi.estimasi_menit_dari_jarak(1500, buffer_menit=0) == 24

    eta_tunggu = SistemPawang.hitung_eta(300, Laporan.STATUS_MENUNGGU)
    assert eta_tunggu["eta_menit"] == 6
    assert eta_tunggu["eta_sisa_menit"] == 6
    assert eta_tunggu["eta_jam_tiba"] is not None

    mulai_lama = (sekarang() - timedelta(minutes=10)).isoformat(timespec="seconds")
    eta_lewat = SistemPawang.hitung_eta(300, Laporan.STATUS_DIPROSES, updated_at=mulai_lama)
    assert eta_lewat["eta_menit"] == 5
    assert eta_lewat["eta_sisa_menit"] == 0

    assert SistemPawang.hitung_eta(300, Laporan.STATUS_SELESAI)["eta_menit"] is None

    klien = buat_klien(app)
    cek = klien.get("/api/cek-lokasi?lat=-8.8291&lng=115.0849")
    assert cek.status_code == 200
    data_cek = cek.get_json()
    assert data_cek["valid"] is True
    assert isinstance(data_cek["pawang_terdekat"]["eta_menit"], int)
    assert all(isinstance(p["eta_menit"], int) for p in data_cek["daftar_pawang"])

    id_lapor = id_dari_redirect(kirim_laporan(klien))
    api_st = klien.post("/api/status", headers={"X-CSRF-Token": csrf(klien)}).get_json()
    assert isinstance(api_st["eta_menit"], int)
    assert api_st["eta_sisa_menit"] == api_st["eta_menit"]
    assert api_st["eta_jam_tiba"] is not None

    html_st = klien.get("/status").get_data(as_text=True)
    assert "Estimasi waktu tiba" in html_st
    assert "ambilRuteJalanKaki" in html_st
    assert "#2563eb" in html_st

    pawang = login_pawang(app)
    pawang.post(f"/petugas/aksi/{id_lapor}", data={"csrf_token": csrf(pawang), "aksi": "ambil"})
    api_st2 = klien.post("/api/status", headers={"X-CSRF-Token": csrf(klien)}).get_json()
    assert api_st2["status"] == "diproses"
    assert isinstance(api_st2["eta_detik_total"], int)
    assert isinstance(api_st2["eta_berlalu_detik"], int)


def test_simulasi_lokasi_dashboard_pawang(app):
    pawang = login_pawang(app, "made_uluwatu", ip="10.9.9.20")
    dash_html = pawang.get("/petugas/dashboard").get_data(as_text=True)
    assert 'id="select-lokasi-pawang"' in dash_html
    assert "Pos Pura Utama Uluwatu" in dash_html
    assert "uluwatu_parkir" in dash_html
    assert "undiksha_auditorium" in dash_html
    assert "terapkanSimulasiPawang" in dash_html

    res = pawang.post(
        "/petugas/api/lokasi",
        json={"lat": -8.8276, "lng": 115.0876},
        headers={"X-CSRF-Token": csrf(pawang)},
    )
    assert res.status_code == 200
    assert res.get_json()["ok"] is True

    live = pawang.get("/petugas/api/live-tracking").get_json()
    assert live["pawang"]["gps_live"] is True
    assert abs(live["pawang"]["lat"] - (-8.8276)) < 1e-6
    assert abs(live["pawang"]["lng"] - 115.0876) < 1e-6


def test_audit_uiux_dan_alur_regression(app):
    # 1. Form memiliki novalidate dan minlength="2" untuk input Lainnya
    klien = buat_klien(app, ip="10.9.9.30")
    html_home = klien.get("/").get_data(as_text=True)
    assert 'id="bagian-form" class="proper-form" novalidate' in html_home
    assert 'id="barang_lainnya"' in html_home and 'minlength="2"' in html_home

    # 2. Halaman login CSS menyusun flash-note di atas kartu login (kolom)
    css = (
        __import__("pathlib").Path(app.static_folder) / "css" / "style.css"
    ).read_text(encoding="utf-8")
    assert "flex-direction: column;" in css
    assert "isolation: isolate;" in css

    # 3. Menekan "Sedang sibuk" saat sedang menangani tugas tidak memicu error palsu
    id_lapor = id_dari_redirect(kirim_laporan(klien))
    pawang = login_pawang(app, "made_uluwatu", ip="10.9.9.31")
    pawang.post(f"/petugas/aksi/{id_lapor}", data={"csrf_token": csrf(pawang), "aksi": "ambil"})

    resp_sibuk = pawang.post(
        "/petugas/status-diri",
        data={"csrf_token": csrf(pawang), "status": "sibuk"},
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "Tidak bisa ubah ke Tersedia" not in resp_sibuk

    resp_tersedia = pawang.post(
        "/petugas/status-diri",
        data={"csrf_token": csrf(pawang), "status": "tersedia"},
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "Tidak bisa ubah ke Tersedia" in resp_tersedia

    # 4. Layar penutup /status tidak menandai tab Riwayat sebagai aktif
    pawang.post(f"/petugas/aksi/{id_lapor}", data={"csrf_token": csrf(pawang), "aksi": "palsu"})
    html_tutup = klien.get("/status").get_data(as_text=True)
    assert "Laporanmu ditandai palsu" in html_tutup
    assert 'href="/riwayat"\n        class="float-nav-item "' in html_tutup or 'class="float-nav-item "' in html_tutup
    assert 'href="/riwayat"\n        class="float-nav-item is-active"' not in html_tutup

