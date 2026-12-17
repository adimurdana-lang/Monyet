# SiPawang Bali

Aplikasi web mobile-first berbasis **Python (Flask + SQLite)** dengan arsitektur **Pemrograman Berorientasi Objek (OOP)** untuk membantu pengunjung **Pura Luhur Uluwatu**, **Sangeh Monkey Forest**, serta area pengujian **Undiksha Denpasar (Sesetan)** memanggil pawang monyet terdekat secara cepat dan gratis saat barang mereka diambil monyet.

---

## Fitur Utama

### Pengunjung (Pelapor)
- **Bilingual (ID / EN) & Light / Dark Mode:** Tombol ganti bahasa **Indonesia / English** (ramah wisatawan mancanegara) serta tema **Terang / Gelap** yang tersimpan otomatis di browser pada seluruh halaman.
- **Deteksi Lokasi & Peta Interaktif:** Mendukung GPS perangkat dan 7 titik simulasi (Uluwatu, Sangeh, Undiksha Denpasar, serta luar area untuk uji geofencing) dengan peta OpenStreetMap interaktif dan animasi alur 3 langkah (*Cek area -> Cari pawang -> Kunci terdekat*).
- **Form Pelaporan Cepat:** Multi-pilih barang yang diambil (+ input custom `Lainnya`), 12 warna pakaian (+ `Lainnya`), ciri khas pakaian, patokan lokasi, serta hingga 3 foto situasi dari kamera/galeri (maks. 15 MB per foto, dikompres otomatis) dengan pratinjau langsung.
- **Pop-up Konfirmasi & Alur:** Sebelum dikirim, pelapor melihat ringkasan data dan 3 langkah penanganan berikutnya.
- **Satu Halaman Selama Laporan Aktif:** Setelah mengirim laporan, pengunjung tetap di `/status` sampai laporan selesai, dibatalkan, atau ditutup. Form lapor dan riwayat baru bisa dibuka lagi setelahnya.
- **Nomor Angkat:** Setiap laporan mendapat nomor 2 digit dan warna (kuning, biru, merah, putih). Pengunjung menampilkannya satu layar penuh lalu mengangkat HP, dan pawang melihat nomor serta warna yang sama di dashboard.
- **Tidak Ada Jalan Buntu:** Setelah 20 menit pawang belum sampai, pengunjung bisa menekan **Minta pawang lain**, dan membatalkan tidak lagi dihitung sebagai pelanggaran. Laporan yang ditandai palsu atau kedaluwarsa dijelaskan di layar penutup, dan perangkat yang diblokir diberi tahu sebelum mengisi form.
- **Detail Riwayat:** Ketuk satu laporan di `/riwayat` untuk membuka popup berisi waktu dilaporkan, pawang berangkat, dan ditutup, serta nomor, barang, lokasi, pawang, pakaian, dan patokannya.
- **Bisa Dipasang (PWA):** Aplikasi dapat dipasang di layar utama HP dan punya halaman khusus saat tidak ada internet.
- **Pantau Status Real-Time:** Halaman status menampilkan progres (`Dilaporkan -> Menuju lokasi -> Selesai`), peta titik pelapor & pawang, pratinjau foto penuh (*lightbox*), tombol **Batalkan laporan**, pembaruan status otomatis melalui polling ringan, serta layar penutup saat petugas menandai laporan selesai. Titik simulasi atau pin yang digeser manual tidak ditimpa GPS asli.

### Petugas (Pawang)
- **Portal Terpisah:** URL petugas terpisah dari halaman pengunjung, tanpa tautan login di antarmuka pengunjung dan tanpa daftar akun demo di halaman login.
- **Notifikasi Getar & Pop-up Panggilan Masuk:** Saat petugas berstatus **Tersedia** dan ada laporan baru masuk, dashboard otomatis menampilkan pop-up panggilan (dengan tombol langsung **Menuju lokasi**), getar perangkat (`navigator.vibrate`), animasi getar, serta nada singkat.
- **Notifikasi Walau Aplikasi Ditutup (Web Push):** Tekan **Nyalakan** di dashboard. Laporan baru, pembatalan, dan pengalihan tugas masuk sebagai notifikasi HP. Di iPhone (iOS 16.4+), aplikasinya harus dipasang ke Layar Utama dulu.
- **Deteksi Petugas Menghilang:** Petugas yang menutup aplikasi dianggap tidak bertugas setelah 3 menit, atau 12 jam jika notifikasinya menyala. Tugas yang sedang ditangani dialihkan setelah 45 menit tanpa kabar. Begitu aplikasi dibuka lagi, petugas otomatis kembali bertugas.
- **Alur Kerja Terkunci Saat Bertugas:** Saat petugas mengambil laporan (**Menuju lokasi**), status otomatis berubah ke **Sedang sibuk** dan terkunci — petugas tidak dapat mengubah status ke **Tersedia** atau memproses laporan lain sampai laporan aktifnya diselesaikan (**Selesai** / **Palsu**).
- **Antrean Area & Pembersihan Otomatis:** Seluruh laporan `menunggu` di area tugas terlihat oleh semua pawang area tersebut. Begitu laporan ditandai **Selesai**, **Dibatalkan**, atau **Palsu**, baris laporan aktif dan file fotonya langsung dibersihkan dari database/disk; laporan selesai dipindahkan ringkasannya ke **Log laporan selesai**.
- **Status Otomatis Saat Logout:** Petugas yang logout tidak lagi ditugaskan atau tampil di peta pengunjung, dan laporan menunggunya dialihkan ke petugas lain. Saat login lagi, posisinya kembali ke pos jaga.
- **Antrean Terlama Lebih Dulu:** Laporan yang menunggu paling lama tampil paling atas. Laporan yang tidak diambil selama 6 jam ditutup otomatis.
- **Kelola Perangkat Diblokir:** Melihat dan membuka blokir perangkat di area tugasnya yang tercatat akibat laporan palsu atau pembatalan berulang.

---

## Pembagian URL (User vs Petugas)

| Peran | URL Lokal | Fungsi |
|---|---|---|
| **Pengunjung (User)** | `http://127.0.0.1:5000/` | Verifikasi lokasi (GPS / simulasi), peta pawang terdekat, dan form lapor cepat |
| **Pengunjung (User)** | `http://127.0.0.1:5000/status` | Halaman khusus selama laporan aktif: nomor untuk diangkat, progres, jarak pawang, foto, dan pembatalan |
| **Pengunjung (User)** | `http://127.0.0.1:5000/riwayat` | Riwayat laporan dari perangkat ini (selesai, dibatalkan, palsu, tidak sempat ditangani) |
| **Petugas (Pawang)** | `http://127.0.0.1:5000/petugas/login` | Halaman login petugas (juga dapat diakses lewat `/petugas`) |
| **Petugas (Pawang)** | `http://127.0.0.1:5000/petugas/dashboard` | Kelola status diri, tangani laporan aktif, lihat log selesai, dan kelola blokir IP |

---

## Akun Petugas Demo (Pengujian Lokal)

Saat aplikasi dijalankan pertama kali **di lokal**, `instance/database.db` otomatis dibuat beserta 5 akun petugas demo dengan password **`pawang123`**. Di mode produksi akun demo ini **tidak** dibuat (lihat bagian *Deploy ke Server*).

| Username | Password | Nama Petugas | Area Tugas | Pos Jaga |
|---|---|---|---|---|
| `made_uluwatu` | `pawang123` | I Made Surya | Uluwatu | Pos Pura Utama Uluwatu |
| `wayan_uluwatu` | `pawang123` | I Wayan Darma | Uluwatu | Pos Pintu Masuk & Parkir Uluwatu |
| `nyoman_sangeh` | `pawang123` | I Nyoman Putra | Sangeh | Pos Pura Bukit Sari Sangeh |
| `ketut_sangeh` | `pawang123` | I Ketut Arta | Sangeh | Pos Gerbang Hutan Sangeh |
| `adi_undiksha` | `pawang123` | Adi Murdana | Undiksha | Pos Kampus Undiksha Denpasar |

---

## Struktur Direktori

```text
UAS/
├── app.py                     # Entry point Flask & routing terpisah (User & Petugas)
├── requirements.txt           # Dependensi Python (Flask, Gunicorn, Pillow, pywebpush)
├── requirements-dev.txt       # + pytest untuk menjalankan test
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
│   ├── database.py            # Koneksi SQLite, skema 8 tabel, & seed petugas demo
│   ├── i18n.py                # Kamus bahasa Indonesia & English (ID / EN)
│   ├── keamanan.py            # Geofencing, CSRF, Honeypot, Rate Limit, Validasi Foto
│   ├── notifikasi.py          # Web Push: langganan perangkat petugas & pengiriman terenkripsi
│   ├── sistem_pawang.py       # Pencarian pawang terdekat, alur tugas, & log selesai
│   └── waktu.py               # Waktu WITA (UTC+8) untuk seluruh pencatatan
├── templates/                 # Template HTML (Jinja2)
│   ├── _macros.html           # Macro tombol toggle bahasa (ID/EN) & tema (Light/Dark)
│   ├── base.html              # Mobile app shell, sticky top bar, lightbox, & modal konfirmasi
│   ├── index.html             # Halaman lapor cepat + peta interaktif pengunjung
│   ├── riwayat.html           # Riwayat laporan dari perangkat pengunjung
│   ├── status.html            # Halaman khusus laporan aktif: nomor angkat, peta, & progres
│   ├── terblokir.html         # Penjelasan untuk perangkat yang sedang diblokir
│   ├── login_pawang.html      # Halaman login khusus petugas
│   └── dashboard_pawang.html  # Dashboard kerja petugas lapangan
├── static/
│   ├── favicon.svg            # Icon tab browser monokrom
│   ├── icons/                 # Ikon aplikasi (PWA) & notifikasi
│   ├── offline.html           # Halaman cadangan saat tidak ada internet
│   ├── js/
│   │   ├── sw.js              # Service worker: halaman offline & notifikasi masuk
│   │   ├── notif-pawang.js    # Tombol notifikasi di dashboard petugas
│   │   ├── custom-select.js   # Dropdown kustom untuk halaman pengunjung & petugas
│   │   └── map-gojek.js       # Peta, rute jalan kaki, & ikon pelapor/pawang
│   └── css/
│       └── style.css          # Tema Monochrome Mobile-First Light/Dark (Figtree & JetBrains Mono)
├── tests/                     # Test pytest (keamanan, alur laporan, halaman, mode produksi)
└── instance/                  # Dibuat otomatis, diabaikan Git: database.db, uploads/, secret_key, vapid_key
```

---

## Konsep OOP (4 Pilar PBO)

1. **Encapsulation:** Atribut `_lat`, `_lng` (`models/lokasi.py`) dan atribut privat `__status` (`models/laporan.py`) diproteksi; perubahan status laporan hanya diperbolehkan melalui method `tugaskan_pawang()`, `mulai_tangani()`, `tandai_selesai()`, `tandai_palsu()`, `lepaskan()`, dan `batalkan()`.
2. **Abstraction:** `User(ABC)` di `models/user.py` adalah abstract base class yang menetapkan kontrak `@abstractmethod` `get_peran()` dan `get_ringkasan()`.
3. **Inheritance:** `Pelapor(User)` dan `Pawang(User)` mewarisi atribut dan perilaku dasar dari `User`.
4. **Polymorphism:** `get_peran()` dan `get_ringkasan()` menghasilkan implementasi berbeda pada objek `Pelapor` dan `Pawang`.

---

## Lapisan Keamanan

- **Geofencing Server-Side (Haversine):** Backend menolak laporan jika koordinat berada di luar radius Pura Uluwatu (`1500 m`), Sangeh Monkey Forest (`1000 m`), atau Undiksha Denpasar (`1000 m`).
- **Identitas Per Perangkat, Bukan Per IP:** Setiap browser mendapat ID perangkat acak di cookie session bertanda tangan (30 hari). Banyak pengunjung di tempat wisata berbagi satu IP (wifi publik, CGNAT operator seluler), jadi batas laporan, blokir, dan kepemilikan laporan diikat ke perangkat.
- **Privasi Status & Foto:** `/status`, `/api/status`, dan pembatalan hanya menampilkan laporan milik perangkat itu sendiri; akses lewat ID di URL ditolak. Foto situasi disimpan di luar folder `static` dan hanya dilayani lewat `/foto/<nama>` untuk pelapor pemiliknya atau petugas di area laporan.
- **Anti-Spam & Batas Pembatalan:** Maksimal 1 laporan aktif per perangkat (dan 5 per IP sebagai rem kasar) + cooldown 2 menit setelah laporan selesai. Pembatalan berulang **3–4x dalam 60 menit** memunculkan peringatan, dan pembatalan **ke-5 dalam 60 menit** otomatis memblokir perangkat selama 1 jam. Laporan palsu yang ditandai petugas memblokir perangkat selama 24 jam; jaringan (IP) baru ikut diblokir jika **3 perangkat** atau lebih darinya diblokir dalam 24 jam.
- **Retensi Data:** IP dan ID perangkat pada log laporan selesai dihapus setelah 24 jam; riwayat pembatalan dan percobaan login lama ikut dibersihkan. Halaman Riwayat memakai tabel terpisah (barang, pakaian, patokan, dan waktu) tanpa nama, IP, koordinat, maupun foto, dan dihapus setelah 30 hari.
- **Notifikasi Aman:** Isi notifikasi terenkripsi dan tidak memuat nama atau koordinat pelapor. Server hanya mengirim ke layanan push resmi browser, dan langganan dihapus saat petugas logout.
- **Proteksi Login Petugas:** Penguncian sementara 10 menit setelah 5 kali percobaan login gagal, tercatat di database (tetap berlaku setelah restart), dengan password di-hash menggunakan `werkzeug.security`.
- **Konfigurasi Aman:** Mode debug mati secara default, server lokal hanya mendengarkan `127.0.0.1`, dan mode produksi menolak berjalan tanpa `FLASK_SECRET_KEY`. Leaflet dimuat dengan *Subresource Integrity*.
- **Proteksi Web Standar:** Token CSRF pada seluruh form `POST`, honeypot anti-bot tanpa CAPTCHA, auto-escaping Jinja2 (anti-XSS), SQLite parameterized query `?` (anti-SQL Injection), serta validasi ekstensi, ukuran (maks 15 MB), dan *magic bytes* (JPEG/PNG/WebP) pada file foto.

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
   *Opsional:* `FLASK_DEBUG=1` untuk mode debug, atau `HOST=0.0.0.0` agar bisa dicoba dari HP di wifi yang sama (debug otomatis dimatikan bila server terbuka ke jaringan). Database, foto, dan secret key lokal tersimpan di folder `instance/`.
5. Buka di browser:
   - **Pengunjung (User):** `http://127.0.0.1:5000/`
   - **Petugas (Pawang):** `http://127.0.0.1:5000/petugas/login`

---

## Menjalankan Test

```bash
pip install -r requirements-dev.txt
python -m pytest
```

---

## Deploy ke Server

Mode produksi aktif otomatis di Render, atau dengan `SIPAWANG_ENV=production` di server lain. Environment variable:

| Variabel | Wajib | Keterangan |
|---|---|---|
| `FLASK_SECRET_KEY` | Ya | Kunci session acak dan panjang. Aplikasi menolak berjalan tanpanya. |
| `PAWANG_PASSWORD_AWAL` | Untuk akun awal | Password 5 akun pawang awal (min. 10 karakter). Tanpa ini tidak ada akun petugas yang dibuat. |
| `DATA_DIR` | Disarankan | Folder disk permanen untuk database, foto, dan kunci notifikasi (`vapid_key`). |
| `VAPID_KONTAK` | Disarankan | Kontak pengelola untuk layanan push, misalnya `mailto:admin@domain-anda.com`. |

Notifikasi dan pemasangan aplikasi di HP membutuhkan **HTTPS** (Render sudah menyediakannya). Di laptop yang sama, `http://127.0.0.1` juga bisa.

Paket **free** Render tidak punya disk permanen, sehingga database, foto, dan langganan notifikasi hilang setiap redeploy atau restart (petugas cukup membuka dashboard lagi agar notifikasinya terdaftar ulang). Untuk data permanen, gunakan paket dengan *persistent disk* dan arahkan `DATA_DIR` ke sana (contoh ada di `render.yaml`).
