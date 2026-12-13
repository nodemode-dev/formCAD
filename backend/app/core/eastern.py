from datetime import datetime, timedelta, timezone, tzinfo

STD = timedelta(hours=-5)
DST = timedelta(hours=-4)


def _sunday(year: int, month: int, nth: int) -> datetime:
    d = datetime(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=nth - 1)


class UsEastern(tzinfo):
    def utcoffset(self, dt):
        return STD + self.dst(dt)

    def dst(self, dt):
        if dt is None:
            return timedelta(0)
        start = _sunday(dt.year, 3, 2).replace(hour=2)
        end = _sunday(dt.year, 11, 1).replace(hour=2)
        naive = dt.replace(tzinfo=None, fold=0)
        if end - timedelta(hours=1) <= naive < end and dt.fold:
            return timedelta(0)
        return DST - STD if start <= naive < end else timedelta(0)

    def tzname(self, dt):
        return "EDT" if self.dst(dt) else "EST"

    def fromutc(self, dt):
        if dt.tzinfo is not self:
            raise ValueError("fromutc: dt.tzinfo is not self")
        u = dt.replace(tzinfo=None)
        start = _sunday(u.year, 3, 2).replace(hour=7)
        end = _sunday(u.year, 11, 1).replace(hour=6)
        if start <= u < end:
            return dt + DST
        local = dt + STD
        return local.replace(fold=1) if end <= u < end + timedelta(hours=1) else local


def zone() -> tzinfo:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("America/New_York")
    except Exception:
        return UsEastern()


EASTERN = zone()


def now() -> datetime:
    return datetime.now(timezone.utc).astimezone(EASTERN)
