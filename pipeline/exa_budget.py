"""Daily Exa deduplication from the persisted run ledger (UTC day)."""
from datetime import datetime, timezone
from pathlib import Path
import json

def used_exa_today(path: Path, now: datetime) -> str | None:
    """Return an actual Exa attempt's run ID; zero-result/failed attempts count."""
    day = now.astimezone(timezone.utc).date()
    if not path.exists():
        return None
    for line in reversed(path.read_text(encoding="utf-8").splitlines()):
        try:
            row = json.loads(line)
            stamp = datetime.fromisoformat(row.get("started_at") or row.get("finished_at"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp.astimezone(timezone.utc).date() != day:
                continue
            cost = row.get("cost") or {}
            # A failed HTTP request still consumed an attempt, even if cost.total=0.
            # Positive spend also handles historical ledgers without a query count.
            if float(cost.get("queries") or 0) > 0 or float(cost.get("total") or 0) > 0:
                return str(row.get("id") or "?")
        except (ValueError, TypeError, AttributeError):
            continue
    return None
