"""Dates the reports depend on. Times are UTC."""
from datetime import datetime, timezone as tz

# The idea step became skippable and the proposal PDF optional (Diginorth-ideaskip, live 24 Dec 2026 13:28 GMT).
IDEA_SKIP_LIVE = datetime(2026, 12, 24, 13, 28, tzinfo=tz.utc)
# Release 1 went live on diginorth.net (Diginorth-release1/go-live log, 24 Dec 2026 15:52:30 GMT).
RELEASE1_LIVE = datetime(2026, 12, 24, 15, 52, 30, tzinfo=tz.utc)
# Known periods when visits were not recorded, as (start, end, reason). None are known; tests add one.
TRACKING_GAPS = ()
