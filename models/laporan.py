from .lokasi import Lokasi


class Laporan:
    """
    Class Entity untuk laporan barang yang diambil monyet.
    Menerapkan Encapsulation ketat pada atribut __status agar perubahan status
    hanya bisa terjadi melalui transisi yang sah.
    """

    STATUS_MENUNGGU = "menunggu"
    STATUS_DIPROSES = "diproses"
    STATUS_SELESAI = "selesai"
    STATUS_DIBATALKAN = "dibatalkan"
    STATUS_PALSU = "palsu"
    STATUS_KEDALUWARSA = "kedaluwarsa"
    MAX_FOTO = 3
    # Warna layar HP yang mudah dibedakan dari jauh (tanpa hijau: menyatu dengan pohon)
    WARNA_ANGKAT = ("Kuning", "Biru", "Merah", "Putih")

    @staticmethod
    def nomor_angkat(laporan_id: int) -> int:
        """Nomor 2 digit (10-99) yang diangkat pengunjung di HP agar dikenali pawang."""
        return 10 + laporan_id % 90

    @classmethod
    def warna_angkat(cls, laporan_id: int) -> str:
        return cls.WARNA_ANGKAT[laporan_id % len(cls.WARNA_ANGKAT)]

    @staticmethod
    def parse_daftar_foto(foto_filename: str | None) -> list[str]:
        if not foto_filename:
            return []
        return [item.strip() for item in str(foto_filename).split(",") if item.strip()]

    BARANG_VALID = ("Kacamata", "HP", "Topi", "Sandal", "Tas", "Lainnya")

    WARNA_BAJU_VALID = (
        "Hitam",
        "Putih",
        "Merah",
        "Biru",
        "Hijau",
        "Kuning",
        "Abu-abu",
        "Cokelat",
        "Oranye",
        "Pink",
        "Ungu",
        "Lainnya",
    )

    CIRI_PAKAIAN_OPSI = (
        "Kaos",
        "Kemeja",
        "Dress",
        "Jaket / Hoodie",
        "Celana Pendek",
        "Kain Kamen / Sarung",
        "Pakai Topi",
        "Bawa Ransel",
        "Motif Bunga / Corak",
    )

    def __init__(
        self,
        area_wisata: str,
        jenis_barang: str,
        warna_baju: str,
        lokasi_kejadian: Lokasi,
        ip_pelapor: str,
        ciri_pakaian: str = "",
        catatan: str = "",
        foto_filename: str | None = None,
        laporan_id: int | None = None,
        status: str = STATUS_MENUNGGU,
        id_pawang: int | None = None,
        jarak_pawang: float | None = None,
        perangkat_id: str | None = None,
        nama_pelapor: str = "Pengunjung",
    ):
        self._id = laporan_id
        self._area_wisata = area_wisata.lower()
        self._nama_pelapor = (nama_pelapor or "Pengunjung").strip()[:60] or "Pengunjung"
        self._jenis_barang = jenis_barang.strip()[:160]
        self._warna_baju = warna_baju.strip()[:60]
        self._ciri_pakaian = ciri_pakaian.strip()[:150]
        self._lokasi_kejadian = lokasi_kejadian
        self._ip_pelapor = ip_pelapor
        self._perangkat_id = perangkat_id
        self._catatan = catatan.strip()[:120]
        self._foto_filename = foto_filename
        self.__status = status  # Private attribute (Encapsulation)
        self._id_pawang = id_pawang
        self._jarak_pawang = jarak_pawang

    @property
    def id(self) -> int | None:
        return self._id

    @id.setter
    def id(self, nilai: int) -> None:
        if self._id is None:
            self._id = nilai

    @property
    def area_wisata(self) -> str:
        return self._area_wisata

    @property
    def nama_pelapor(self) -> str:
        return self._nama_pelapor

    @property
    def jenis_barang(self) -> str:
        return self._jenis_barang

    @property
    def warna_baju(self) -> str:
        return self._warna_baju

    @property
    def ciri_pakaian(self) -> str:
        return self._ciri_pakaian

    @property
    def lokasi_kejadian(self) -> Lokasi:
        return self._lokasi_kejadian

    @property
    def ip_pelapor(self) -> str:
        return self._ip_pelapor

    @property
    def perangkat_id(self) -> str | None:
        return self._perangkat_id

    @property
    def catatan(self) -> str:
        return self._catatan

    @property
    def foto_filename(self) -> str | None:
        return self._foto_filename

    @property
    def daftar_foto(self) -> list[str]:
        return self.parse_daftar_foto(self._foto_filename)

    @property
    def status(self) -> str:
        return self.__status

    @property
    def id_pawang(self) -> int | None:
        return self._id_pawang

    @property
    def jarak_pawang(self) -> float | None:
        return self._jarak_pawang

    def tugaskan_pawang(self, id_pawang: int, jarak_meter: float) -> None:
        if self.__status in (
            self.STATUS_SELESAI,
            self.STATUS_PALSU,
            self.STATUS_DIBATALKAN,
        ):
            raise ValueError("Laporan yang sudah ditutup tidak bisa ditugaskan ulang.")
        self._id_pawang = id_pawang
        self._jarak_pawang = jarak_meter

    def mulai_tangani(self, id_pawang: int) -> None:
        if self.__status != self.STATUS_MENUNGGU:
            raise ValueError("Hanya laporan berstatus menunggu yang bisa diproses.")
        self._id_pawang = id_pawang
        self.__status = self.STATUS_DIPROSES

    def lepaskan(self) -> None:
        """Pawang yang menangani berhalangan: laporan kembali menunggu."""
        if self.__status != self.STATUS_DIPROSES:
            raise ValueError("Laporan ini belum ditangani pawang.")
        self.__status = self.STATUS_MENUNGGU

    def tandai_selesai(self) -> None:
        if self.__status not in (self.STATUS_MENUNGGU, self.STATUS_DIPROSES):
            raise ValueError("Laporan sudah ditutup sebelumnya.")
        self.__status = self.STATUS_SELESAI

    def tandai_palsu(self) -> None:
        if self.__status not in (self.STATUS_MENUNGGU, self.STATUS_DIPROSES):
            raise ValueError("Laporan sudah ditutup sebelumnya.")
        self.__status = self.STATUS_PALSU

    def batalkan(self) -> None:
        if self.__status not in (self.STATUS_MENUNGGU, self.STATUS_DIPROSES):
            raise ValueError("Laporan sudah ditutup sebelumnya.")
        self.__status = self.STATUS_DIBATALKAN
