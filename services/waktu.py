from datetime import datetime, timedelta, timezone

# Bali memakai WITA (UTC+8) tanpa daylight saving, jadi offset tetap cukup
# dan tidak butuh paket tzdata di Windows.
WITA = timezone(timedelta(hours=8), name="WITA")


def sekarang() -> datetime:
    """Waktu saat ini dalam WITA, tanpa tzinfo agar sebanding dengan data lama di SQLite."""
    return datetime.now(WITA).replace(tzinfo=None)


def sekarang_iso() -> str:
    return sekarang().isoformat(timespec="seconds")
