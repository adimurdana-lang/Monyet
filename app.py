import gzip
import hashlib
import os
import re
import secrets
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    abort,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix

from models import Laporan, Lokasi, Pelapor, Pawang
from services import (
    LANG_VALID,
    Database,
    Notifikasi,
    SistemPawang,
    ValidasiKeamanan,
    ambil_teks,
    terjemahkan_nilai,
    terjemahkan_pesan,
)
from services.database import PASSWORD_DEMO

BASE_DIR = Path(__file__).resolve().parent
# Mode produksi: otomatis di Render, atau set SIPAWANG_ENV=production di server lain.
PRODUKSI = bool(os.environ.get("RENDER")) or os.environ.get("SIPAWANG_ENV") == "production"
# Database & foto disimpan di luar folder static. Di server, arahkan DATA_DIR ke disk permanen.
DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR / "instance").resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "database.db"
POLA_NAMA_FOTO = re.compile(r"^[0-9a-f]{32}\.(jpg|jpeg|png|webp)$")
MIME_FOTO = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
MIME_KOMPRES = {
    "text/html",
    "application/json",
    "text/css",
    "application/javascript",
    "text/javascript",
    "image/svg+xml",
}
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://unpkg.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
    "connect-src 'self' https://routing.openstreetmap.de https://router.project-osrm.org; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)


def _hitung_versi_aset() -> str:
    h = hashlib.sha256()
    for p in (BASE_DIR / "static/css/style.css", *sorted((BASE_DIR / "static/js").glob("*.js"))):
        h.update(p.read_bytes())
    return h.hexdigest()[:10]


VERSI_ASET = _hitung_versi_aset()


def _baca_secret_key() -> str:
    """
    Produksi wajib memakai FLASK_SECRET_KEY dari environment. Di lokal, kunci acak
    dibuat sekali lalu disimpan di DATA_DIR agar session tidak hilang saat restart.
    """
    kunci = os.environ.get("FLASK_SECRET_KEY")
    if kunci:
        return kunci
    if PRODUKSI:
        raise RuntimeError("FLASK_SECRET_KEY wajib diatur di mode produksi.")
    file_kunci = DATA_DIR / "secret_key"
    if file_kunci.exists():
        return file_kunci.read_text(encoding="utf-8").strip()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    kunci = secrets.token_hex(32)
    file_kunci.write_text(kunci, encoding="utf-8")
    return kunci


def _password_awal_pawang() -> str | None:
    """
    Lokal: akun demo memakai password 'pawang123'.
    Produksi: akun awal hanya dibuat jika PAWANG_PASSWORD_AWAL diatur (min. 10 karakter).
    """
    if not PRODUKSI:
        return PASSWORD_DEMO
    password = os.environ.get("PAWANG_PASSWORD_AWAL", "")
    if len(password) >= 10 and password != PASSWORD_DEMO:
        return password
    if password:
        print("PERINGATAN: PAWANG_PASSWORD_AWAL minimal 10 karakter. Akun awal tidak dibuat.", file=sys.stderr)
    return None


app = Flask(__name__)
app.url_map.strict_slashes = False
app.secret_key = _baca_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

if PRODUKSI:
    app.config["SESSION_COOKIE_SECURE"] = True
if (
    os.environ.get("RENDER")
    or os.environ.get("PYTHONANYWHERE_DOMAIN")
    or os.environ.get("TRUST_PROXY") == "1"
):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


@app.errorhandler(413)
def file_terlalu_besar(_err):
    flash("Ukuran foto terlalu besar. Coba unggah foto lebih kecil atau kurangi jumlah foto.", "error")
    return redirect(url_for("halaman_utama"))

# Inisialisasi objek utama (OOP)
database = Database(DB_PATH, password_awal_pawang=_password_awal_pawang())
keamanan = ValidasiKeamanan(database)
notifikasi = Notifikasi(
    database,
    DATA_DIR / "vapid_key",
    # Alamat yang bisa dihubungi layanan push bila ada masalah, mis. mailto:admin@domain-anda.com
    kontak=os.environ.get("VAPID_KONTAK", "mailto:admin@example.com"),
)
sistem = SistemPawang(database, keamanan, upload_dir=UPLOAD_DIR, notifikasi=notifikasi)
app.teardown_appcontext(database.tutup_koneksi_request)


ENDPOINT_TANPA_DATA = {"static", "foto_laporan", "service_worker", "manifest_aplikasi"}


@app.before_request
def rapikan_sebelum_request():
    """Tanpa penjadwal terpisah: batas waktu diperiksa setiap ada yang membuka aplikasi."""
    if request.endpoint in ENDPOINT_TANPA_DATA:
        return
    if type(session.get("pawang_id")) is int:
        sistem.catat_kehadiran(session["pawang_id"])
    sistem.rapikan_antrean()


@app.after_request
def terapkan_header_dan_kompresi(resp):
    """Menambahkan header keamanan HTTP, cache aset versi, dan kompresi Gzip ringan."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault(
        "Permissions-Policy",
        "geolocation=(self), camera=(self), microphone=(), payment=()",
    )
    resp.headers.setdefault("Content-Security-Policy", CSP_POLICY)
    if PRODUKSI:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    if request.endpoint == "static" and request.args.get("v"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif resp.mimetype == "text/html":
        # Tombol kembali harus meminta ulang ke server, bukan menampilkan form/status lama.
        resp.headers.setdefault("Cache-Control", "no-store")

    if (
        200 <= resp.status_code < 300
        and not resp.direct_passthrough
        and "Content-Encoding" not in resp.headers
        and resp.mimetype in MIME_KOMPRES
        and "gzip" in request.headers.get("Accept-Encoding", "").lower()
    ):
        data = resp.get_data()
        if len(data) >= 1024:
            compressed = gzip.compress(data, compresslevel=5)
            if len(compressed) < len(data):
                resp.set_data(compressed)
                resp.headers["Content-Encoding"] = "gzip"
                resp.headers["Content-Length"] = str(len(compressed))
                resp.vary.add("Accept-Encoding")
    return resp

if PRODUKSI and database.akun_masih_password_demo():
    print(
        "PERINGATAN: akun berikut masih memakai password demo publik: "
        + ", ".join(database.akun_masih_password_demo()),
        file=sys.stderr,
    )


def ambil_csrf_token() -> str:
    """Membuat atau mengambil token CSRF dari session."""
    if "csrf_token" not in session:
        session["csrf_token"] = keamanan.buat_csrf_token()
    return session["csrf_token"]


def ambil_ip_klien() -> str:
    return request.remote_addr or "127.0.0.1"


POLA_PERANGKAT_ID = re.compile(r"^[0-9a-f]{32}$")


def baca_perangkat_id_aktif() -> str | None:
    """Membaca ID perangkat dari cookie session bertanda tangan tanpa membuat baru."""
    pid = session.get("perangkat_id")
    if isinstance(pid, str) and POLA_PERANGKAT_ID.match(pid):
        return pid
    return None


def ambil_perangkat_id() -> str:
    """ID acak per browser, disimpan di cookie session bertanda tangan (30 hari)."""
    perangkat_id = baca_perangkat_id_aktif()
    if not perangkat_id:
        perangkat_id = keamanan.buat_perangkat_id()
        session["perangkat_id"] = perangkat_id
    session.permanent = True
    return perangkat_id


def csrf_valid() -> bool:
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not token and request.is_json:
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict):
            token = payload.get("csrf_token")
    return keamanan.cek_csrf(token, session.get("csrf_token"))


def ambil_bahasa() -> str:
    lang = session.get("lang", "id")
    return lang if lang in LANG_VALID else "id"


@app.context_processor
def suntik_global_template():
    """Menyediakan CSRF token, bahasa (ID/EN), & status laporan aktif perangkat."""
    ada_laporan_aktif = bool(sistem.id_laporan_aktif_perangkat(baca_perangkat_id_aktif()))
    lang = ambil_bahasa()
    return {
        "csrf_token": ambil_csrf_token(),
        "ada_laporan_aktif": ada_laporan_aktif,
        "lang": lang,
        "t": ambil_teks(lang),
        "asset_v": VERSI_ASET,
        "opt_label": lambda val: terjemahkan_nilai(val, lang),
        "teks_pesan": lambda pesan: terjemahkan_pesan(pesan, lang),
    }


@app.route("/lang/<kode>")
def ganti_bahasa(kode: str):
    """Mengubah bahasa tampilan (id / en) dan kembali ke halaman sebelumnya."""
    if kode in LANG_VALID:
        session["lang"] = kode
    ref = request.referrer or ""
    parsed = urlparse(ref)
    if (
        parsed.path
        and parsed.path.startswith("/")
        and not parsed.path.startswith("//")
        and "\\" not in parsed.path
        and (not parsed.netloc or parsed.netloc == request.host)
    ):
        tujuan = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        cek = urlparse(tujuan)
        if not cek.scheme and not cek.netloc:
            return redirect(tujuan)
    return redirect(url_for("halaman_utama"))


def ambil_pawang_aktif() -> Pawang | None:
    """Mengambil objek Pawang dari session aktif, membersihkan session jika tidak valid."""
    pawang_id = session.get("pawang_id")
    if not pawang_id:
        return None
    pawang = sistem.ambil_pawang_by_id(pawang_id)
    if not pawang:
        session.pop("pawang_id", None)
    return pawang


# ==========================================
# APLIKASI TERPASANG (PWA)
# ==========================================


@app.route("/manifest.webmanifest", defaults={"peran": "pengunjung"})
@app.route("/petugas/manifest.webmanifest", defaults={"peran": "petugas"})
def manifest_aplikasi(peran: str):
    """Pengunjung dan petugas memasang aplikasi yang sama, tetapi dibuka di halaman berbeda."""
    petugas = peran == "petugas"
    mulai = "/petugas" if petugas else "/"
    resp = jsonify(
        {
            "id": mulai,
            "name": "SiPawang Petugas" if petugas else "SiPawang Bali",
            "short_name": "Pawang" if petugas else "SiPawang",
            "lang": "id",
            "start_url": mulai,
            "scope": "/",
            "display": "standalone",
            "background_color": "#ffffff",
            "theme_color": "#0f766e",
            "icons": [
                {
                    "src": url_for("static", filename=f"icons/{nama}.png"),
                    "sizes": ukuran,
                    "type": "image/png",
                    "purpose": guna,
                }
                for nama, ukuran, guna in (
                    ("icon-192", "192x192", "any"),
                    ("icon-512", "512x512", "any"),
                    ("maskable-512", "512x512", "maskable"),
                )
            ],
        }
    )
    resp.mimetype = "application/manifest+json"
    return resp


@app.route("/sw.js")
def service_worker():
    """Disajikan dari akar situs agar service worker berlaku untuk semua halaman."""
    resp = send_from_directory(BASE_DIR / "static" / "js", "sw.js", mimetype="text/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# ==========================================
# HALAMAN PENGUNJUNG (PELAPOR)
# ==========================================


@app.route("/")
def halaman_utama():
    if sistem.id_laporan_aktif_perangkat(baca_perangkat_id_aktif()):
        return redirect(url_for("halaman_status"))
    aman, pesan_blokir = keamanan.cek_blokir(baca_perangkat_id_aktif() or "", ambil_ip_klien())
    if not aman:
        return render_template("terblokir.html", pesan_blokir=pesan_blokir)
    return render_template(
        "index.html",
        barang_list=Laporan.BARANG_VALID,
        warna_list=Laporan.WARNA_BAJU_VALID,
        ciri_pakaian_opsi=Laporan.CIRI_PAKAIAN_OPSI,
        preset_simulasi=keamanan.PRESET_SIMULASI,
    )


@app.route("/api/cek-lokasi")
def api_cek_lokasi():
    """API ringan untuk verifikasi lokasi & info pawang terdekat sebelum submit."""
    try:
        lat = float(request.args.get("lat", ""))
        lng = float(request.args.get("lng", ""))
        lokasi = Lokasi(lat, lng)
    except ValueError:
        return jsonify({"valid": False, "pesan": "Koordinat GPS tidak valid."}), 400

    area = keamanan.deteksi_area(lokasi)
    if not area:
        return jsonify(
            {
                "valid": False,
                "pesan": "Lokasi Anda berada di luar area Pura Uluwatu, Sangeh Monkey Forest, dan Undiksha Denpasar.",
            }
        )

    pawang_terdekat, jarak = sistem.cari_pawang_terdekat(lokasi, area["kode"])
    semua_pawang: list[tuple[Pawang, float]] = []
    for p in sistem.ambil_semua_pawang(area["kode"]):
        boleh, jarak_p = sistem.pawang_boleh_ditampilkan(p, lokasi, area["kode"])
        if boleh:
            semua_pawang.append((p, jarak_p))
    jumlah_tersedia = sum(1 for p, _ in semua_pawang if p.is_tersedia())
    info_area = keamanan.AREA_WISATA[area["kode"]]

    daftar_pawang = []
    for p, jarak_p in semua_pawang:
        daftar_pawang.append(
            {
                "id": p.id,
                "nama": p.nama,
                "pos_jaga": p.pos_jaga,
                "lat": p.posisi.lat,
                "lng": p.posisi.lng,
                "status": p.status,
                "gps_live": sistem.gps_masih_aktif(p.gps_updated_at),
                "jarak_meter": jarak_p,
                "eta_menit": Lokasi.estimasi_menit_dari_jarak(jarak_p, buffer_menit=1),
                "is_terdekat": bool(pawang_terdekat and p.id == pawang_terdekat.id),
            }
        )
    daftar_pawang.sort(key=lambda item: item["jarak_meter"])

    return jsonify(
        {
            "valid": True,
            "area_kode": area["kode"],
            "area_nama": area["nama"],
            "area_pusat": {
                "lat": info_area["pusat"].lat,
                "lng": info_area["pusat"].lng,
                "radius_meter": info_area["radius_meter"],
            },
            "jumlah_tersedia": jumlah_tersedia,
            "daftar_pawang": daftar_pawang,
            "pawang_terdekat": {
                "id": pawang_terdekat.id,
                "nama": pawang_terdekat.nama,
                "pos_jaga": pawang_terdekat.pos_jaga,
                "lat": pawang_terdekat.posisi.lat,
                "lng": pawang_terdekat.posisi.lng,
                "jarak_meter": jarak,
                "eta_menit": Lokasi.estimasi_menit_dari_jarak(jarak, buffer_menit=1),
            }
            if pawang_terdekat
            else None,
        }
    )


@app.route("/lapor", methods=["POST"])
def kirim_laporan():
    # 1. Validasi CSRF Token
    if not csrf_valid():
        flash("Sesi form sudah habis. Muat ulang halaman lalu coba lagi.", "error")
        return redirect(url_for("halaman_utama"))

    # 2. Validasi Honeypot (Anti-Bot)
    if not keamanan.cek_honeypot(request.form.get("website")):
        flash("Laporan tidak bisa diproses.", "error")
        return redirect(url_for("halaman_utama"))

    ip_pelapor = ambil_ip_klien()
    perangkat_id = ambil_perangkat_id()

    # 3. Cek apakah perangkat (atau jaringannya) diblokir karena laporan palsu sebelumnya
    aman_blokir, pesan_blokir = keamanan.cek_blokir(perangkat_id, ip_pelapor)
    if not aman_blokir:
        flash(pesan_blokir, "error")
        return redirect(url_for("halaman_utama"))

    # 4. Cek batas laporan aktif & cooldown anti-spam
    aman_batas, pesan_batas, id_aktif = keamanan.cek_batas_laporan(perangkat_id, ip_pelapor)
    if not aman_batas:
        flash(pesan_batas, "error")
        # id_aktif hanya terisi jika laporan itu dibuat oleh perangkat ini sendiri
        if id_aktif:
            session["laporan_dipantau"] = id_aktif
            return redirect(url_for("halaman_status"))
        return redirect(url_for("halaman_utama"))

    # 5. Validasi lokasi (Geofencing Server-Side)
    try:
        lokasi = Lokasi(
            float(request.form.get("lat", "")),
            float(request.form.get("lng", "")),
        )
    except ValueError:
        flash("Lokasi belum terdeteksi. Aktifkan GPS atau pilih lokasi simulasi.", "error")
        return redirect(url_for("halaman_utama"))

    area = keamanan.deteksi_area(lokasi)
    if not area:
        flash(
            "Laporan ditolak: Anda berada di luar area Pura Uluwatu, Sangeh, dan Undiksha Denpasar.",
            "error",
        )
        return redirect(url_for("halaman_utama"))

    # 6. Validasi pilihan barang (multi-pilih + input custom jika memilih Lainnya)
    barang_mentah = request.form.getlist("jenis_barang")
    barang_terpilih: list[str] = []
    for item in barang_mentah:
        nama = item.strip()
        if nama in Laporan.BARANG_VALID and nama not in barang_terpilih:
            barang_terpilih.append(nama)

    if not barang_terpilih:
        flash("Pilih minimal satu barang yang diambil monyet.", "error")
        return redirect(url_for("halaman_utama"))

    if "Lainnya" in barang_terpilih:
        barang_lainnya = request.form.get("barang_lainnya", "").strip()[:45]
        if len(barang_lainnya) < 2:
            flash("Silakan tuliskan nama barang yang diambil pada kolom 'Lainnya'.", "error")
            return redirect(url_for("halaman_utama"))
        idx_lainnya = barang_terpilih.index("Lainnya")
        barang_terpilih[idx_lainnya] = f"Lainnya ({barang_lainnya})"

    jenis_barang = ", ".join(barang_terpilih)

    # 7. Validasi warna pakaian (+ input custom jika memilih Lainnya)
    warna_baju = request.form.get("warna_baju", "").strip()
    warna_lainnya = request.form.get("warna_lainnya", "").strip()[:40]
    if warna_baju not in Laporan.WARNA_BAJU_VALID:
        flash("Silakan pilih warna pakaian Anda agar mudah dikenali pawang.", "error")
        return redirect(url_for("halaman_utama"))
    if warna_baju == "Lainnya":
        if len(warna_lainnya) < 2:
            flash("Silakan tuliskan warna pakaian Anda pada kolom 'Lainnya'.", "error")
            return redirect(url_for("halaman_utama"))
        warna_baju = f"Lainnya ({warna_lainnya})"

    # 8. Gabungkan ciri khas pakaian saat ini (chips + teks opsional)
    ciri_chips = [
        c for c in request.form.getlist("ciri_pakaian") if c in Laporan.CIRI_PAKAIAN_OPSI
    ]
    ciri_detail = request.form.get("ciri_pakaian_detail", "").strip()[:80]
    bagian_ciri = list(ciri_chips)
    if ciri_detail:
        bagian_ciri.append(ciri_detail)
    ciri_pakaian = ", ".join(bagian_ciri)

    catatan = request.form.get("catatan", "").strip()
    nama_pelapor = request.form.get("nama_pelapor", "").strip()[:60] or "Pengunjung"

    # 9. Validasi upload multi-foto opsional (maksimal 3 foto)
    daftar_file_foto = [f for f in request.files.getlist("foto") if f and f.filename]
    if len(daftar_file_foto) > Laporan.MAX_FOTO:
        flash(f"Maksimal {Laporan.MAX_FOTO} foto yang dapat diunggah.", "error")
        return redirect(url_for("halaman_utama"))

    foto_tersimpan: list[str] = []
    for file_item in daftar_file_foto:
        nama_simpan, error_foto = keamanan.validasi_dan_simpan_foto(file_item, UPLOAD_DIR)
        if error_foto:
            for lama in foto_tersimpan:
                (UPLOAD_DIR / lama).unlink(missing_ok=True)
            flash(error_foto, "error")
            return redirect(url_for("halaman_utama"))
        if nama_simpan:
            foto_tersimpan.append(nama_simpan)

    foto_filename = ",".join(foto_tersimpan) if foto_tersimpan else None

    # 10. Buat objek Pelapor (OOP) & simpan laporan + dispatch pawang terdekat
    pelapor = Pelapor(
        ip_address=ip_pelapor,
        warna_baju=warna_baju,
        ciri_pakaian=ciri_pakaian,
        nama=nama_pelapor,
        perangkat_id=perangkat_id,
    )
    laporan = sistem.buat_laporan(
        pelapor=pelapor,
        area_wisata=area["kode"],
        jenis_barang=jenis_barang,
        catatan=catatan,
        lokasi=lokasi,
        foto_filename=foto_filename,
        lokasi_manual=request.form.get("sumber_lokasi") == "manual",
    )
    if laporan is None:
        # Kiriman kembar (mis. tombol tertekan dua kali): laporan pertama yang dipakai.
        return redirect(url_for("halaman_status"))

    session["laporan_dipantau"] = laporan.id
    if laporan.id_pawang:
        flash("Laporan dikirim. Pawang terdekat telah diberitahu", "sukses")
    else:
        flash(
            "Laporan masuk antrean. Semua pawang sedang sibuk, laporanmu diteruskan begitu ada yang siap.",
            "warning",
        )
    return redirect(url_for("halaman_status"))


@app.route("/status", methods=["GET"])
def halaman_status():
    """Satu-satunya halaman pengunjung selama laporannya aktif, lalu layar penutup sekali."""
    perangkat_id = baca_perangkat_id_aktif()
    detail = sistem.ambil_laporan_aktif_perangkat(perangkat_id)
    if detail:
        session["laporan_dipantau"] = detail["id"]
        return render_template("status.html", laporan=detail)
    penutupan = sistem.ambil_penutupan(session.pop("laporan_dipantau", None), perangkat_id)
    if not penutupan or penutupan["hasil"] == Laporan.STATUS_DIBATALKAN:
        return redirect(url_for("halaman_riwayat"))
    _, pesan_blokir = keamanan.cek_blokir(perangkat_id, ambil_ip_klien())
    return render_template(
        "status.html", laporan=None, hasil=penutupan["hasil"], pesan_blokir=pesan_blokir
    )


@app.route("/riwayat", methods=["GET"])
def halaman_riwayat():
    perangkat_id = baca_perangkat_id_aktif()
    if sistem.id_laporan_aktif_perangkat(perangkat_id):
        return redirect(url_for("halaman_status"))
    return render_template(
        "riwayat.html", riwayat=sistem.ambil_riwayat_perangkat(perangkat_id)
    )


@app.route("/status/batal", methods=["POST"])
def batal_laporan():
    if not csrf_valid():
        flash("Sesi form sudah habis. Muat ulang halaman lalu coba lagi.", "error")
        return redirect(url_for("halaman_utama"))

    id_aktif = sistem.id_laporan_aktif_perangkat(baca_perangkat_id_aktif())
    if not id_aktif:
        flash("Laporan tidak ditemukan.", "error")
        return redirect(url_for("halaman_utama"))

    ok, kategori, pesan = sistem.batalkan_laporan_pelapor(id_aktif)
    if ok:
        session.pop("laporan_dipantau", None)
    flash(pesan, kategori)
    return redirect(url_for("halaman_utama"))


@app.route("/status/ganti-pawang", methods=["POST"])
def ganti_pawang_laporan():
    if not csrf_valid():
        flash("Sesi tidak valid. Coba ulangi.", "error")
    else:
        id_aktif = sistem.id_laporan_aktif_perangkat(baca_perangkat_id_aktif())
        if id_aktif and sistem.minta_pawang_lain(id_aktif):
            flash("Kami carikan pawang lain untukmu.", "sukses")
        else:
            flash("Pawang masih dalam perjalanan. Tunggu sebentar lagi.", "warning")
    return redirect(url_for("halaman_status"))


@app.route("/status/<path:_subpath>", methods=["GET"])
def tolak_status_ber_id(_subpath: str):
    """Menolak akses langsung seperti /status/6 melalui URL."""
    flash("Akses status melalui URL ID tidak diizinkan.", "error")
    return redirect(url_for("halaman_utama"))


@app.route("/api/status", methods=["POST"])
def api_status_laporan():
    if not csrf_valid():
        return jsonify({"error": "csrf_invalid"}), 403
    perangkat_id = baca_perangkat_id_aktif()
    detail = sistem.ambil_laporan_aktif_perangkat(perangkat_id)
    if detail:
        session["laporan_dipantau"] = detail["id"]
        return jsonify(
            {
                "status": detail["status"],
                "id_pawang": detail["id_pawang"],
                "nama_pawang": detail["nama_pawang"],
                "boleh_ganti_pawang": detail["boleh_ganti_pawang"],
                "nama_pelapor": detail["nama_pelapor"],
                "lat": detail["lat"],
                "lng": detail["lng"],
                "pelapor_gps_live": detail["pelapor_gps_live"],
                "pawang_lat": detail["pawang_lat"],
                "pawang_lng": detail["pawang_lng"],
                "pawang_gps_live": detail["pawang_gps_live"],
                "pawang_gps_updated_at": detail["pawang_gps_updated_at"],
                "jarak_pawang": detail["jarak_pawang"],
                "eta_menit": detail["eta_menit"],
                "eta_sisa_menit": detail["eta_sisa_menit"],
                "eta_jam_tiba": detail["eta_jam_tiba"],
                "eta_detik_total": detail["eta_detik_total"],
                "eta_berlalu_detik": detail["eta_berlalu_detik"],
            }
        )
    if "laporan_dipantau" in session:
        return jsonify({"status": "cleared", "id_pawang": None, "eta_menit": None}), 200
    return jsonify({"error": "not_found"}), 404


@app.route("/api/status/lokasi", methods=["POST"])
def api_update_lokasi_pelapor():
    """Menerima koordinat GPS live dari perangkat pelapor yang tersinkronisasi."""
    if not csrf_valid():
        return jsonify({"ok": False, "error": "csrf_invalid"}), 403
    id_aktif = sistem.id_laporan_aktif_perangkat(baca_perangkat_id_aktif())
    if not id_aktif:
        return jsonify({"ok": False, "error": "not_found"}), 404

    payload = request.get_json(silent=True) if request.is_json else request.form
    try:
        lokasi = Lokasi(float(payload.get("lat", "")), float(payload.get("lng", "")))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"ok": False, "error": "invalid_coordinates"}), 400

    hasil = sistem.perbarui_lokasi_pelapor(id_aktif, lokasi)
    if not hasil:
        return jsonify({"ok": False, "error": "not_active"}), 404
    if not hasil.get("ok"):
        return jsonify(hasil), 400
    return jsonify(hasil)


@app.route("/foto/<nama>")
def foto_laporan(nama: str):
    """Foto situasi hanya untuk perangkat pelapor pemiliknya atau petugas di area laporan."""
    if not POLA_NAMA_FOTO.match(nama):
        abort(404)
    if not sistem.foto_boleh_dilihat(nama, baca_perangkat_id_aktif(), ambil_pawang_aktif()):
        abort(404)
    ext = Path(nama).suffix.lower()
    resp = send_from_directory(
        UPLOAD_DIR,
        nama,
        mimetype=MIME_FOTO.get(ext, "application/octet-stream"),
        conditional=True,
    )
    resp.headers["Cache-Control"] = "private, max-age=300, must-revalidate"
    resp.headers["Content-Disposition"] = "inline"
    return resp


# ==========================================
# HALAMAN PETUGAS / PAWANG (URL TERPISAH)
# ==========================================


@app.route("/petugas")
def alias_portal_petugas():
    """Rute singkat petugas ke login atau dashboard."""
    if ambil_pawang_aktif():
        return redirect(url_for("dashboard_pawang"))
    return redirect(url_for("login_pawang"))


@app.route("/petugas/login", methods=["GET", "POST"])
def login_pawang():
    if ambil_pawang_aktif():
        return redirect(url_for("dashboard_pawang"))

    if request.method == "POST":
        if not csrf_valid():
            flash("Sesi login habis. Coba masuk lagi.", "error")
            return redirect(url_for("login_pawang"))

        ip_klien = ambil_ip_klien()
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        boleh_login, pesan_kunci = keamanan.cek_kunci_login(ip_klien, username)
        if not boleh_login:
            flash(pesan_kunci, "error")
            return redirect(url_for("login_pawang"))

        pawang = sistem.login_pawang(username, password)
        if not pawang:
            keamanan.catat_gagal_login(ip_klien, username)
            flash("Username atau password tidak cocok.", "error")
            return redirect(url_for("login_pawang"))

        keamanan.reset_gagal_login(ip_klien, username)
        sistem.mulai_bertugas(pawang)
        bahasa_aktif = ambil_bahasa()
        perangkat_lama = baca_perangkat_id_aktif()
        session.clear()
        session["lang"] = bahasa_aktif
        if perangkat_lama:
            session["perangkat_id"] = perangkat_lama
        session["pawang_id"] = pawang.id
        session["csrf_token"] = keamanan.buat_csrf_token()
        session.permanent = True
        flash(f"Masuk sebagai {pawang.nama}", "sukses")
        return redirect(url_for("dashboard_pawang"))

    return render_template("login_pawang.html")


@app.route("/petugas/logout", methods=["POST"])
def logout_pawang():
    if csrf_valid():
        pawang = ambil_pawang_aktif()
        session.pop("pawang_id", None)
        session["csrf_token"] = keamanan.buat_csrf_token()
        notifikasi.hapus_langganan(session.pop("notif_id", None))
        if pawang:
            sistem.selesai_bertugas(pawang)
    return redirect(url_for("login_pawang"))


def _ringkas_tugas_menunggu(
    pawang: Pawang, daftar_laporan: list[dict], lang: str = "id"
) -> list[dict]:
    """Menyiapkan ringkasan laporan 'menunggu' untuk pop-up notifikasi petugas."""
    menunggu = [item for item in daftar_laporan if item["status"] == Laporan.STATUS_MENUNGGU]
    menunggu.sort(key=lambda item: (item["id_pawang"] != pawang.id, -item["id"]))
    return [
        {
            "id": item["id"],
            "nama_pelapor": item.get("nama_pelapor") or "Pengunjung",
            "nomor_angkat": item["nomor_angkat"],
            "warna_angkat": item["warna_angkat"],
            "jenis_barang": terjemahkan_nilai(item["jenis_barang"], lang),
            "warna_baju": terjemahkan_nilai(item["warna_baju"], lang),
            "ciri_pakaian": terjemahkan_nilai(item["ciri_pakaian"] or "", lang),
            "catatan": item["catatan"] or "",
            "jarak_meter": round(item["jarak_sekarang"]),
            "eta_menit": item.get(
                "eta_menit",
                Lokasi.estimasi_menit_dari_jarak(item["jarak_sekarang"], buffer_menit=0),
            ),
            "ditugaskan_ke_saya": item["id_pawang"] == pawang.id,
            "created_at": item["created_at"].replace("T", " "),
        }
        for item in menunggu
    ]


@app.route("/petugas/dashboard")
def dashboard_pawang():
    pawang = ambil_pawang_aktif()
    if not pawang:
        return redirect(url_for("login_pawang"))

    daftar_laporan = sistem.ambil_laporan_untuk_pawang(pawang)
    daftar_blokir = sistem.ambil_daftar_blokir(pawang.area_tugas)
    log_selesai = sistem.ambil_log_selesai(pawang.area_tugas)
    ringkasan = sistem.ringkasan_area(pawang.area_tugas)
    sedang_bertugas = sistem.sedang_menangani_laporan(pawang.id)
    pawang_siap = pawang.is_tersedia() and not sedang_bertugas
    lang = ambil_bahasa()
    tugas_menunggu = _ringkas_tugas_menunggu(pawang, daftar_laporan, lang) if pawang_siap else []
    versi = sistem.versi_dashboard(pawang)
    pos_awal = database.koordinat_pos_awal(pawang.username) or (
        pawang.posisi.lat,
        pawang.posisi.lng,
    )
    return render_template(
        "dashboard_pawang.html",
        pawang=pawang,
        daftar_laporan=daftar_laporan,
        daftar_blokir=daftar_blokir,
        log_selesai=log_selesai,
        ringkasan=ringkasan,
        sedang_bertugas=sedang_bertugas,
        pawang_siap=pawang_siap,
        tugas_menunggu=tugas_menunggu,
        versi=versi,
        preset_simulasi=keamanan.PRESET_SIMULASI,
        pos_awal=pos_awal,
        kunci_notif=notifikasi.kunci_publik,
    )


@app.route("/petugas/api/notif", methods=["POST", "DELETE"])
def api_notifikasi_pawang():
    """Mendaftarkan atau melepas HP petugas ini dari notifikasi laporan baru."""
    pawang = ambil_pawang_aktif()
    if not pawang:
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    if not csrf_valid():
        return jsonify({"ok": False, "error": "csrf_invalid"}), 403
    if request.method == "DELETE":
        notifikasi.hapus_langganan(session.pop("notif_id", None))
        return jsonify({"ok": True})

    lang = ambil_bahasa()
    langganan_id = notifikasi.simpan_langganan(pawang.id, request.get_json(silent=True), lang)
    if langganan_id is None:
        return jsonify({"ok": False, "error": "invalid_subscription"}), 400
    if session.get("notif_id") != langganan_id:
        # Perangkat yang baru didaftarkan langsung menerima contoh, jadi petugas tahu ini berfungsi.
        session["notif_id"] = langganan_id
        t = ambil_teks(lang)
        pesan = {
            "judul": t["push_tes_judul"],
            "isi": t["push_tes_isi"],
            "url": url_for("dashboard_pawang"),
            "tag": "tes",
        }
        notifikasi.kirim(pawang.id, lambda _lang: pesan, langganan_id)
    return jsonify({"ok": True})


@app.route("/petugas/api/lokasi", methods=["POST"])
def api_update_lokasi_pawang():
    """Menerima koordinat GPS live dari browser petugas agar pelapor melihat posisi OTW real-time."""
    pawang = ambil_pawang_aktif()
    if not pawang:
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    if not csrf_valid():
        return jsonify({"ok": False, "error": "csrf_invalid"}), 403

    payload = request.get_json(silent=True) if request.is_json else request.form
    try:
        lokasi = Lokasi(float(payload.get("lat", "")), float(payload.get("lng", "")))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"ok": False, "error": "invalid_coordinates"}), 400

    hasil = sistem.perbarui_lokasi_pawang(pawang, lokasi)
    return jsonify(hasil)


@app.route("/petugas/api/log", methods=["GET"])
def api_log_selesai_pawang():
    """Log laporan selesai hanya dapat diambil oleh petugas terautentikasi via metode GET."""
    pawang = ambil_pawang_aktif()
    if not pawang:
        return jsonify({"error": "unauthorized"}), 401
    lang = ambil_bahasa()
    mentah = sistem.ambil_log_selesai(pawang.area_tugas)
    return jsonify(
        {
            "area_tugas": pawang.area_tugas,
            "log_selesai": [
                {
                    "id": item["id"],
                    "laporan_id": item["laporan_id"],
                    "area_wisata": item["area_wisata"],
                    "nama_pelapor": item.get("nama_pelapor") or "Pengunjung",
                    "jenis_barang": terjemahkan_nilai(item["jenis_barang"], lang),
                    "warna_baju": terjemahkan_nilai(item["warna_baju"], lang),
                    "ciri_pakaian": terjemahkan_nilai(item.get("ciri_pakaian") or "", lang),
                    "catatan": item.get("catatan") or "",
                    "lat": item["lat"],
                    "lng": item["lng"],
                    "nama_pawang": item.get("nama_pawang") or "",
                    "created_at": item["created_at"],
                    "selesai_at": item["selesai_at"],
                }
                for item in mentah
            ],
        }
    )


@app.route("/petugas/api/live-tracking")
def api_live_tracking_pawang():
    """Mengembalikan posisi live petugas, laporan aktif, & versi dashboard dalam 1 request ringan."""
    pawang = ambil_pawang_aktif()
    if not pawang:
        return jsonify({"error": "unauthorized"}), 401
    lang = ambil_bahasa()
    daftar = sistem.ambil_laporan_untuk_pawang(pawang)
    sedang_bertugas = any(
        item["status"] == Laporan.STATUS_DIPROSES and item["id_pawang"] == pawang.id
        for item in daftar
    )
    pawang_siap = pawang.is_tersedia() and not sedang_bertugas
    tugas_menunggu = _ringkas_tugas_menunggu(pawang, daftar, lang) if pawang_siap else []
    return jsonify(
        {
            "versi": sistem.versi_dashboard(pawang),
            "pawang_tersedia": pawang_siap,
            "tugas_menunggu": tugas_menunggu,
            "pawang": {
                "id": pawang.id,
                "nama": pawang.nama,
                "lat": pawang.posisi.lat,
                "lng": pawang.posisi.lng,
                "gps_live": sistem.gps_masih_aktif(pawang.gps_updated_at),
                "status": pawang.status,
                "area_tugas": pawang.area_tugas,
            },
            "laporan": [
                {
                    "id": item["id"],
                    "status": item["status"],
                    "nama_pelapor": item.get("nama_pelapor") or "Pengunjung",
                    "jenis_barang": terjemahkan_nilai(item["jenis_barang"], lang),
                    "warna_baju": terjemahkan_nilai(item["warna_baju"], lang),
                    "ciri_pakaian": terjemahkan_nilai(item.get("ciri_pakaian") or "", lang),
                    "catatan": item.get("catatan") or "",
                    "lat": item["lat"],
                    "lng": item["lng"],
                    "jarak_meter": round(item["jarak_sekarang"]),
                    "eta_menit": item["eta_menit"],
                    "pelapor_gps_live": bool(item.get("pelapor_gps_live")),
                    "ditugaskan_ke_saya": item["id_pawang"] == pawang.id,
                }
                for item in daftar
            ],
        }
    )


@app.route("/petugas/api/versi")
def api_versi_dashboard():
    pawang = ambil_pawang_aktif()
    if not pawang:
        return jsonify({"error": "unauthorized"}), 401
    pawang_siap = pawang.is_tersedia() and not sistem.sedang_menangani_laporan(pawang.id)
    lang = ambil_bahasa()
    tugas_menunggu = (
        _ringkas_tugas_menunggu(pawang, sistem.ambil_laporan_untuk_pawang(pawang), lang)
        if pawang_siap
        else []
    )
    return jsonify(
        {
            "versi": sistem.versi_dashboard(pawang),
            "pawang_tersedia": pawang_siap,
            "tugas_menunggu": tugas_menunggu,
        }
    )


@app.route("/petugas/status-diri", methods=["POST"])
def ubah_status_diri_pawang():
    pawang = ambil_pawang_aktif()
    if not pawang:
        return redirect(url_for("login_pawang"))
    if not csrf_valid():
        flash("Sesi tidak valid. Coba ulangi.", "error")
        return redirect(url_for("dashboard_pawang"))

    status_baru = request.form.get("status", "")
    if status_baru != Pawang.STATUS_SIBUK and sistem.sedang_menangani_laporan(pawang.id):
        flash(
            "Tidak bisa ubah ke Tersedia saat masih menangani laporan. Selesaikan tugas dulu.",
            "error",
        )
        return redirect(url_for("dashboard_pawang"))

    if status_baru in (Pawang.STATUS_TERSEDIA, Pawang.STATUS_SIBUK):
        if pawang.status != status_baru:
            sistem.ubah_status_pawang(pawang, status_baru)
            flash(f"Status diubah ke {status_baru}", "sukses")
    return redirect(url_for("dashboard_pawang"))


@app.route("/petugas/aksi/<int:laporan_id>", methods=["POST"])
def aksi_laporan_pawang(laporan_id: int):
    pawang = ambil_pawang_aktif()
    if not pawang:
        return redirect(url_for("login_pawang"))
    if not csrf_valid():
        flash("Sesi tidak valid. Coba ulangi.", "error")
        return redirect(url_for("dashboard_pawang"))

    aksi = request.form.get("aksi", "")
    berhasil, pesan = sistem.proses_aksi_laporan(pawang, laporan_id, aksi)
    flash(pesan, "sukses" if berhasil else "error")
    return redirect(url_for("dashboard_pawang"))


@app.route("/petugas/hapus-blokir/<int:blokir_id>", methods=["POST"])
def hapus_blokir_pawang(blokir_id: int):
    pawang = ambil_pawang_aktif()
    if not pawang:
        return redirect(url_for("login_pawang"))
    if not csrf_valid():
        flash("Sesi tidak valid. Coba ulangi.", "error")
        return redirect(url_for("dashboard_pawang"))

    if sistem.hapus_blokir_ip(blokir_id, pawang.area_tugas):
        flash("Blokir perangkat sudah dibuka.", "sukses")
    else:
        flash("Blokir tidak ditemukan di area tugas Anda.", "error")
    return redirect(url_for("dashboard_pawang"))


if __name__ == "__main__":
    # Debug hanya aktif jika FLASK_DEBUG=1, dan server hanya terbuka untuk laptop ini.
    # Untuk mencoba dari HP di wifi yang sama, set HOST=0.0.0.0 (tanpa FLASK_DEBUG).
    debug = os.environ.get("FLASK_DEBUG") == "1" and not PRODUKSI
    host = os.environ.get("HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        debug = False  # Debugger Werkzeug tidak boleh terbuka ke jaringan
    port = int(os.environ.get("PORT", "5000"))
    print("====================================================")
    print("SiPawang Bali aktif!")
    print(f"URL Pengunjung (User) : http://127.0.0.1:{port}/")
    print(f"URL Petugas (Pawang)  : http://127.0.0.1:{port}/petugas/login")
    print("====================================================")
    app.run(debug=debug, host=host, port=port)
