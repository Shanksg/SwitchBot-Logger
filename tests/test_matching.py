"""Only suggest labels for unambiguous observations."""

import unittest
from unittest.mock import AsyncMock

from test_history import row

from custom_components.switchbot_access.history import (
    SCAN_LIMIT,
    operations,
    read_history,
)
from custom_components.switchbot_access.matching import local_minute, suggest_names


class TestMatching(unittest.IsolatedAsyncioTestCase):
    def test_conflicts(self):
        events = operations([row(), row("2b0601000000"), row("2b030a000000")], {})
        minute = local_minute(events[0]["timestamp"])
        sample = f"{minute} face Shared\n{minute} fingerprint Example Name\n{minute} nfc Missing"
        self.assertEqual(
            suggest_names(sample, events, {}),
            ({"43/fingerprint/10": "Example Name"}, 2),
        )
        self.assertEqual(
            suggest_names(sample + f"\n{minute} fingerprint Other", events, {}), ({}, 3)
        )
        self.assertEqual(
            suggest_names(sample, events, {"43/fingerprint/10": "Keep"}), ({}, 3)
        )
        with self.assertRaises(ValueError):
            suggest_names("invalid", events, {})

    async def test_scan_bounded(self):
        records = []
        send = AsyncMock(
            side_effect=[b"\1"]
            + [b"\1" + row(seconds=-i) for i in range(SCAN_LIMIT + 10)]
        )
        recent = await read_history(send, [row()], on_record=records.append)
        self.assertEqual(len(records), SCAN_LIMIT)
        self.assertEqual(send.await_count, SCAN_LIMIT + 1)
        self.assertEqual(recent, records[:40])

    def test_rejects_private_or_unsafe_labels_and_oversized_input(self):
        events = operations([row()], {})
        line = local_minute(events[0]["timestamp"]) + " face "
        for name in (
            "000000",
            "Guest 1-2-3-4",
            "![x](https://example.org)",
            "A\x00",
            "A\u202eB",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                suggest_names(line + name, events, {})
        with self.assertRaises(ValueError):
            suggest_names((line + "Guest\n") * 501, events, {})

    def test_duplicate_unlocks_in_one_minute_are_ambiguous(self):
        events = operations([row(), row(seq=2, seconds=1)], {})
        line = local_minute(events[0]["timestamp"]) + " face Sample"
        self.assertEqual(suggest_names(line, events, {}), ({}, 1))
        self.assertEqual(
            suggest_names(line, events[:1] * 2, {}), ({"43/face/0": "Sample"}, 0)
        )
