# Panduan Kontribusi — SiPawang Bali

Terima kasih sudah berkontribusi pada **SiPawang Bali**. Ikuti panduan ringkas ini agar perubahan kode tetap bersih, aman, dan selaras dengan arsitektur proyek.

## 1. Setup Pengembangan Lokal

```bash
git clone https://github.com/adimurdana-lang/Monyet.git
cd Monyet
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -r requirements-dev.txt
```

## 2. Konvensi Kode & Arsitektur

- **Arsitektur OOP (`models/`, `services/`):**
  - Simpan logika domain dan validasi transisi status di dalam `models/` (`Lokasi`, `User`, `Pelapor`, `Pawang`, `Laporan`).
  - Simpan akses SQLite, geofencing, notifikasi, dan orkestrasi alur di `services/` dengan parameterized query (`?`).
  - Route di `app.py` bertugas sebagai controller HTTP (validasi CSRF, serialisasi JSON/render Jinja2).
- **Kesejajaran Bahasa (ID / EN):**
  - Setiap teks UI baru atau pesan server (`flash(...)` / alasan blokir) harus ditambahkan secara sinkron di kamus `"id"`, `"en"`, dan `PESAN_EN` pada `services/i18n.py`.
  - Test `test_semua_pesan_untuk_pengguna_punya_terjemahan` akan gagal otomatis jika ada pesan bahasa Indonesia yang belum memiliki padanan bahasa Inggris.
- **Keamanan & Privasi:**
  - Setiap endpoint `POST` / `DELETE` wajib memverifikasi CSRF token (`csrf_valid()`).
  - Jangan pernah mengekspos koordinat pawang di luar radius area terdaftar, IP/ID perangkat pengunjung lain, atau data pribadi ke halaman riwayat publik.

## 3. Pengujian Wajib Sebelum Pull Request

Pastikan seluruh test suite lolos tanpa error sebelum membuat commit atau Pull Request:

```bash
python -m pytest -v
```

Gunakan branch terpisah (`feat/...`, `fix/...`, `docs/...`) saat mengajukan Pull Request ke `main`, serta sertakan ringkasan perubahan dan hasil `pytest`.
