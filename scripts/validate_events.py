"""Validate static/events.json and static/digest.json against docs/EVENTS_FEATURE.md.

Usage:
    python scripts/validate_events.py [--base PATH_TO_PREVIOUS_EVENTS_JSON]

With --base, also checks that no existing deal's phases were edited,
reordered or removed (only appends or whole-record removal are legal).
Exits 1 and prints every failure if any check fails.
"""

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUSES = {"rumored", "confirmed", "approved", "closed", "blocked", "abandoned"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")
CHANGE_RE = re.compile(r"^(NEW|ADVANCED|DROPPED): ")
NO_CHANGE = "No material changes today."
STALE_DAYS = 21


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", help="previous events.json to check append-only phases against")
    args = parser.parse_args()

    errors: list[str] = []

    # 1. Both files parse
    try:
        events = json.loads((ROOT / "static/events.json").read_text(encoding="utf-8"))
        digest = json.loads((ROOT / "static/digest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: could not parse JSON: {exc}")
        return 1

    deals = events.get("events", [])
    ids = [d.get("id") for d in deals]

    # 5. Dates
    if not DATETIME_RE.match(str(events.get("generatedAt", ""))):
        errors.append(f"generatedAt is not a full ISO 8601 datetime: {events.get('generatedAt')!r}")
    digest_date = str(digest.get("date", ""))
    if not DATE_RE.match(digest_date):
        errors.append(f"digest date is not YYYY-MM-DD: {digest_date!r}")

    # 4. Unique ids
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        errors.append(f"duplicate deal ids: {dupes}")

    for d in deals:
        did = d.get("id", "<no id>")
        phases = d.get("phases") or []
        # 2. At least one phase
        if not phases:
            errors.append(f"{did}: no phases")
            continue
        # 3. currentStatus matches last phase
        if d.get("currentStatus") != phases[-1].get("status"):
            errors.append(f"{did}: currentStatus {d.get('currentStatus')!r} != last phase {phases[-1].get('status')!r}")
        # 6. Status closed list
        if d.get("currentStatus") not in STATUSES:
            errors.append(f"{did}: invalid currentStatus {d.get('currentStatus')!r}")
        for p in phases:
            if p.get("status") not in STATUSES:
                errors.append(f"{did}: invalid phase status {p.get('status')!r}")
            if not DATE_RE.match(str(p.get("date", ""))):
                errors.append(f"{did}: phase date not YYYY-MM-DD: {p.get('date')!r}")
        # 8. Stale deals removed (lenient: more than 21 days, matching the routine prompt)
        if DATE_RE.match(digest_date):
            last = max((p.get("date", "") for p in phases if DATE_RE.match(str(p.get("date", "")))), default="")
            if last and date.fromisoformat(last) < date.fromisoformat(digest_date) - timedelta(days=STALE_DAYS):
                errors.append(f"{did}: stale (last phase {last}) but not removed")

    # 7. Append-only phases vs previous events.json
    if args.base:
        try:
            base = json.loads(Path(args.base).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"could not read base events.json: {exc}")
        else:
            current = {d.get("id"): d for d in deals}
            for old in base.get("events", []):
                new = current.get(old.get("id"))
                if new is None:
                    continue  # whole-record removal is legal
                old_phases = old.get("phases") or []
                if (new.get("phases") or [])[: len(old_phases)] != old_phases:
                    errors.append(f"{old.get('id')}: existing phases were edited, reordered or removed")
                for field in ("ticker", "counterparty", "type"):
                    if new.get(field) != old.get(field):
                        errors.append(f"{old.get('id')}: immutable field {field!r} changed")

    # 9. whatChanged
    changes = digest.get("whatChanged")
    if not isinstance(changes, list) or not changes:
        errors.append("whatChanged must be a non-empty list")
    elif changes != [NO_CHANGE] and not all(isinstance(c, str) and CHANGE_RE.match(c) for c in changes):
        errors.append("whatChanged must be exactly ['No material changes today.'] or only NEW/ADVANCED/DROPPED entries")

    # 10 + 11. Themes
    themes = digest.get("themes")
    if not isinstance(themes, list):
        errors.append("themes must be a list")
    else:
        if len(themes) > 5:
            errors.append(f"too many themes: {len(themes)}")
        for t in themes:
            note = t.get("note", "")
            if not any(i and i in note for i in ids):
                errors.append(f"theme {t.get('label')!r} names no existing deal id")
            if not isinstance(t.get("streak"), int):
                errors.append(f"theme {t.get('label')!r} has a non-integer streak")

    if errors:
        print(f"FAIL: {len(errors)} problem(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"OK: {len(deals)} deals, {len(themes)} themes, digest {digest_date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
