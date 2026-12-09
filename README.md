# SiPawang Bali

Aplikasi web mobile-first berbasis **Python (Flask + SQLite)** dengan arsitektur **Pemrograman Berorientasi Objek (OOP)** untuk membantu pengunjung **Pura Luhur Uluwatu** dan **Sangeh Monkey Forest** memanggil pawang monyet terdekat secara cepat dan gratis saat barang mereka diambil monyet.

---

## Fitur Utama

### Pengunjung (Pelapor)
- **Bilingual (ID / EN) & Light / Dark Mode:** Tombol ganti bahasa **Indonesia / English** (ramah wisatawan mancanegara) serta tema **Terang / Gelap** yang tersimpan otomatis di browser pada seluruh halaman.
- **Deteksi Lokasi & Peta Interaktif:** Mendukung GPS perangkat dan 5 titik simulasi (Uluwatu, Sangeh, serta luar area untuk uji geofencing) dengan peta OpenStreetMap interaktif dan animasi alur 3 langkah (*Cek area -> Cari pawang -> Kunci terdekat*).
- **Form Pelaporan Cepat:** Multi-pilih barang yang diambil (+ input custom `Lainnya`), 12 warna pakaian (+ `Lainnya`), ciri khas pakaian, patokan lokasi, serta unggah foto situasi dari kamera/galeri hingga 10 MB dengan pratinjau langsung.
- **Pop-up Konfirmasi & Alur:** Sebelum dikirim, pelapor melihat ringkasan data dan 3 langkah penanganan berikutnya.
- **Pantau Status Real-Time:** Halaman status menampilkan progres (`Dilaporkan -> Menuju lokasi -> Selesai`), peta titik pelapor & pawang, pratinjau foto penuh (*lightbox*), tombol **Batalkan laporan**, serta pembaruan status otomatis melalui polling ringan.

### Petugas (Pawang)
- **Portal Terpisah:** URL petugas terpisah dari halaman pengunjung, tanpa tautan login di antarmuka pengunjung dan tanpa daftar akun demo di halaman login.
- **Notifikasi Getar & Pop-up Panggilan Masuk:** Saat petugas berstatus **Tersedia** dan ada laporan baru masuk, dashboard otomatis menampilkan pop-up panggilan (dengan tombol langsung **Menuju lokasi**), getar perangkat (`navigator.vibrate`), animasi getar, serta nada singkat.
- **Alur Kerja Terkunci Saat Bertugas:** Saat petugas mengambil laporan (**Menuju lokasi**), status otomatis berubah ke **Sedang sibuk** dan terkunci — petugas tidak dapat mengubah status ke **Tersedia** atau memproses laporan lain sampai laporan aktifnya diselesaikan (**Selesai** / **Palsu**).
- **Antrean Area & Pembersihan Otomatis:** Seluruh laporan `menunggu` di area tugas terlihat oleh semua pawang area tersebut. Begitu laporan ditandai **Selesai**, **Dibatalkan**, atau **Palsu**, baris laporan aktif dan file fotonya langsung dibersihkan dari database/disk; laporan selesai dipindahkan ringkasannya ke **Log laporan selesai**.
- **Kelola Perangkat Diblokir:** Melihat dan membuka blokir IP yang tercatat akibat laporan palsu atau pembatalan berulang.

---

## Pembagian URL (User vs Petugas)

| Peran | URL Lokal | Fungsi |
|---|---|---|
| **Pengunjung (User)** | `http://127.0.0.1:5000/` | Verifikasi lokasi (GPS / simulasi), peta pawang terdekat, dan form lapor cepat |
| **Pengunjung (User)** | `http://127.0.0.1:5000/status/<id>` | Pantau progres penanganan, jarak pawang, foto penuh, dan pembatalan laporan |
| **Petugas (Pawang)** | `http://127.0.0.1:5000/petugas/login` | Halaman login petugas (juga dapat diakses lewat `/petugas`) |
| **Petugas (Pawang)** | `http://127.0.0.1:5000/petugas/dashboard` | Kelola status diri, tangani laporan aktif, lihat log selesai, dan kelola blokir IP |

---

## Akun Petugas Demo (Pengujian Lokal)

Saat aplikasi dijalankan pertama kali, `database.db` otomatis dibuat beserta 4 akun petugas demo dengan password **`pawang123`**:

| Username | Password | Nama Petugas | Area Tugas | Pos Jaga |
|---|---|---|---|---|
| `made_uluwatu` | `pawang123` | I Made Surya | Uluwatu | Pos Pura Utama Uluwatu |
| `wayan_uluwatu` | `pawang123` | I Wayan Darma | Uluwatu | Pos Pintu Masuk & Parkir Uluwatu |
| `nyoman_sangeh` | `pawang123` | I Nyoman Putra | Sangeh | Pos Pura Bukit Sari Sangeh |
| `ketut_sangeh` | `pawang123` | I Ketut Arta | Sangeh | Pos Gerbang Hutan Sangeh |

---

## Struktur Direktori

```text
UAS/
├── app.py                     # Entry point Flask & routing terpisah (User & Petugas)
├── requirements.txt           # Dependensi Python (Flask & Gunicorn)
├── render.yaml                # Konfigurasi Blueprint auto-deploy Render.com
├── .gitignore                 # Abaikan cache, venv, database SQLite, .env, log, & foto upload
├── README.md                  # Dokumentasi proyek & panduan pengujian
├── models/                    # Class Model OOP
│   ├── __init__.py
│   ├── lokasi.py              # Class Lokasi (koordinat GPS & rumus jarak Haversine)
│   ├── user.py                # Abstract class User + subclass Pelapor & Pawang
│   └── laporan.py             # Class Laporan (enkapsulasi status & transisi sah)
├── services/                  # Logika bisnis, database, bahasa, & keamanan
│   ├── __init__.py
│   ├── database.py            # Koneksi SQLite, skema 5 tabel, & seed petugas demo
│   ├── i18n.py                # Kamus bahasa Indonesia & English (ID / EN)
│   ├── keamanan.py            # Geofencing, CSRF, Honeypot, Rate Limit, Validasi Foto
│   └── sistem_pawang.py       # Pencarian pawang terdekat, alur tugas, & log selesai
├── templates/                 # Template HTML (Jinja2)
│   ├── _macros.html           # Macro tombol toggle bahasa (ID/EN) & tema (Light/Dark)
│   ├── base.html              # Mobile app shell, sticky top bar, lightbox, & modal konfirmasi
│   ├── index.html             # Halaman lapor cepat + peta interaktif pengunjung
│   ├── status.html            # Halaman status laporan & peta posisi pawang
│   ├── login_pawang.html      # Halaman login khusus petugas
│   └── dashboard_pawang.html  # Dashboard kerja petugas lapangan
└── static/
    ├── favicon.svg            # Icon tab browser monokrom
    ├── css/
    │   └── style.css          # Tema Monochrome Mobile-First Light/Dark (Figtree & JetBrains Mono)
    └── uploads/
        └── .gitkeep           # Folder penyimpanan foto situasi (diabaikan oleh Git)
```

---

## Konsep OOP (4 Pilar PBO)

1. **Encapsulation:** Atribut `_lat`, `_lng` (`models/lokasi.py`) dan atribut privat `__status` (`models/laporan.py`) diproteksi; perubahan status laporan hanya diperbolehkan melalui method `tugaskan_pawang()`, `mulai_tangani()`, `tandai_selesai()`, `tandai_palsu()`, dan `batalkan()`.
2. **Abstraction:** `User(ABC)` di `models/user.py` adalah abstract base class yang menetapkan kontrak `@abstractmethod` `get_peran()` dan `get_ringkasan()`.
3. **Inheritance:** `Pelapor(User)` dan `Pawang(User)` mewarisi atribut dan perilaku dasar dari `User`.
4. **Polymorphism:** `get_peran()` dan `get_ringkasan()` menghasilkan implementasi berbeda pada objek `Pelapor` dan `Pawang`.

---

## Lapisan Keamanan

- **Geofencing Server-Side (Haversine):** Backend menolak laporan jika koordinat berada di luar radius Pura Uluwatu (`1500 m`) atau Sangeh Monkey Forest (`1000 m`).
- **Privasi Status Berbasis Session:** `/status/<id>` dan `/api/status/<id>` hanya dapat diakses dari perangkat pelapor yang membuat laporan tersebut.
- **Anti-Spam & Batas Pembatalan:** Maksimal 1 laporan aktif per IP + cooldown 2 menit setelah laporan selesai. Pembatalan berulang **3–4x dalam 60 menit** memunculkan peringatan, dan pembatalan **ke-5 dalam 60 menit** otomatis memblokir perangkat selama 1 jam. Laporan palsu yang ditandai petugas memblokir IP selama 24 jam.
- **Proteksi Login Petugas:** Penguncian sementara 10 menit setelah 5 kali percobaan login gagal berturut-turut, dengan password di-hash menggunakan `werkzeug.security`.
- **Proteksi Web Standar:** Token CSRF pada seluruh form `POST`, honeypot anti-bot tanpa CAPTCHA, auto-escaping Jinja2 (anti-XSS), SQLite parameterized query `?` (anti-SQL Injection), serta validasi ekstensi, ukuran (maks 10 MB), dan *magic bytes* (JPEG/PNG/WebP) pada file foto.

---

## Cara Menjalankan di Lokal

1. Clone repository atau masuk ke folder proyek:
   ```bash
   cd (directory kamu)
   ```
2. *(Opsional)* Buat dan aktifkan virtual environment:
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```
3. Install dependensi:
   ```bash
   pip install -r requirements.txt
   ```
4. Jalankan aplikasi:
   ```bash
   python app.py
   ```
   *(Opsional: atur environment variable `FLASK_SECRET_KEY` jika ingin mengganti kunci session default).*
5. Buka di browser:
   - **Pengunjung (User):** `http://127.0.0.1:5000/`
   - **Petugas (Pawang):** `http://127.0.0.1:5000/petugas/login`

---

## Deploy Online di Render (Opsi 2 — Auto-Deploy dari GitHub)

Proyek ini sudah dilengkapi `render.yaml` dan `gunicorn` agar bisa langsung di-online-kan gratis dari repository GitHub:

1. Push proyek ini ke repository GitHub kamu.
2. Buka [dashboard.render.com](https://dashboard.render.com) dan login dengan akun GitHub.
3. Klik **New +** -> **Blueprint** (atau **Web Service**), lalu hubungkan ke repository GitHub proyek ini.
4. Render akan otomatis membaca `render.yaml` (`buildCommand: pip install -r requirements.txt`, `startCommand: gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`) dan mengisi `FLASK_SECRET_KEY` secara acak.
5. Klik **Deploy** dan tunggu hingga status menjadi **Live**.

> **Catatan Free Tier Render:**
> - Server akan masuk mode tidur jika tidak ada akses selama ~15 menit (butuh ~30–50 detik saat pertama kali dibuka kembali).
> - Disk free tier bersifat sementara (*ephemeral*), sehingga saat server restart/deploy ulang, `database.db` dan file foto upload direset kembali ke kondisi awal (4 akun demo otomatis dibuat ulang).
