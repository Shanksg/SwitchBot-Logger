"""Read only the Lock Ultra history cursor and records through PySwitchbot."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime

LIMIT = 40
SCAN_LIMIT = 250
RECORD_SIZE = 14
METHODS = {1: "pin", 2: "nfc", 3: "fingerprint", 6: "face", 8: "palm_vein"}
SOURCES = {
    0: "remote",
    1: "app",
    6: "api",
    12: "matter",
    15: "keypad",
    16: "manual",
    18: "auto_lock",
    19: "scheduled_lock",
    22: "lock_button",
}


class HistoryError(Exception):
    """Safe, non-sensitive error details for the UI."""


async def read_history(
    send: Callable[..., Awaitable[bytes | None]],
    cached: list[bytes],
    *,
    on_record: Callable[[bytes], None] | None = None,
) -> list[bytes]:
    """Scan newest first. Publish atomically, never retry a cursor-advancing read."""

    async def request(command: str) -> bytes:
        result = await send(command, retry=0)
        if not result:
            raise HistoryError("No Bluetooth reply")
        if result[0] not in (1, 6):
            raise HistoryError(f"History request refused (status {result[0]})")
        return result[1:]

    async def next_record() -> bytes:
        body = await request("57001405")
        # A truncated reply is never proof that the history is empty.
        if len(body) < RECORD_SIZE or (any(body) and not any(body[:4])):
            raise HistoryError(f"Unexpected history format ({len(body)} bytes)")
        return body

    await request("5700140100000000")
    rows = []
    limit = SCAN_LIMIT if on_record is not None else LIMIT
    for _ in range(limit):
        body = await next_record()
        if not any(body) and not rows:
            # Some implementations use an upper timestamp instead of zero.
            upper = int(datetime.now(UTC).timestamp()) + 60
            await request(f"57001401{upper:08x}")
            body = await next_record()
        if not any(body):
            break
        record = bytes(body[:RECORD_SIZE])
        if on_record is None and cached and record == cached[0]:
            rows.extend(cached)
            break
        if record in rows:
            raise HistoryError("Lock repeated a record without advancing")
        rows.append(record)
        if on_record is not None:
            on_record(record)
    return rows[:LIMIT]


def operations(records: list[bytes], names: Mapping[str, str]) -> list[dict]:
    """Interpret the Ultra layout. Never attribute non-keypad actions to a person."""
    events = []
    # Newest first. Each latch can account for at most one deadbolt event.
    latches = {}
    for record in records:
        time = int.from_bytes(record[:4], "big")
        sequence, kind, source, flags, keypad, code, slot = record[4:11]
        if kind not in (1, 2):
            continue  # Door contact, alarms and configuration are not access events.
        if flags & 0x04 or (flags & 0x80 and flags & 1):
            action = "failed"
        elif flags & 0x80:
            action = "group_operation"
        elif kind == 2 and flags == 0:
            pending = latches.get((source, keypad, code, slot))
            if pending and 0 <= pending[-1] - time <= 6:
                pending.pop()
                continue
            action = "unlock"
        elif kind == 2:
            action = "unlock_report"
        elif flags & 0x40:
            if flags == 0x40:
                latches.setdefault((source, keypad, code, slot), []).append(time)
            action = "unlock"
        elif flags & 0x20:
            action = "half_lock"
        elif flags == 0:
            action = "lock"
        else:
            action = "unknown"

        origin = SOURCES.get(source, f"source_{source:02x}")
        is_credential = (
            source == 15 and code != 0 and action in ("unlock", "unlock_report")
        )
        method = (
            METHODS.get(code, f"credential_{code:02x}") if is_credential else origin
        )
        key = f"{keypad}/{method}/{slot}" if is_credential and code in METHODS else None
        events.append(
            {
                "timestamp": datetime.fromtimestamp(time, UTC).isoformat(),
                "sequence": sequence,
                "action": action,
                "source": origin,
                "method": method,
                "slot": slot if is_credential else None,
                "credential": key,
                "person": names.get(key) if key else None,
                "record_type": kind,
                "result_flags": flags,
            }
        )
    return events
