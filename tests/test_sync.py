"""HA-only matching and public API boundaries. No real account or device."""

import json
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from test_history import NOW, row
from custom_components.switchbot_access.sync import (
    SyncError,
    apply_pins,
    fetch_pins,
    learn_event,
    pin_labels,
    update_names,
)
from custom_components.switchbot_access.matching import labeled_events
from custom_components.switchbot_access.history import operations

LOCK = "020000000001"
PAD = "020000000002"
DEVICE = {
    "deviceId": PAD,
    "deviceType": "Keypad Vision",
    "lockDeviceId": LOCK,
    "keyList": [
        {"id": 11, "name": "Guest", "type": "permanent"},
        {"keyId": "12", "keyName": "Helper"},
        {"id": 13, "name": "123456"},
    ],
}


class LearnTest(unittest.TestCase):
    def test_clock_skew_with_continuous_lock_history(self):
        for offset in (-7200, -25, 40, 7200):
            with self.subTest(offset=offset):
                anchor = row(source=18, flags=0, seconds=offset - 30)
                latest = row(seconds=offset + 5, seq=1)
                result = learn_event([latest, anchor], anchor, "face", NOW, NOW + 10)
                self.assertEqual(result["credential"], "43/face/0")
                self.assertEqual(
                    result["timestamp"], operations([latest], {})[0]["timestamp"]
                )
                with self.assertRaisesRegex(SyncError, "learn_clock"):
                    learn_event([latest], None, "face", NOW, NOW + 10)
                with self.assertRaisesRegex(SyncError, "learn_ambiguous"):
                    learn_event([latest], anchor, "face", NOW, NOW + 10)
                with self.assertRaisesRegex(SyncError, "learn_method"):
                    learn_event([latest, anchor], anchor, "fingerprint", NOW, NOW + 10)

    def test_exit_button_then_relock_then_one_fingerprint(self):
        before = row(seconds=-15)
        button = row(source=22, seconds=1)
        relock = row(source=18, flags=0, seconds=29)
        finger = row("2b030b000000", seconds=34)
        final = row(source=18, flags=0, seconds=45)

        def detect(*rows):
            return learn_event(
                [*rows, before], before, "fingerprint", 1797400000, 1797400050
            )

        self.assertEqual(
            detect(final, finger, relock, button)["credential"], "43/fingerprint/11"
        )
        self.assertIsNone(detect(relock, button))
        for records in (
            [finger, button],
            [finger, relock, row(seconds=1)],
            [finger, relock, row("2b030a000000", seconds=1)],
            [finger, relock, button, button],
            [row(source=22, seconds=46), final, finger],
        ):
            with self.subTest(records=records), self.assertRaises(SyncError):
                detect(*records)

    def test_single_completed_credential_since_baseline(self):
        old = row(seconds=-30)
        first = row(seconds=1, kind=2, flags=0)
        latter = row(seconds=2)
        self.assertIsNone(learn_event([old], old, "face", 1797400000, 1797400010))
        self.assertEqual(
            learn_event([latter, first, old], old, "face", 1797400000, 1797400010)[
                "credential"
            ],
            "43/face/0",
        )
        finger = row("2b030a000000", seconds=3)
        self.assertEqual(
            learn_event([finger], None, "fingerprint", 1797400000, 1797400010)[
                "credential"
            ],
            "43/fingerprint/10",
        )
        for rows in [
            [first, first, old],
            [first],
            [finger, old],
            [finger, first, old],
            [row(seconds=-31), old],
            [row(seconds=-30, seq=1), old],
            [row(source=16), old],
            [row(flags=4), old],
            [row(kind=2, flags=1), old],
        ]:
            with self.subTest(rows=rows), self.assertRaises(SyncError):
                learn_event(rows, old, "face", 1797400000, 1797400010)

    def test_change_preserves_older_labels(self):
        key = "43/face/0"
        rows = [row(seconds=2), row(), row(seconds=-2)]
        events = operations(rows, {})
        saved = {
            "names": {key: "Older"},
            "imported": {
                key: {
                    events[-1]["timestamp"]: "Oldest",
                    events[1]["timestamp"]: "Older",
                }
            },
        }
        options = update_names(saved, {key: ("Newer", events[0]["timestamp"])}, events)
        self.assertEqual(
            [e["person"] for e in labeled_events(events, options)],
            ["Newer", "Older", "Oldest"],
        )
        self.assertEqual(saved["names"][key], "Older")


class PinTest(unittest.IsolatedAsyncioTestCase):
    def test_pin_rename_follows_the_lock_clock_in_both_directions(self):
        key = "43/pin/11"
        now = int(datetime.now(UTC).timestamp())
        for skew in (-7200, 7200):
            with self.subTest(skew=skew):
                seconds = now + skew - NOW
                latest = row("2b010b000000", seconds=seconds)
                future = row("2b010b000000", seconds=seconds + 1)
                events = operations([latest], {})
                entry = SimpleNamespace(options={"names": {key: "Original"}})
                history = SimpleNamespace(
                    entry=entry,
                    seen={
                        key: events[0]["timestamp"],
                        "43/face/0": operations([row(seconds=seconds + 3600)], {})[0][
                            "timestamp"
                        ],
                    },
                    events=events,
                    scan_events=[],
                )
                for name in ("First rename", "Second rename"):
                    entry.options = apply_pins(history, {key: "801"}, {"801": name})
                    labeled = labeled_events(
                        operations([future, latest], {}), entry.options
                    )
                    self.assertEqual([e["person"] for e in labeled], [name, "Original"])

    def test_crossed_pin_ids_and_invalid_links(self):
        a, b = "43/pin/11", "43/pin/12"
        labels = {"11": "First", "12": "Second"}
        history = SimpleNamespace(
            entry=SimpleNamespace(options={}),
            seen=dict.fromkeys([a, b, "43/face/11"], "2026-01-01T00:00:00+00:00"),
            events=[],
            scan_events=[],
        )
        links = {a: "12", b: "11"}
        self.assertEqual(
            apply_pins(history, links, labels)["names"], {a: "Second", b: "First"}
        )
        self.assertEqual(
            apply_pins(history, links, {"11": "First"})["names"], {b: "First"}
        )
        for invalid in (
            {a: "11", b: "11"},
            {"43/face/11": "11"},
            {"44/pin/11": "11"},
            {a: "99"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(SyncError):
                apply_pins(history, invalid, labels)

    def test_only_unique_pin_names_on_paired_device(self):
        other = dict(DEVICE, keyList=[{"id": 801, "name": "Separate API record"}])
        self.assertEqual(
            pin_labels([other], LOCK), (PAD, {"801": "Separate API record"})
        )
        self.assertEqual(
            pin_labels([DEVICE], LOCK), (PAD, {"11": "Guest", "12": "Helper"})
        )
        for devices in [
            [],
            [DEVICE, DEVICE],
            [DEVICE, dict(DEVICE, deviceId=LOCK)],
            [dict(DEVICE, lockDeviceId=PAD)],
            [dict(DEVICE, deviceType="Lock Ultra")],
            [dict(DEVICE, keyList=None)],
        ]:
            with self.assertRaises(SyncError):
                pin_labels(devices, LOCK)
        rows = DEVICE["keyList"] + [
            {"id": 11, "name": "Different"},
            {"id": 12, "name": "Duplicate"},
            {"id": 3, "keyId": 2, "name": "Conflict"},
            {"id": 4, "name": "Guest", "type": "fingerprint"},
            {"id": 5, "password": "Do not show"},
        ]
        self.assertEqual(pin_labels([dict(DEVICE, keyList=rows)], LOCK), (PAD, {}))

    async def test_fixed_endpoint_no_redirect_or_sensitive_errors(self):
        with patch(
            "custom_components.switchbot_access.sync.async_get_clientsession"
        ) as session:
            request = session.return_value.get
            response = request.return_value.__aenter__.return_value
            response.status = 200
            response.content = MagicMock()
            response.content.iter_chunked.return_value.__aiter__.return_value = [
                json.dumps(
                    {"statusCode": 100, "body": {"deviceList": [DEVICE]}}
                ).encode()
            ]
            self.assertEqual(
                await fetch_pins(None, "example", "sample", LOCK),
                (PAD, {"11": "Guest", "12": "Helper"}),
            )
            self.assertEqual(
                request.call_args.args, ("https://api.switch-bot.com/v1.1/devices",)
            )
            self.assertFalse(request.call_args.kwargs["allow_redirects"])
            self.assertEqual(
                set(request.call_args.kwargs["headers"]),
                {"Authorization", "sign", "nonce", "t"},
            )
            response.status = 302
            with self.assertRaises(SyncError):
                await fetch_pins(None, "example", "sample", LOCK)
            response.status = 200
            for raw in [b"invalid", b"x" * 1048577, b'{"statusCode":401}']:
                response.content.iter_chunked.return_value.__aiter__.return_value = [
                    raw
                ]
                with self.assertRaises(SyncError):
                    await fetch_pins(None, "example", "sample", LOCK)
            request.side_effect = RuntimeError("private material")
            with self.assertRaises(SyncError) as raised:
                await fetch_pins(None, "example", "sample", LOCK)
            self.assertNotIn("private", str(raised.exception))
