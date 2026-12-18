<div align="center">

# SiPawang Bali

**Sistem Pelaporan Cepat & Dispatch Pawang Monyet Berbasis Mobile-First Web & PWA**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0%2B-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![PWA](https://img.shields.io/badge/PWA-Web%20Push%20Ready-0F766E?logo=pwa&logoColor=white)](#aplikasi-terpasang-pwa--web-push)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-sakawi.pythonanywhere.com-14B8A6)](https://sakawi.pythonanywhere.com/)

Aplikasi web ringan dengan arsitektur **Pemrograman Berorientasi Objek (OOP)** untuk membantu pengunjung di **Pura Luhur Uluwatu**, **Sangeh Monkey Forest**, dan area pengujian **Undiksha Denpasar (Sesetan)** memanggil pawang monyet terdekat secara cepat dan gratis saat barang bawaan diambil monyet.

[Live Demo](https://sakawi.pythonanywhere.com/) · [Arsitektur Sistem](#arsitektur-sistem--oop) · [API & Rute](#referensi-endpoint-http--api) · [Quick Start](#quick-start-lokal) · [Deploy Produksi](#deploy-ke-produksi)

</div>

---

## Daftar Isi

- [Fitur Utama](#fitur-utama)
- [Arsitektur Sistem & OOP](#arsitektur-sistem--oop)
- [Keamanan & Privasi Lokasi](#keamanan--privasi-lokasi)
- [Referensi Endpoint HTTP & API](#referensi-endpoint-http--api)
- [Skema Database SQLite](#skema-database-sqlite)
- [Quick Start Lokal](#quick-start-lokal)
- [Pengujian (pytest)](#pengujian-pytest)
- [Deploy ke Produksi](#deploy-ke-produksi)
- [Struktur Direktori](#struktur-direktori)
- [Kontribusi](#kontribusi)

---

## Fitur Utama

### Pengunjung (Pelapor)
- **Deteksi Lokasi, Geofencing, & Rute Jalan Kaki:** Mendukung GPS perangkat, geser pin manual, dan titik simulasi. Peta interaktif OpenStreetMap + OSRM menampilkan radius area terdaftar, posisi pawang aktif terdekat, estimasi waktu tiba (ETA), dan penandaan *Titik Manual* agar koordinat simulasi tidak tertimpa GPS otomatis.
- **Privasi Reveal Lokasi Pawang Berbasis Radius:** Lokasi dan daftar pawang **hanya ditampilkan** jika pengunjung berada di dalam area terdaftar **dan** posisi pawang aktif berada di dalam area tugas serta berjarak tidak melebihi radius area tersebut. Pawang yang sedang di luar area atau offline tidak pernah dibocorkan ke peta pengunjung.
- **Form Pelaporan Cepat (< 30 Detik):** Nama panggilan pelapor, multi-pilih barang utama + tambahan (*tag removable* & input `Lainnya`), 12 warna pakaian + `Lainnya`, ciri/aksesori pakaian, patokan lokasi, serta maksimal **3 foto situasi** (kamera langsung / galeri) dengan auto-kompresi klien (Canvas) dan server (`Pillow`).
- **Halaman Tunggal Terkunci Selama Aktif (`/status`):** Selama laporan `menunggu` atau `diproses`, pengunjung diarahkan otomatis ke `/status` dengan progres 3 tahap, pelacakan GPS dua arah, tombol **Minta pawang lain** (aktif setelah 20 menit), dan tombol **Batalkan laporan**.
- **Nomor Angkat Layar Penuh:** Tiap laporan mendapat nomor 2 digit (`10–99`) dan warna layar kontras (`Kuning`, `Biru`, `Merah`, `Putih`) agar pawang langsung mengenali pelapor di keramaian.
- **Riwayat Tanpa Data Pribadi (`/riwayat`):** Menampilkan daftar laporan 30 hari terakhir milik perangkat tersebut beserta modal linimasa (*Dilaporkan -> Pawang berangkat -> Selesai/Ditutup*) tanpa menyimpan nama, IP, koordinat, atau foto.
- **Bilingual (ID / EN), Light / Dark Mode, & PWA:** Terjemahan penuh antarmuka + pesan server serta halaman cadangan offline (`/static/offline.html`).

### Petugas (Pawang)
- **Portal Terpisah (`/petugas/login` & `/petugas/dashboard`):** Terisolasi dari UI pengunjung, tanpa tautan login di halaman pengunjung.
- **Peta Live 2 Arah & Simulasi Lapangan:** Menampilkan posisi pawang, posisi live seluruh pelapor aktif di area tugas, HUD jarak + arah kompas, tab pemilih pelapor, dan link langsung Google Maps.
- **Panggilan Masuk & Web Push Terenkripsi:** Pop-up modal panggilan masuk lengkap dengan nomor & warna angkat, getar perangkat (`navigator.vibrate`), nada singkat, serta notifikasi HP latar belakang berbasis **Web Push (VAPID)** walau aplikasi ditutup.
- **Otomatisasi Kehadiran & Antrean:**
  - Saat mengambil tugas (**Menuju lokasi**), status pawang otomatis terkunci ke **Sedang sibuk** sampai laporan diselesaikan (**Selesai** / **Palsu**).
  - Pawang yang logout atau tidak mengirim aktivitas selama **3 menit** (atau **12 jam** bila Web Push aktif) otomatis menjadi `offline`; tugas `diproses` tanpa kabar **45 menit** dilepas kembali; laporan `menunggu` dialihkan otomatis tiap **120 detik** dan kedaluwarsa setelah **6 jam**.
- **Manajemen Blokir & Log Selesai:** Melihat log laporan selesai di area tugasnya serta membuka blokir perangkat/IP bermasalah.

---

## Arsitektur Sistem & OOP

### Alur Sistem (*End-to-End*)

```mermaid
flowchart LR
    V["Browser Pengunjung (/)"] -->|GET /api/cek-lokasi| G["ValidasiKeamanan<br/>(Geofencing + Proximity Check)"]
    G -->|Valid & Pawang Dalam Area| D["SistemPawang<br/>(Nearest Dispatch / Auto-Reassign)"]
    V -->|POST /lapor + Foto WebP/JPEG| D
    D -->|Simpan & Bersihkan EXIF| DB[("SQLite WAL<br/>8 Tabel")]
    D -->|Web Push Terenkripsi| N["Notifikasi<br/>(VAPID + pywebpush)"]
    N -->|Push Service Browser| H["PWA Petugas<br/>(/petugas/dashboard)"]
    H -->|POST /petugas/api/lokasi & /aksi| D
    V <-->|Polling /api/status| D
```

### Hierarki Class OOP (4 Pilar PBO)

```mermaid
classDiagram
    class User {
        <<abstract>>
        #_id: int
        #_nama: str
        #_username: str
        +get_peran()* str
        +get_ringkasan()* str
    }
    class Pelapor {
        -_ip_address: str
        -_perangkat_id: str
        -_warna_baju: str
        -_ciri_pakaian: str
        +get_peran() str
        +get_ringkasan() str
    }
    class Pawang {
        -_area_tugas: str
        -_posisi: Lokasi
        -_status: str
        +is_tersedia() bool
        +ubah_status(status_baru)
        +perbarui_posisi(lokasi, waktu)
        +get_peran() str
        +get_ringkasan() str
    }
    class Lokasi {
        -_lat: float
        -_lng: float
        +hitung_jarak_ke(tujuan) float
        +estimasi_menit_dari_jarak(jarak) int
    }
    class Laporan {
        -__status: str
        +nomor_angkat(laporan_id) int
        +warna_angkat(laporan_id) str
        +tugaskan_pawang(id_pawang, jarak)
        +mulai_tangani(id_pawang)
        +lepaskan()
        +tandai_selesai()
        +tandai_palsu()
        +batalkan()
    }
    User <|-- Pelapor
    User <|-- Pawang
    Pawang *-- Lokasi
    Laporan *-- Lokasi
```

1. **Encapsulation:** Atribut `_lat`/`_lng` ([models/lokasi.py](models/lokasi.py)) dan atribut privat `__status` ([models/laporan.py](models/laporan.py)) diproteksi; transisi status hanya diizinkan lewat method `tugaskan_pawang()`, `mulai_tangani()`, `lepaskan()`, `tandai_selesai()`, `tandai_palsu()`, dan `batalkan()`.
2. **Abstraction:** `User(ABC)` ([models/user.py](models/user.py)) menetapkan kontrak `@abstractmethod` `get_peran()` dan `get_ringkasan()`.
3. **Inheritance:** `Pelapor(User)` dan `Pawang(User)` mewarisi identitas dan kontrak dasar `User`.
4. **Polymorphism:** `get_peran()` dan `get_ringkasan()` menghasilkan representasi berbeda untuk pelapor vs petugas.

---

## Keamanan & Privasi Lokasi

| Lapisan | Implementasi | File Terkait |
|---|---|---|
| **Geofencing & Proximity Reveal** | Haversine server-side menolak laporan di luar radius area (`Uluwatu 1500m`, `Sangeh 1000m`, `Undiksha 1000m`). Lokasi pawang hanya diungkap jika pawang berada di dalam area terdaftar dan berjarak `<= radius` dari pelapor; koordinat luar area disaring & dilepas otomatis. | [services/keamanan.py](services/keamanan.py), [services/sistem_pawang.py](services/sistem_pawang.py) |
| **Identitas Per Perangkat** | Cookie session bertanda tangan menyimpan `perangkat_id` acak (30 hari) sehingga banyak pengunjung di Wi-Fi wisata / CGNAT tidak saling memblokir atau melihat laporan orang lain. | [app.py](app.py) |
| **Privasi Status, Foto, & Riwayat** | Akses `/status/<id>` ditolak; `/status` & `/api/status` hanya mengembalikan laporan milik `perangkat_id` sesi. Foto disimpan di `DATA_DIR/uploads` (di luar `static/`) dan hanya dilayani lewat `/foto/<nama>` ke pemilik atau petugas area. | [app.py](app.py), [services/sistem_pawang.py](services/sistem_pawang.py) |
| **Anti-Spam & Anti-Abuse** | Maks. 1 laporan aktif per perangkat (5 per IP), cooldown 120 detik, peringatan pembatalan 3–4x/jam, blokir perangkat 1 jam pada pembatalan ke-5, blokir 24 jam untuk laporan palsu, dan blokir IP hanya jika >= 3 perangkat darinya berulah. | [services/keamanan.py](services/keamanan.py) |
| **Upload Foto Aman** | Batas raw 15 MB, validasi ekstensi & *magic bytes* (JPEG/PNG/WebP), proteksi *decompression bomb* (`MAX_IMAGE_PIXELS`), re-encode ulang & hapus metadata EXIF via Pillow. | [services/keamanan.py](services/keamanan.py) |
| **Hardening Web & Autentikasi** | CSRF token pada seluruh `POST`/`DELETE` (termasuk rotasi saat login/logout), honeypot anti-bot, Jinja2 auto-escaping, parameterized SQL (`?`), lockout login berbasis DB (5x IP / 10x username selama 10 menit), CSP, `X-Frame-Options: DENY`, HSTS (produksi), `ProxyFix`, serta validasi whitelist host endpoint Web Push (anti-SSRF). | [app.py](app.py), [services/notifikasi.py](services/notifikasi.py) |

---

## Referensi Endpoint HTTP & API

### Pengunjung & Umum
| Method | Endpoint | Auth / CSRF | Keterangan |
|---|---|---|---|
| `GET` | `/` | Cookie Perangkat | Halaman utama lapor cepat + peta interaktif (redirect ke `/status` jika ada laporan aktif; tampilkan `terblokir.html` jika diblokir) |
| `GET` | `/api/cek-lokasi?lat=...&lng=...` | Publik | Verifikasi geofencing & mengembalikan daftar pawang terdekat **hanya** jika berada di dalam area terdaftar |
| `POST` | `/lapor` | CSRF + Honeypot | Validasi & simpan laporan baru + hingga 3 foto, lalu dispatch ke pawang terdekat |
| `GET` | `/status` | Cookie Perangkat | Halaman pemantauan laporan aktif (atau layar penutup 1x setelah ditutup) |
| `POST` | `/api/status` | CSRF + Cookie | Polling status real-time, posisi live pawang, ETA sisa, dan status `boleh_ganti_pawang` |
| `POST` | `/api/status/lokasi` | CSRF + Cookie | Pembaruan koordinat GPS live pelapor (hanya jika tidak memakai titik manual/simulasi) |
| `POST` | `/status/batal` | CSRF + Cookie | Pembatalan laporan oleh pelapor |
| `POST` | `/status/ganti-pawang` | CSRF + Cookie | Meminta pengalihan pawang setelah menunggu >= 20 menit |
| `GET` | `/riwayat` | Cookie Perangkat | Riwayat 30 hari terakhir milik perangkat ini (maks. 30 entri) |
| `GET` | `/foto/<nama>` | Pemilik / Petugas | Melayani file foto tervalidasi milik pelapor atau petugas di area yang sama |
| `GET` | `/lang/<kode>` | Publik | Ganti bahasa (`id` / `en`) dengan validasi *same-host referrer* (anti-Open Redirect) |
| `GET` | `/manifest.webmanifest`, `/sw.js` | Publik | Manifest PWA pengunjung dan service worker root |

### Petugas (Pawang)
| Method | Endpoint | Auth / CSRF | Keterangan |
|---|---|---|---|
| `GET` | `/petugas`, `/petugas/login` | Publik | Portal & form login petugas |
| `POST` | `/petugas/login` | CSRF | Autentikasi petugas + lockout brute-force berbasis database |
| `POST` | `/petugas/logout` | CSRF + Session | Logout, matikan GPS live, hapus langganan push perangkat ini, ubah status ke `offline` |
| `GET` | `/petugas/dashboard` | Session Petugas | Dashboard tugas aktif, peta live pelapor, log selesai, & daftar blokir |
| `POST` | `/petugas/status-diri` | Session + CSRF | Ubah status `tersedia` / `sibuk` (terkunci ke `sibuk` selama menangani laporan aktif) |
| `POST` | `/petugas/aksi/<laporan_id>` | Session + CSRF | Aksi tugas: `ambil` (*Menuju lokasi*), `selesai`, atau `palsu` |
| `POST` | `/petugas/hapus-blokir/<blokir_id>` | Session + CSRF | Membuka blokir perangkat/IP di area tugasnya |
| `GET` | `/petugas/api/live-tracking` | Session Petugas | Polling gabungan: posisi pawang, seluruh laporan aktif area, & versi dashboard |
| `GET` | `/petugas/api/log` | Session Petugas | Daftar log laporan selesai area tugasnya (khusus petugas terautentikasi via `GET`) |
| `GET` | `/petugas/api/versi` | Session Petugas | Cek hash perubahan dashboard & tugas menunggu |
| `POST` | `/petugas/api/lokasi` | Session + CSRF | Update GPS live / simulasi posisi petugas dan cek apakah masih dalam radius area |
| `POST`, `DELETE` | `/petugas/api/notif` | Session + CSRF | Daftar atau hapus langganan Web Push (VAPID) perangkat petugas |
| `GET` | `/petugas/manifest.webmanifest` | Publik | Manifest PWA khusus petugas (`start_url: /petugas`) |

---

## Skema Database SQLite

Inisialisasi dan migrasi skema dijalankan otomatis oleh `Database` ([services/database.py](services/database.py)) dengan mode **WAL**, *foreign keys*, 14 indeks kueri, dan 1 koneksi reused per request Flask:

| Tabel | Fungsi Utama |
|---|---|
| `pawang` | Data petugas, hash password (`werkzeug.security`), area tugas, pos jaga, koordinat, `gps_updated_at`, `terakhir_aktif`, dan status (`tersedia` / `sibuk` / `offline`) |
| `laporan` | Laporan aktif (`menunggu` / `diproses`), barang, pakaian, foto, `lokasi_manual`, penugasan `id_pawang`, dan `reassigned_from` |
| `log_selesai` | Arsip laporan yang selesai ditangani petugas (`perangkat_id` & `ip_pelapor` dibersihkan setelah 24 jam) |
| `riwayat_laporan` | Ringkasan riwayat 30 hari untuk halaman `/riwayat` pengunjung (tanpa nama pelapor, IP, koordinat, atau foto) |
| `blokir_ip` | Daftar perangkat/IP yang diblokir sementara beserta alasan dan `blocked_until` |
| `riwayat_batal` | Catatan pembatalan berulang dalam 60 menit untuk evaluasi peringatan & blokir |
| `gagal_login` | Pencatatan percobaan login gagal per IP dan username |
| `langganan_notif` | Endpoint Web Push terenkripsi (`p256dh`, `auth`, `lang`) per perangkat petugas |

---

## Quick Start Lokal

### Prasyarat
- **Python 3.10+** (disarankan Python 3.12)
- `pip`

### Langkah Menjalankan

**Windows (PowerShell):**
```powershell
git clone https://github.com/adimurdana-lang/Monyet.git
Set-Location Monyet
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

**macOS / Linux:**
```bash
git clone https://github.com/adimurdana-lang/Monyet.git
cd Monyet
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

Aplikasi akan aktif di:
- **Pengunjung (User):** `http://127.0.0.1:5000/`
- **Pengunjung (Riwayat):** `http://127.0.0.1:5000/riwayat`
- **Petugas (Login):** `http://127.0.0.1:5000/petugas/login`

> **Tips Uji di HP (Wi-Fi yang sama):** jalankan dengan `HOST=0.0.0.0 python app.py` (mode debug otomatis dimatikan demi keamanan). Untuk menguji Web Push di browser HP, gunakan **HTTPS** (mis. via server produksi).

### Akun Petugas Demo (Mode Lokal Saja)

Saat pertama kali dijalankan secara lokal, [services/database.py](services/database.py) otomatis membuat `instance/database.db` beserta 5 akun demo dengan password **`pawang123`** (di mode produksi akun demo **tidak** dibuat tanpa `PAWANG_PASSWORD_AWAL`):

| Username | Password | Nama Petugas | Area Tugas | Pos Jaga |
|---|---|---|---|---|
| `made_uluwatu` | `pawang123` | I Made Surya | `uluwatu` | Pos Pura Utama Uluwatu |
| `wayan_uluwatu` | `pawang123` | I Wayan Darma | `uluwatu` | Pos Pintu Masuk & Parkir Uluwatu |
| `nyoman_sangeh` | `pawang123` | I Nyoman Putra | `sangeh` | Pos Pura Bukit Sari Sangeh |
| `ketut_sangeh` | `pawang123` | I Ketut Arta | `sangeh` | Pos Gerbang Hutan Sangeh |
| `adi_undiksha` | `pawang123` | Adi Murdana | `undiksha` | Pos Kampus Undiksha Denpasar |

---

## Pengujian (`pytest`)

Install dependensi pengembangan lalu jalankan seluruh test suite (keamanan, geofencing & proximity reveal, alur tugas, kehadiran, Web Push, dan UI regression):

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

---

## Deploy ke Produksi

Salin [`.env.example`](.env.example) sebagai acuan konfigurasi environment variable:

| Variabel | Wajib | Keterangan |
|---|---|---|
| `FLASK_SECRET_KEY` | **Ya** | Kunci session acak dan panjang. Mode produksi menolak start tanpanya. |
| `PAWANG_PASSWORD_AWAL` | Untuk seed awal | Password awal 5 akun pawang (min. 10 karakter, bukan `pawang123`). |
| `DATA_DIR` | Disarankan | Direktori disk permanen untuk `database.db`, `uploads/`, dan `vapid_key`. |
| `VAPID_KONTAK` | Disarankan | Email/URL kontak pengelola untuk protokol Web Push (mis. `mailto:admin@domain.com`). |
| `SIPAWANG_ENV` | Di non-Render | Set ke `production` untuk mengaktifkan mode produksi di luar Render. |

### Opsi 1 — Render (Auto-Deploy via `render.yaml`)
1. Hubungkan repository ini di [dashboard Render](https://dashboard.render.com/) melalui **New + -> Blueprint**.
2. Render otomatis membaca [render.yaml](render.yaml), menghasilkan `FLASK_SECRET_KEY`, dan menjalankan `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`.
3. Isi variabel `PAWANG_PASSWORD_AWAL` di dashboard Render lalu deploy. *(Catatan: paket gratis Render bersifat ephemeral; gunakan persistent disk dan arahkan `DATA_DIR` agar database & foto tidak ter-reset saat redeploy.)*

### Opsi 2 — PythonAnywhere
1. Tarik update terbaru dan pasang dependensi sesuai versi Python yang aktif di tab **Web** (misalnya Python `3.12`):
   ```bash
   cd ~/Monyet
   git pull
   pip3.12 install --user -r requirements.txt
   ```
2. Pastikan file WSGI mengarah ke `/home/<username>/Monyet` dengan `from app import app as application`.
3. Klik **Reload** di tab **Web** PythonAnywhere.

---

## Struktur Direktori

```text
UAS/
├── app.py                         # Entry point Flask, controller HTTP, PWA routes, & middleware keamanan
├── requirements.txt               # Dependensi runtime (Flask, Gunicorn, Pillow, pywebpush)
├── requirements-dev.txt           # Dependensi runtime + pytest
├── render.yaml                    # Konfigurasi Blueprint Render.com
├── .env.example                   # Contoh environment variable produksi & lokal
├── CONTRIBUTING.md                # Panduan kontribusi & standar pengujian
├── models/
│   ├── lokasi.py                  # Class Lokasi (koordinat GPS, jarak Haversine, & estimasi jalan kaki)
│   ├── user.py                    # Abstract class User + subclass Pelapor & Pawang
│   └── laporan.py                 # Class Laporan (enkapsulasi status, transisi, & nomor angkat)
├── services/
│   ├── database.py                # Koneksi SQLite WAL, migrasi skema 8 tabel, & seed demo
│   ├── i18n.py                    # Kamus bilingual ID/EN & penerjemah pesan server
│   ├── keamanan.py                # Geofencing area, proximity limit, CSRF, honeypot, rate limit, & validasi foto
│   ├── notifikasi.py              # Layanan Web Push (VAPID) dengan validasi host resmi (anti-SSRF)
│   ├── sistem_pawang.py           # Orkestrasi dispatch, proximity filtering, auto-reassign, & riwayat
│   └── waktu.py                   # Helper waktu zona WITA (UTC+8)
├── templates/
│   ├── _macros.html               # Macro logo, toggle bahasa/tema, navigasi, rute progres, & nomor angkat
│   ├── base.html                  # Shell mobile-first, header sticky, lightbox foto, & modal konfirmasi
│   ├── index.html                 # Halaman lapor cepat & peta deteksi lokasi pengunjung
│   ├── status.html                # Halaman tunggal pantau laporan aktif, nomor angkat, & layar penutup
│   ├── riwayat.html               # Riwayat 30 hari milik perangkat & dialog detail
│   ├── terblokir.html             # Informasi perangkat yang sedang diblokir sementara
│   ├── login_pawang.html          # Portal login petugas
│   └── dashboard_pawang.html      # Dashboard petugas, peta live 2 arah, panggilan masuk, & blokir
├── static/
│   ├── css/style.css              # Design system Light/Dark responsif (Figtree & JetBrains Mono)
│   ├── js/
│   │   ├── custom-select.js       # Komponen dropdown kustom aksesibel (keyboard + label binding)
│   │   ├── map-gojek.js           # Engine peta Leaflet, rute jalan kaki OSRM, chevron arah, & marker
│   │   ├── notif-pawang.js        # Registrasi push notification pada dashboard petugas
│   │   └── sw.js                  # Service worker (fallback offline & handler Web Push)
│   ├── icons/                     # Ikon PWA (192px, 512px, maskable, apple-touch-icon, badge)
│   └── offline.html               # Halaman fallback saat perangkat offline
└── tests/                         # Suite pytest (keamanan, proximity, alur laporan, kehadiran/push, & UI)
```

---

## Kontribusi

Silakan baca [CONTRIBUTING.md](CONTRIBUTING.md) untuk panduan setup pengembangan lokal, aturan kesejajaran terjemahan ID/EN, dan checklist sebelum mengajukan Pull Request.
