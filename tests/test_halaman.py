from conftest import PNG_KECIL, buat_klien, csrf, id_dari_redirect, kirim_laporan, login_pawang


def test_halaman_utama_memuat_leaflet_dengan_sri(app):
    html = buat_klien(app).get("/").get_data(as_text=True)
    assert 'integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="' in html


def test_status_dan_dashboard_dirender(app):
    a = buat_klien(app)
    id_a = id_dari_redirect(kirim_laporan(a, foto=PNG_KECIL))
    status = a.get(f"/status/{id_a}").get_data(as_text=True)
    assert "/foto/" in status and "/static/uploads/" not in status

    pawang = login_pawang(app)
    pawang.post(f"/petugas/aksi/{id_a}", data={"csrf_token": csrf(pawang), "aksi": "palsu"})
    dash = pawang.get("/petugas/dashboard")
    assert dash.status_code == 200
    assert "Perangkat " in dash.get_data(as_text=True)
    assert pawang.get("/petugas/api/versi").status_code == 200
