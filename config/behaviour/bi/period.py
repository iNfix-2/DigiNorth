"""Reporting windows in WAT: start-inclusive, end-exclusive, never past the moment the report is made (the cutoff)."""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

WAT = ZoneInfo("Africa/Lagos")
PRESETS = (("7d", "Last 7 days", 7), ("14d", "Last 14 days", 14), ("30d", "Last 30 days", 30), ("today", "Today", 1))
MAX_DAYS = 92
BUCKET_HOURS = 6


def local(moment):
    return moment.astimezone(WAT)


def midnight(day):
    """Midnight WAT at the start of a Lagos date, as an aware datetime."""
    return datetime.combine(day, time.min, tzinfo=WAT)


def fmt_day(day):
    return f"{day.day} {day:%b %Y}"


def label_for(first, last):
    if first == last:
        return fmt_day(first)
    if first.year == last.year and first.month == last.month:
        return f"{first.day} – {last.day} {last:%b %Y}"
    if first.year == last.year:
        return f"{first.day} {first:%b} – {last.day} {last:%b %Y}"
    return f"{fmt_day(first)} – {fmt_day(last)}"


@dataclass
class Period:
    start: datetime          # inclusive, aware
    end: datetime            # exclusive, aware (the cutoff when the window reaches now)
    cutoff: datetime         # when the report was made
    first: date              # first Lagos date shown
    last: date               # last Lagos date shown
    key: str = "7d"
    tracked_from: datetime | None = None
    notes: list = field(default_factory=list)

    @property
    def label(self):
        return label_for(self.first, self.last)

    @property
    def days(self):
        return [self.first + timedelta(days=i) for i in range((self.last - self.first).days + 1)]

    @property
    def partial_start(self):
        return self.start != midnight(self.first)

    @property
    def partial_end(self):
        return self.end != midnight(self.last + timedelta(days=1))

    def day_partial(self, day):
        return (day == self.first and self.partial_start) or (day == self.last and self.partial_end)

    def buckets(self, hours=BUCKET_HOURS):
        """Six-hour (or daily) intervals inside the window. The first and last may be shorter (partial)."""
        out, cursor = [], self.start
        while cursor < self.end:
            lt = local(cursor)
            if hours >= 24:
                nxt = midnight(lt.date() + timedelta(days=1))
            else:
                block = (lt.hour // hours + 1) * hours
                nxt = midnight(lt.date()) + timedelta(hours=block)
            nxt = min(nxt, self.end)
            out.append((cursor, nxt))
            cursor = nxt
        return out

    def as_json(self):
        return {"key": self.key, "label": self.label, "from": self.first.isoformat(), "to": self.last.isoformat(),
                "start": self.start.isoformat(), "end": self.end.isoformat(), "cutoff": self.cutoff.isoformat(),
                "start_local": local(self.start).strftime("%d %b %H:%M"), "end_local": local(self.end).strftime("%d %b %H:%M"),
                "partial_start": self.partial_start, "partial_end": self.partial_end, "tz": "Africa/Lagos (WAT)",
                "tracked_from": local(self.tracked_from).isoformat() if self.tracked_from else None, "notes": self.notes,
                "presets": [{"key": k, "label": l} for k, l, _ in PRESETS]}


def parse_day(text):
    try:
        return date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def build(params=None, now=None, tracked_from=None):
    """A Period from request parameters: ?period=7d|14d|30d|today|custom&from=YYYY-MM-DD&to=YYYY-MM-DD (to is inclusive)."""
    params = params or {}
    now = now or timezone.now()
    today = local(now).date()
    key = params.get("period") or "7d"
    first = last = None
    if key == "custom" or (params.get("from") and not params.get("period")):
        key = "custom"
        first, last = parse_day(params.get("from")), parse_day(params.get("to")) or today
    else:
        days = dict((k, n) for k, _, n in PRESETS).get(key)
        if days is None:
            key, days = "7d", 7
        last = today
        first = today - timedelta(days=days - 1)
    if not first or first > last:
        first = last
    last = min(last, today)
    first = min(first, last)
    if (last - first).days >= MAX_DAYS:
        first = last - timedelta(days=MAX_DAYS - 1)
    start = midnight(first)
    end = min(midnight(last + timedelta(days=1)), now)
    notes = []
    if tracked_from and start < tracked_from:
        notes.append(f"Visits are recorded from {local(tracked_from):%d %b %Y %H:%M} WAT; nothing before that is counted.")
        if tracked_from < end:
            start = tracked_from
            first = local(tracked_from).date()
    if end <= start:
        end = start
    return Period(start=start, end=end, cutoff=now, first=first, last=max(first, last), key=key, tracked_from=tracked_from, notes=notes)
