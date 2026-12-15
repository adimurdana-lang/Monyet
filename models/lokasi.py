import math


class Lokasi:
    """
    Class Value Object untuk merepresentasikan titik koordinat GPS
    dan menghitung jarak serta estimasi waktu tempuh antar dua lokasi.
    Menerapkan konsep Encapsulation pada atribut _lat dan _lng.
    """

    KECEPATAN_JALAN_MPS = 1.35  # Kecepatan jalan cepat petugas (~81 m/menit)
    FAKTOR_JALUR = 1.25  # Pengali jalur pejalan kaki/tangga dibanding garis lurus

    def __init__(self, lat: float, lng: float):
        lat = float(lat)
        lng = float(lng)
        if not (math.isfinite(lat) and math.isfinite(lng)):
            raise ValueError("Koordinat GPS tidak valid.")
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
            raise ValueError("Koordinat GPS tidak valid.")
        self._lat = lat
        self._lng = lng

    @property
    def lat(self) -> float:
        return self._lat

    @property
    def lng(self) -> float:
        return self._lng

    def hitung_jarak_ke(self, tujuan: "Lokasi") -> float:
        """Menghitung jarak ke lokasi tujuan dalam satuan meter (rumus Haversine)."""
        radius_bumi = 6_371_000  # meter
        lat1 = math.radians(self._lat)
        lat2 = math.radians(tujuan.lat)
        delta_lat = math.radians(tujuan.lat - self._lat)
        delta_lng = math.radians(tujuan.lng - self._lng)

        a = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lng / 2) ** 2
        )
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        return round(radius_bumi * c, 1)

    @staticmethod
    def estimasi_menit_dari_jarak(
        jarak_meter: float, buffer_menit: int = 0, sudah_jarak_rute: bool = False
    ) -> int:
        """Menghitung estimasi waktu jalan kaki pawang (dalam menit) dari jarak meter."""
        jarak_efektif = max(0.0, float(jarak_meter)) * (
            1.0 if sudah_jarak_rute else Lokasi.FAKTOR_JALUR
        )
        menit_jalan = max(
            1, math.ceil(jarak_efektif / (Lokasi.KECEPATAN_JALAN_MPS * 60))
        )
        return menit_jalan + max(0, int(buffer_menit))

    def estimasi_menit_ke(self, tujuan: "Lokasi", buffer_menit: int = 0) -> int:
        """Menghitung estimasi waktu jalan kaki ke titik tujuan (menit)."""
        return self.estimasi_menit_dari_jarak(
            self.hitung_jarak_ke(tujuan), buffer_menit=buffer_menit
        )

    def __repr__(self) -> str:
        return f"Lokasi(lat={self._lat:.6f}, lng={self._lng:.6f})"
