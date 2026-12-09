import math


class Lokasi:
    """
    Class Value Object untuk merepresentasikan titik koordinat GPS
    dan menghitung jarak antar dua lokasi menggunakan rumus Haversine.
    Menerapkan konsep Encapsulation pada atribut _lat dan _lng.
    """

    def __init__(self, lat: float, lng: float):
        lat = float(lat)
        lng = float(lng)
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

    def __repr__(self) -> str:
        return f"Lokasi(lat={self._lat:.6f}, lng={self._lng:.6f})"
