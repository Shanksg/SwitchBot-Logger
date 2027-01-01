"""Join local app log labels to observed unlock IDs, without guessing by order."""

from collections import defaultdict
from datetime import datetime

from homeassistant.util import dt as dt_util

from .history import METHODS

FORMAT = "%Y-%m-%d %H:%M"


def local_minute(timestamp):
    return dt_util.as_local(datetime.fromisoformat(timestamp)).strftime(FORMAT)


def valid_label(label):
    """Limit accidental PIN disclosure and Markdown injection on the history card."""
    return (
        isinstance(label, str)
        and 1 <= len(label) <= 60
        and label.isprintable()
        and any(c.isalpha() for c in label)
        and sum(c.isdigit() for c in label) < 4
        and not any(c in label for c in "[]<>|\\`")
        and "://" not in label
        and label.casefold() not in {"unknown", "deleted", "unnamed", "unassigned"}
    )


def safe_names(options):
    """Avoid exposing invalid display labels saved by earlier builds."""
    return {k: v for k, v in options.get("names", {}).items() if valid_label(v)}


def suggest_names(text, events, existing):
    """Ignore ambiguous minutes, conflicting labels and previously mapped IDs."""
    if len(text) > 50000 or len(text.splitlines()) > 500:
        raise ValueError("Too many rows")
    slots = defaultdict(set)
    for event in events:
        if event["action"] == "unlock" and event["credential"]:
            slots[local_minute(event["timestamp"]), event["method"]].add(
                (
                    event["credential"],
                    event["timestamp"],
                    event["sequence"],
                    event["record_type"],
                )
            )
    candidates = defaultdict(set)
    skipped = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        day, clock, method, name = line.split(maxsplit=3)
        minute = datetime.strptime(f"{day} {clock}", FORMAT).strftime(FORMAT)
        method = method.lower()
        name = name.strip()
        if method not in METHODS.values() or not valid_label(name):
            raise ValueError("Invalid log row")
        ids = slots[minute, method]
        if len(ids) != 1 or next(iter(ids))[0] in existing:
            skipped += 1
            continue
        candidates[next(iter(ids))[0]].add(name)
    result = {
        key: next(iter(labels))
        for key, labels in candidates.items()
        if len(labels) == 1
    }
    return result, skipped + len(candidates) - len(result)


EXPORT_PREFIX = "SWITCHBOT-LOGS/1 "
EXPORT_METHODS = {"pin", "fingerprint", "face"}


class ZoneMismatch(ValueError):
    """The app and Home Assistant must agree on the local time zone."""


def import_events(text, events, seen):
    """Match a loaded app view against one lock's successful Bluetooth events.

    Each candidate requires a match for the slot's latest observed use.
    Retain older exact matches separately so renames need no backfill.
    """
    if len(text) > 50000:
        raise ValueError("Export too large")
    lines = text.strip().splitlines()
    if not 2 <= len(lines) <= 501 or not lines[0].startswith(EXPORT_PREFIX):
        raise ValueError("Invalid export")
    if lines[0] != EXPORT_PREFIX + str(dt_util.DEFAULT_TIME_ZONE):
        raise ZoneMismatch

    # Normal history and a deep scan may overlap. Count distinct operations
    # even when two unlocks in the same minute use the same slot.
    by_minute = defaultdict(set)
    latest = dict(seen)
    for event in events:
        key = event["credential"]
        if (
            not key
            or event["action"] != "unlock"
            or event["method"] not in EXPORT_METHODS
        ):
            continue
        stamp = event["timestamp"]
        latest[key] = max(stamp, latest.get(key, ""))
        by_minute[local_minute(stamp), event["method"]].add(
            (key, stamp, event["sequence"], event["record_type"])
        )

    app_rows = defaultdict(list)
    for line in lines[1:]:
        day, clock, method, label = line.split(maxsplit=3)
        minute = f"{day} {clock}"
        label = label.strip()
        if (
            datetime.strptime(minute, FORMAT).strftime(FORMAT) != minute
            or method not in EXPORT_METHODS
            or not valid_label(label)
        ):
            raise ValueError("Invalid export row")
        app_rows[minute, method].append(label)

    matches = defaultdict(dict)
    for moment, labels in app_rows.items():
        records = by_minute[moment]
        if len(records) == 1 and len(labels) == 1:
            key, stamp, _, _ = next(iter(records))
            matches[key][stamp] = labels[0]
    result = {key: rows for key, rows in matches.items() if latest[key] in rows}
    return result, len(lines) - 1 - sum(map(len, result.values()))


def labeled_events(events, options):
    """Use the current label going forward and exact app evidence for older rows."""
    names = options.get("names", {})
    imported = options.get("imported", {})
    for event in events:
        key = event["credential"]
        if not key:
            continue
        name = names.get(key)
        evidence = imported.get(key)
        boundary = options.get("since", {}).get(key) or (
            max(evidence) if evidence else None
        )
        if name and boundary and event["timestamp"] < boundary:
            name = (evidence or {}).get(event["timestamp"])
        event["person"] = name if name and valid_label(name) else None
    return events
