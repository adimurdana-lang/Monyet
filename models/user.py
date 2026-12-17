from abc import ABC, abstractmethod
from .lokasi import Lokasi


class User(ABC):
    """
    Abstract Base Class untuk seluruh pengguna sistem.
    Menerapkan konsep Abstraction dan menjadi induk Inheritance.
    """

    def __init__(self, user_id: int | None, nama: str):
        self._id = user_id
        self._nama = nama.strip()

    @property
    def id(self) -> int | None:
        return self._id

    @property
    def nama(self) -> str:
        return self._nama

    @abstractmethod
    def get_peran(self) -> str:
        """Method abstrak yang wajib diimplementasikan oleh setiap subclass (Polymorphism)."""
        pass

    @abstractmethod
    def get_ringkasan(self) -> str:
        """Menampilkan ringkasan identitas sesuai peran masing-masing (Polymorphism)."""
        pass


class Pelapor(User):
    """
    Class turunan User untuk pengunjung tempat wisata yang melaporkan barang diambil monyet.
    Tidak memerlukan akun/login agar proses pelaporan cepat.
    """

    def __init__(
        self,
        ip_address: str,
        warna_baju: str,
        ciri_pakaian: str = "",
        nama: str = "Pengunjung",
        perangkat_id: str | None = None,
    ):
        super().__init__(user_id=None, nama=nama)
        self._ip_address = ip_address
        self._perangkat_id = perangkat_id
        self._warna_baju = warna_baju.strip()
        self._ciri_pakaian = ciri_pakaian.strip()

    @property
    def ip_address(self) -> str:
        return self._ip_address

    @property
    def perangkat_id(self) -> str | None:
        """ID acak per browser (dari cookie session), dipakai sebagai identitas pelapor."""
        return self._perangkat_id

    @property
    def warna_baju(self) -> str:
        return self._warna_baju

    @property
    def ciri_pakaian(self) -> str:
        return self._ciri_pakaian

    def get_peran(self) -> str:
        return "Pelapor"

    def get_ringkasan(self) -> str:
        if self._ciri_pakaian:
            return f"Pengunjung berbaju {self._warna_baju} ({self._ciri_pakaian})"
        return f"Pengunjung berbaju {self._warna_baju}"


class Pawang(User):
    """
    Class turunan User untuk petugas pawang monyet di area Uluwatu atau Sangeh.
    """

    STATUS_TERSEDIA = "tersedia"
    STATUS_SIBUK = "sibuk"
    STATUS_OFFLINE = "offline"  # Sudah logout: tidak ditugaskan & tidak tampil ke pengunjung

    def __init__(
        self,
        user_id: int,
        nama: str,
        username: str,
        area_tugas: str,
        posisi: Lokasi,
        status: str = STATUS_TERSEDIA,
        pos_jaga: str = "",
        gps_updated_at: str | None = None,
    ):
        super().__init__(user_id=user_id, nama=nama)
        self._username = username
        self._area_tugas = area_tugas.lower()
        self._posisi = posisi
        self._status = status
        self._pos_jaga = pos_jaga
        self._gps_updated_at = gps_updated_at

    @property
    def username(self) -> str:
        return self._username

    @property
    def area_tugas(self) -> str:
        return self._area_tugas

    @property
    def posisi(self) -> Lokasi:
        return self._posisi

    @property
    def status(self) -> str:
        return self._status

    @property
    def pos_jaga(self) -> str:
        return self._pos_jaga

    @property
    def gps_updated_at(self) -> str | None:
        return self._gps_updated_at

    def perbarui_posisi(self, posisi_baru: Lokasi, waktu_iso: str) -> None:
        self._posisi = posisi_baru
        self._gps_updated_at = waktu_iso

    def is_tersedia(self) -> bool:
        return self._status == self.STATUS_TERSEDIA

    def ubah_status(self, status_baru: str) -> None:
        if status_baru not in (self.STATUS_TERSEDIA, self.STATUS_SIBUK, self.STATUS_OFFLINE):
            raise ValueError("Status pawang harus 'tersedia', 'sibuk', atau 'offline'.")
        self._status = status_baru

    def get_peran(self) -> str:
        return "Pawang"

    def get_ringkasan(self) -> str:
        return f"Pawang {self._nama} ({self._area_tugas.title()} - {self._status})"
