"""Regresi alur laporan: penugasan pawang, laporan ganda, penutupan, dan bahasa pesan."""

import ast
import re
from datetime import timedelta

import pytest
from conftest import (
    PNG_KECIL,
    ROOT,
    ULUWATU,
    buat_klien,
    csrf,
    id_dari_redirect,
    kirim_laporan,
    login_pawang,
)

LUAR_POS = {"lat": -8.8200, "lng": 115.0900}


def baca(sql, *args):
    from app import database

    with database.get_koneksi() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def tulis(sql, *args):
    from app import database

    with database.get_koneksi() as conn:
        conn.execute(sql, args)


def data_pawang(username):
    return baca("SELECT * FROM pawang WHERE username = ?;", username)[0]


def aksi(pawang, laporan_id, nama):
    return pawang.post(
        f"/petugas/aksi/{laporan_id}", data={"csrf_token": csrf(pawang), "aksi": nama}
    )


def logout(pawang):
    pawang.post("/petugas/logout", data={"csrf_token": csrf(pawang)})


def pesan_flash(klien):
    with klien.session_transaction() as s:
        return [isi for _kategori, isi in s.get("_flashes", [])]


# ---------- Petugas yang logout tidak bertugas ----------


def test_pawang_logout_tidak_ditugaskan_dan_tidak_tampil(app):
    made = login_pawang(app, "made_uluwatu")
    logout(made)

    cek = buat_klien(app).get("/api/cek-lokasi?lat=-8.8291&lng=115.0849").get_json()
    assert [p["nama"] for p in cek["daftar_pawang"]] == ["I Wayan Darma"]
    assert cek["pawang_terdekat"]["nama"] == "I Wayan Darma"


def test_laporan_menunggu_dialihkan_saat_pawang_logout(app):
    made = login_pawang(app, "made_uluwatu")
    id_lap = id_dari_redirect(kirim_laporan(buat_klien(app)))
    assert baca("SELECT id_pawang FROM laporan")[0]["id_pawang"] == data_pawang("made_uluwatu")["id"]

    logout(made)
    baris = baca("SELECT id_pawang FROM laporan WHERE id = ?", id_lap)[0]
    assert baris["id_pawang"] == data_pawang("wayan_uluwatu")["id"]


def test_login_lagi_kembali_tersedia_di_pos_jaga(app):
    made = login_pawang(app, "made_uluwatu")
    made.post("/petugas/api/lokasi", json=LUAR_POS, headers={"X-CSRF-Token": csrf(made)})
    logout(made)

    login_pawang(app, "made_uluwatu")
    data = data_pawang("made_uluwatu")
    assert data["status"] == "tersedia"
    assert (data["lat"], data["lng"]) == (-8.8290, 115.0851)


def test_login_di_perangkat_kedua_tidak_mengubah_status_sibuk(app):
    made = login_pawang(app, "made_uluwatu")
    made.post("/petugas/status-diri", data={"csrf_token": csrf(made), "status": "sibuk"})
    login_pawang(app, "made_uluwatu", ip="10.9.9.40")
    assert data_pawang("made_uluwatu")["status"] == "sibuk"


def test_logout_saat_bertugas_lalu_dibatalkan_tetap_tidak_bertugas(app):
    made = login_pawang(app, "made_uluwatu")
    pelapor = buat_klien(app)
    aksi(made, id_dari_redirect(kirim_laporan(pelapor)), "ambil")
    logout(made)

    pelapor.post("/status/batal", data={"csrf_token": csrf(pelapor)})
    assert baca("SELECT id FROM laporan") == []
    assert data_pawang("made_uluwatu")["status"] == "offline"


def test_login_lagi_saat_masih_bertugas_tetap_sibuk(app):
    made = login_pawang(app, "made_uluwatu")
    aksi(made, id_dari_redirect(kirim_laporan(buat_klien(app))), "ambil")
    logout(made)
    login_pawang(app, "made_uluwatu")
    assert data_pawang("made_uluwatu")["status"] == "sibuk"


# ---------- Pesan setelah mengirim laporan ----------


def test_pesan_antrean_saat_semua_pawang_sibuk(app):
    tulis("UPDATE pawang SET status = 'sibuk';")
    pelapor = buat_klien(app)
    kirim_laporan(pelapor)
    assert any("antrean" in p for p in pesan_flash(pelapor))
    assert not any("telah diberitahu" in p for p in pesan_flash(pelapor))


def test_pesan_diberitahu_saat_ada_pawang(app):
    pelapor = buat_klien(app)
    kirim_laporan(pelapor)
    assert any("telah diberitahu" in p for p in pesan_flash(pelapor))


# ---------- Laporan & log ganda ----------


def test_kiriman_ganda_bersamaan_hanya_membuat_satu_laporan(app, monkeypatch):
    from app import UPLOAD_DIR, keamanan

    # Dua permintaan bersamaan sama-sama lolos pengecekan awal sebelum salah satunya tersimpan.
    monkeypatch.setattr(keamanan, "cek_batas_laporan", lambda *_a: (True, None, None))
    pelapor = buat_klien(app)
    kirim_laporan(pelapor, foto=PNG_KECIL)
    foto_sebelum = set(UPLOAD_DIR.iterdir())
    resp = kirim_laporan(pelapor, foto=PNG_KECIL)

    assert len(baca("SELECT id FROM laporan")) == 1
    assert resp.headers["Location"].endswith("/status")
    assert set(UPLOAD_DIR.iterdir()) == foto_sebelum, "foto kiriman kedua harus ikut dihapus"


@pytest.mark.parametrize("aksi_kedua", ["selesai", "palsu"])
def test_penutupan_ganda_bersamaan_hanya_diproses_sekali(app, monkeypatch, aksi_kedua):
    from app import sistem

    id_lap = id_dari_redirect(kirim_laporan(buat_klien(app)))
    pawang = sistem.ambil_pawang_by_id(data_pawang("made_uluwatu")["id"])
    asli = sistem._row_ke_laporan
    hasil_pertama = []

    def sela_dengan_selesai(row):
        if not hasil_pertama:
            hasil_pertama.append(None)
            hasil_pertama[0] = sistem.proses_aksi_laporan(pawang, id_lap, "selesai")
        return asli(row)

    monkeypatch.setattr(sistem, "_row_ke_laporan", sela_dengan_selesai)
    berhasil_kedua, _ = sistem.proses_aksi_laporan(pawang, id_lap, aksi_kedua)

    assert hasil_pertama[0][0] is True
    assert berhasil_kedua is False
    assert len(baca("SELECT id FROM log_selesai")) == 1
    assert baca("SELECT id FROM blokir_ip") == []


# ---------- Lokasi simulasi tidak ditimpa GPS ----------


def kirim_dengan_sumber(klien, sumber):
    return klien.post(
        "/lapor",
        data={
            "csrf_token": csrf(klien),
            "jenis_barang": "HP",
            "warna_baju": "Hitam",
            "sumber_lokasi": sumber,
            **ULUWATU,
        },
    )


def test_status_lokasi_manual_tidak_memantau_gps(app):
    klien = buat_klien(app)
    kirim_dengan_sumber(klien, "manual")
    assert "watchPosition" not in klien.get("/status").get_data(as_text=True)


def test_status_lokasi_gps_tetap_memantau_gps(app):
    klien = buat_klien(app)
    kirim_dengan_sumber(klien, "gps")
    assert "watchPosition" in klien.get("/status").get_data(as_text=True)


# ---------- Pelapor tahu laporannya selesai ----------


def test_pelapor_melihat_layar_selesai_sekali(app):
    pelapor = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(pelapor))
    aksi(login_pawang(app), id_lap, "selesai")

    cek = pelapor.post("/api/status", headers={"X-CSRF-Token": csrf(pelapor)}).get_json()
    assert cek["status"] == "cleared"
    assert "Laporanmu sudah selesai" in pelapor.get("/status").get_data(as_text=True)
    kedua = pelapor.get("/status", follow_redirects=True).get_data(as_text=True)
    assert "Laporanmu sudah selesai" not in kedua
    assert "Riwayat laporan" in kedua


def test_laporan_palsu_dijelaskan_ke_pelapor(app):
    pelapor = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(pelapor))
    aksi(login_pawang(app), id_lap, "palsu")
    html = pelapor.get("/status").get_data(as_text=True)
    assert "Laporanmu sudah selesai" not in html
    assert "ditandai palsu" in html and "diblokir sementara hingga" in html
    assert pelapor.get("/status").headers["Location"].endswith("/riwayat")


# ---------- Antrean petugas ----------


def test_laporan_terlama_tampil_lebih_dulu_dan_tidak_terpotong(app):
    ids = [
        id_dari_redirect(kirim_laporan(buat_klien(app, ip=f"10.1.0.{n}"))) for n in range(31)
    ]
    tampil = login_pawang(app).get("/petugas/api/live-tracking").get_json()["laporan"]
    assert tampil[0]["id"] == ids[0]


def _tuakan_laporan(laporan_id, jam):
    from services.waktu import sekarang

    waktu = (sekarang() - timedelta(hours=jam)).isoformat(timespec="seconds")
    tulis("UPDATE laporan SET created_at = ?, updated_at = ? WHERE id = ?", waktu, waktu, laporan_id)


def test_laporan_menunggu_terlalu_lama_ditutup_beserta_fotonya(app):
    from app import UPLOAD_DIR, sistem

    pelapor = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(pelapor, foto=PNG_KECIL))
    foto = baca("SELECT foto_filename FROM laporan")[0]["foto_filename"]
    pawang = login_pawang(app)

    _tuakan_laporan(id_lap, sistem.BATAS_MENUNGGU_JAM - 1)
    assert len(pawang.get("/petugas/api/live-tracking").get_json()["laporan"]) == 1

    _tuakan_laporan(id_lap, sistem.BATAS_MENUNGGU_JAM + 1)
    assert pawang.get("/petugas/api/live-tracking").get_json()["laporan"] == []
    assert baca("SELECT id FROM laporan") == []
    assert not (UPLOAD_DIR / foto).exists()


def test_laporan_yang_sedang_ditangani_tidak_kedaluwarsa(app):
    from app import sistem

    pawang = login_pawang(app)
    id_lap = id_dari_redirect(kirim_laporan(buat_klien(app)))
    aksi(pawang, id_lap, "ambil")
    _tuakan_laporan(id_lap, sistem.BATAS_MENUNGGU_JAM + 1)
    assert len(pawang.get("/petugas/api/live-tracking").get_json()["laporan"]) == 1


def test_laporan_basi_tidak_menghalangi_laporan_baru(app):
    from app import sistem

    pelapor = buat_klien(app)
    id_lama = id_dari_redirect(kirim_laporan(pelapor))
    _tuakan_laporan(id_lama, sistem.BATAS_MENUNGGU_JAM + 1)
    id_baru = id_dari_redirect(kirim_laporan(pelapor))
    assert id_baru and id_baru != id_lama


@pytest.mark.parametrize("nama_aksi", ["palsu", "selesai"])
def test_status_sibuk_manual_tidak_berubah_saat_menutup_laporan_menunggu(app, nama_aksi):
    pawang = login_pawang(app)
    pawang.post("/petugas/status-diri", data={"csrf_token": csrf(pawang), "status": "sibuk"})
    aksi(pawang, id_dari_redirect(kirim_laporan(buat_klien(app))), nama_aksi)
    assert data_pawang("made_uluwatu")["status"] == "sibuk"


def test_selesai_bertugas_kembali_tersedia(app):
    pawang = login_pawang(app)
    id_lap = id_dari_redirect(kirim_laporan(buat_klien(app)))
    aksi(pawang, id_lap, "ambil")
    assert data_pawang("made_uluwatu")["status"] == "sibuk"
    aksi(pawang, id_lap, "selesai")
    assert data_pawang("made_uluwatu")["status"] == "tersedia"


def _form_onsubmit(html):
    """{aksi: isi onsubmit} seperti yang benar-benar dibaca browser."""
    from html.parser import HTMLParser

    class Pembaca(HTMLParser):
        def __init__(self):
            super().__init__()
            self.hasil = {}
            self.onsubmit = None

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "form":
                self.onsubmit = a.get("onsubmit")
                if a.get("action") == "/status/batal":
                    self.hasil["batal"] = self.onsubmit
            elif tag == "input" and a.get("name") == "aksi":
                self.hasil.setdefault(a["value"], self.onsubmit)

    pembaca = Pembaca()
    pembaca.feed(html)
    return pembaca.hasil


@pytest.mark.parametrize("bahasa", ["id", "en"])
def test_tindakan_permanen_meminta_konfirmasi(app, bahasa):
    pelapor = buat_klien(app)
    kirim_laporan(pelapor)
    pelapor.get(f"/lang/{bahasa}")
    pawang = login_pawang(app)
    pawang.get(f"/lang/{bahasa}")

    form = _form_onsubmit(pawang.get("/petugas/dashboard").get_data(as_text=True))
    form |= _form_onsubmit(pelapor.get("/status").get_data(as_text=True))
    for nama in ("selesai", "palsu", "batal"):
        assert form[nama].startswith("return konfirmasiSubmitForm(this, {"), nama
        assert form[nama].endswith("});"), f"onsubmit '{nama}' terpotong: {form[nama]}"


# ---------- Token CSRF aneh ----------


def test_csrf_non_ascii_ditolak_tanpa_error(app):
    klien = buat_klien(app)
    assert klien.post("/lapor", data={"csrf_token": "é"}).status_code == 302
    assert klien.post("/api/status", json={"csrf_token": 5}).status_code == 403


# ---------- Label peta & bahasa ----------


def test_label_peta_tidak_memakai_html_mentah():
    """Tooltip Leaflet membaca string sebagai HTML, jadi nama orang wajib lewat textLabel()."""
    for berkas in (ROOT / "templates").glob("*.html"):
        assert ".bindTooltip(`" not in berkas.read_text(encoding="utf-8"), berkas.name


def test_pesan_flash_tampil_dalam_bahasa_inggris(app):
    klien = buat_klien(app)
    klien.get("/lang/en")
    html = klien.post(
        "/lapor",
        data={"csrf_token": csrf(klien), "jenis_barang": "HP", "warna_baju": "Hitam"},
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "Location not detected" in html
    assert "Lokasi belum terdeteksi" not in html


def test_pesan_dinamis_dan_alasan_blokir_diterjemahkan(app):
    from services.i18n import terjemahkan_pesan

    pesan = (
        "Akses pelaporan perangkat Anda diblokir sementara hingga 2026-12-18 10:00:00 "
        "karena: Laporan #7 ditandai palsu oleh I Made Surya."
    )
    assert terjemahkan_pesan(pesan, "en") == (
        "Reporting from your device is temporarily blocked until 2026-12-18 10:00:00. "
        "Reason: Report #7 was marked fake by I Made Surya."
    )
    assert terjemahkan_pesan(pesan, "id") == pesan


def _teks_contoh(node):
    """Mengubah literal/f-string di kode menjadi contoh pesan nyata."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(b.value if isinstance(b, ast.Constant) else "3" for b in node.values)
    return None


def test_semua_pesan_untuk_pengguna_punya_terjemahan():
    from services.i18n import terjemahkan_pesan

    contoh = set()
    for nama in ("app.py", "services/keamanan.py", "services/sistem_pawang.py", "models/laporan.py"):
        pohon = ast.parse((ROOT / nama).read_text(encoding="utf-8"))
        for node in ast.walk(pohon):
            calon = []
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("flash", "ValueError"):
                calon = node.args[:1]
            elif isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
                calon = node.value.elts
            for c in calon:
                teks = _teks_contoh(c)
                if teks and " " in teks:
                    contoh.add(teks)
    assert len(contoh) > 35
    belum = sorted(p for p in contoh if terjemahkan_pesan(p, "en") == p)
    assert belum == []


# ---------- Rute progres & notifikasi ----------


def _langkah_aktif(html):
    return re.search(r'<li[^>]*aria-current="step"[^>]*>.*?<span>(.*?)</span>', html, re.S).group(1)


def test_rute_progres_mengikuti_status_laporan(app):
    pelapor = buat_klien(app)
    kirim_laporan(pelapor)
    assert _langkah_aktif(pelapor.get("/status").get_data(as_text=True)) == "Dilaporkan"

    pawang = login_pawang(app)
    laporan_id = baca("SELECT id FROM laporan")[0]["id"]
    aksi(pawang, laporan_id, "ambil")
    assert _langkah_aktif(pelapor.get("/status").get_data(as_text=True)) == "Menuju lokasi"

    aksi(pawang, laporan_id, "selesai")
    assert _langkah_aktif(pelapor.get("/status").get_data(as_text=True)) == "Selesai"


def test_pesan_sukses_melayang_sedangkan_galat_tetap_di_halaman(app):
    klien = buat_klien(app)
    kirim_laporan(klien)
    html = klien.get("/status").get_data(as_text=True)
    assert 'class="flash-float' in html and "flash-note" not in html

    html = klien.get("/status/1", follow_redirects=True).get_data(as_text=True)
    assert "flash-note is-error" in html and 'class="flash-float' not in html


# ---------- Satu halaman khusus selama laporan aktif ----------


def test_pengunjung_terkunci_di_halaman_laporan_selama_aktif(app):
    klien = buat_klien(app)
    kirim_laporan(klien)
    for alamat in ("/", "/riwayat"):
        resp = klien.get(alamat)
        assert resp.status_code == 302 and resp.headers["Location"].endswith("/status"), alamat

    html = klien.get("/status").get_data(as_text=True)
    assert 'class="floating-nav"' not in html
    assert 'href="/"' not in html and 'href="/riwayat"' not in html

    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    assert klien.get("/").status_code == 200
    assert 'href="/riwayat"' in klien.get("/").get_data(as_text=True)


def test_halaman_pengunjung_tidak_disimpan_tombol_kembali(app):
    klien = buat_klien(app)
    assert "no-store" in klien.get("/").headers["Cache-Control"]


# ---------- Nomor yang diangkat pengunjung ----------


def test_nomor_angkat_sama_di_pengunjung_dan_petugas(app):
    from models.laporan import Laporan

    pelapor = buat_klien(app)
    id_lap = id_dari_redirect(kirim_laporan(pelapor))
    nomor, warna = Laporan.nomor_angkat(id_lap), Laporan.warna_angkat(id_lap)
    penanda = f'data-nomor-angkat="{nomor}" data-warna="{warna}"'
    assert penanda in pelapor.get("/status").get_data(as_text=True)
    assert penanda in login_pawang(app).get("/petugas/dashboard").get_data(as_text=True)


def test_nomor_angkat_dua_digit_dan_tidak_kembar_di_antrean():
    from models.laporan import Laporan

    nomor = [Laporan.nomor_angkat(i) for i in range(1, 91)]
    assert len(set(nomor)) == 90 and min(nomor) == 10 and max(nomor) == 99
    for i in range(1, 400):
        assert Laporan.warna_angkat(i) in Laporan.WARNA_ANGKAT
        assert Laporan.warna_angkat(i) != Laporan.warna_angkat(i + 1)


# ---------- Riwayat ----------


def _riwayat(klien):
    return klien.get("/riwayat").get_data(as_text=True)


def test_riwayat_mencatat_setiap_hasil(app):
    sistem = __import__("app").sistem
    made = login_pawang(app)

    a = buat_klien(app)
    assert "Belum ada laporan" in _riwayat(a)
    aksi(made, id_dari_redirect(kirim_laporan(a)), "selesai")
    assert "<dt>Ditangani</dt><dd>I Made Surya</dd>" in _riwayat(a)

    b = buat_klien(app, ip="10.0.0.2")
    kirim_laporan(b)
    b.post("/status/batal", data={"csrf_token": csrf(b)})
    assert "Dibatalkan" in _riwayat(b)

    c = buat_klien(app, ip="10.0.0.3")
    aksi(made, id_dari_redirect(kirim_laporan(c)), "palsu")
    assert "Ditandai palsu" in _riwayat(c)

    d = buat_klien(app, ip="10.0.0.4")
    _tuakan_laporan(id_dari_redirect(kirim_laporan(d)), sistem.BATAS_MENUNGGU_JAM + 1)
    assert "Tidak sempat ditangani" in _riwayat(d)


def test_riwayat_hanya_milik_perangkat_sendiri_dan_tanpa_data_pribadi(app):
    a = buat_klien(app)
    kirim_laporan(a)
    a.post("/status/batal", data={"csrf_token": csrf(a)})
    assert "Dibatalkan" not in _riwayat(buat_klien(app))

    kolom = set(baca("SELECT * FROM riwayat_laporan")[0])
    assert not kolom & {"nama_pelapor", "ip_pelapor", "lat", "lng", "foto_filename"}


def test_riwayat_lama_dibersihkan(app):
    keamanan = __import__("app").keamanan
    klien = buat_klien(app)
    kirim_laporan(klien)
    klien.post("/status/batal", data={"csrf_token": csrf(klien)})
    keamanan.bersihkan_data_kedaluwarsa(paksa=True)
    assert len(baca("SELECT id FROM riwayat_laporan")) == 1
    tulis("UPDATE riwayat_laporan SET ditutup_at = '2020-01-01T00:00:00';")
    keamanan.bersihkan_data_kedaluwarsa(paksa=True)
    assert baca("SELECT id FROM riwayat_laporan") == []
