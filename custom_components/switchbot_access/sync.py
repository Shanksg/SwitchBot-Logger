"""On-demand label sources. Neither source can operate the lock."""

import asyncio
import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import datetime, timedelta

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .history import operations
from .matching import labeled_events, valid_label


class SyncError(Exception):
    """A fixed, translatable reason without account or credential information."""


def learn_event(records, anchor, method, start, end):
    """Require continuity with the pre-use read and one fresh, successful unlock."""
    if anchor is not None:
        if anchor not in records:
            raise SyncError("learn_ambiguous")
        records = records[: records.index(anchor)]
    if not records:
        return None
    events = operations(records, {})
    # History is newest first. A person starting indoors can use the inside
    # button to leave. Only discount that first exit after a recorded relock.
    if (
        len(events) >= 2
        and events[-1]["action"] == "unlock"
        and events[-1]["source"] == "lock_button"
        and events[-2]["action"] == "lock"
        and events[-1]["timestamp"] <= events[-2]["timestamp"]
        and all(e["timestamp"] >= events[-2]["timestamp"] for e in events[:-2])
    ):
        events.pop()
    unlocks = [e for e in events if e["action"] == "unlock"]
    if any(e["action"] not in ("lock", "unlock") for e in events) or len(unlocks) > 1:
        raise SyncError("learn_ambiguous")
    if not unlocks:
        return None
    event = unlocks[0]
    if not event["credential"]:
        raise SyncError("learn_ambiguous")
    if event["method"] != method:
        raise SyncError("learn_method")
    stamp = int(datetime.fromisoformat(event["timestamp"]).timestamp())
    if not start <= stamp <= end:
        # HA bounds the two reads with its monotonic timer. When the clocks
        # disagree, require the same baseline record AND forward progress
        # on the lock's own clock. Keep the original timestamp for labeling.
        if anchor is None or stamp <= int.from_bytes(anchor[:4], "big"):
            raise SyncError("learn_clock")
        event["outside_window"] = stamp - (start if stamp < start else end)
    return event


def update_names(options, changes: dict[str, tuple[str, str]], events):
    """Preserve prior exact evidence and visible labels across a rename."""
    names = dict(options.get("names", {}))
    imported = dict(options.get("imported", {}))
    boundaries = dict(options.get("since", {}))
    previous = labeled_events([dict(e) for e in events], options)
    for key, (label, since) in changes.items():
        if names.get(key) == label:
            continue
        evidence = dict(imported.get(key, {}))
        for event in previous:
            if (
                event["credential"] == key
                and event["timestamp"] < since
                and event["person"]
            ):
                evidence[event["timestamp"]] = event["person"]
        if evidence:
            imported[key] = {t: evidence[t] for t in sorted(evidence)[-250:]}
        boundaries[key] = since
        names[key] = label
    return {**options, "names": names, "imported": imported, "since": boundaries}


def _address(value):
    if not isinstance(value, str):
        return None
    value = value.replace(":", "").replace("-", "").upper()
    return value if re.fullmatch("[0-9A-F]{12}", value) else None


def pin_labels(devices, lock):
    """Restrict the inventory to a single Keypad Vision paired with this lock."""
    if (
        not lock
        or not isinstance(devices, list)
        or not all(isinstance(d, dict) for d in devices)
    ):
        raise SyncError("sync_failed")
    paired = [d for d in devices if _address(d.get("lockDeviceId")) == lock]
    if len(paired) != 1 or paired[0].get("deviceType") != "Keypad Vision":
        raise SyncError("sync_pair")
    pad = _address(paired[0].get("deviceId"))
    if (
        not pad
        or pad == lock
        or sum(_address(d.get("deviceId")) == pad for d in devices) != 1
    ):
        raise SyncError("sync_pair")
    rows = paired[0].get("keyList")
    if isinstance(rows, dict):
        rows = [rows] if "id" in rows or "keyId" in rows else list(rows.values())
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise SyncError("sync_failed")
    labels = {}
    seen = set()
    for row in rows:
        ids = {str(row[k]) for k in ("id", "keyId") if k in row}
        for api_id in ids & seen:
            labels.pop(api_id, None)
        repeated = bool(ids & seen)
        seen.update(ids)
        if repeated or len(ids) != 1:
            continue
        api_id = ids.pop()
        if not re.fullmatch("0|[1-9][0-9]{0,19}", api_id):
            continue
        if row.get("type", "permanent") not in (
            "permanent",
            "timeLimit",
            "disposable",
            "urgent",
        ):
            continue
        values = [row[k] for k in ("name", "keyName") if k in row]
        if values and all(v == values[0] for v in values) and valid_label(values[0]):
            labels[api_id] = values[0]
    return pad, labels


async def fetch_pins(hass, token, secret, lock):
    """One signed list request. Never log the response or exception details."""
    try:
        if not all(re.fullmatch(r"[!-~]{1,512}", v) for v in (token, secret)):
            raise SyncError("sync_failed")
        stamp = str(int(time.time() * 1000))
        nonce = str(uuid.uuid4())
        message = (token + stamp + nonce).encode("ascii")
        signature = hmac.digest(secret.encode("ascii"), message, hashlib.sha256)
        headers = {
            "Authorization": token,
            "t": stamp,
            "nonce": nonce,
            "sign": base64.b64encode(signature).decode("ascii"),
        }
        async with asyncio.timeout(15):
            async with async_get_clientsession(hass).get(
                "https://api.switch-bot.com/v1.1/devices",
                headers=headers,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise SyncError("sync_failed")
                body = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    if len(body) + len(chunk) > 1048576:
                        raise SyncError("sync_failed")
                    body.extend(chunk)
        result = json.loads(body)
        if str(result["statusCode"]) != "100":
            raise SyncError("sync_failed")
        return pin_labels(result["body"]["deviceList"], lock)
    except SyncError:
        raise
    except Exception:
        raise SyncError("sync_failed") from None


def observed_pins(history):
    """Only the lock history can supply Bluetooth slots."""
    return {key for key in history.seen if re.fullmatch(r"[0-9]+/pin/[0-9]+", key)}


async def pin_inventory(history, auth):
    """Check the device pair without inferring any API ID to slot links."""
    prefixes = {key.split("/")[0] for key in history.seen}
    if len(prefixes) != 1:
        raise SyncError("sync_pair")
    prefix = prefixes.pop()
    if not observed_pins(history):
        raise SyncError("sync_empty")
    parent = history.hass.config_entries.async_get_entry(history.entry.data["lock"])
    address = getattr(
        getattr(getattr(parent, "runtime_data", None), "device", None),
        "get_address",
        None,
    )
    lock = _address(address()) if callable(address) else None
    if not lock or history.scanning:
        raise SyncError("sync_pair")
    pad, labels = await fetch_pins(history.hass, auth["token"], auth["secret"], lock)
    binding = {"prefix": prefix, "pad": pad, "lock": lock}
    if (
        auth.get("binding", binding) != binding
        or history.scanning
        or {k.split("/")[0] for k in history.seen} != {prefix}
    ):
        raise SyncError("sync_pair")
    if not labels:
        raise SyncError("sync_empty")
    return binding, labels


def apply_pins(history, links, labels):
    """Use only user-confirmed one-to-one links. Never infer by number."""
    if not links.keys() <= observed_pins(history) or len(set(links.values())) != len(
        links
    ):
        raise SyncError("sync_pair")
    # BLE records have whole-second precision. Start after each slot's last
    # observed use, independent of HA time or a clock correction on another slot.
    changes = {}
    for key, api_id in links.items():
        if api_id in labels:
            since = datetime.fromisoformat(history.seen[key]) + timedelta(seconds=1)
            changes[key] = (labels[api_id], since.isoformat())
    if not changes:
        raise SyncError("sync_empty")
    options = update_names(
        history.entry.options, changes, history.events + history.scan_events
    )
    options.pop("follow_pins", None)
    return {**options, "pin_links": dict(links)}
