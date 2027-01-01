"""Lock history protocol tests. No BLE access."""

import unittest
from unittest.mock import AsyncMock, call

from custom_components.switchbot_access.history import (
    HistoryError,
    operations,
    read_history,
)

NOW = 1797400000
END = b"\x01" + bytes(14)


def row(payload="2b0600000000", *, seconds=0, kind=1, source=15, flags=64, seq=0):
    return (
        (NOW + seconds).to_bytes(4, "big")
        + bytes([seq, kind, source, flags])
        + bytes.fromhex(payload)
    )


class HistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_unknown_trailing_data_is_discarded(self):
        pin = row("2b010d010000", kind=2, flags=0)
        finger = row("2b030a000000", seconds=-1)
        face = row(seconds=-2)
        ignored = row(source=16, seconds=-3)
        send = AsyncMock(
            side_effect=[
                b"\1",
                b"\1" + pin,
                b"\1" + finger + bytes(2),
                b"\1" + face + b"Example Name\x00",
                b"\1" + ignored + b"private",
                END,
            ]
        )
        progress = []
        result = await read_history(send, [], on_record=progress.append)
        self.assertEqual(send.await_count, 6)
        self.assertEqual(result, [pin, finger, face, ignored])
        self.assertEqual(progress, result)

    def test_payloads(self):
        for payload, method, slot in [
            ("2b010b010000", "pin", 11),
            ("2b030a000000", "fingerprint", 10),
            ("2b0600000000", "face", 0),
            ("2b0801000000", "palm_vein", 1),
            ("2b0200000000", "nfc", 0),
        ]:
            key = f"43/{method}/{slot}"
            [event] = operations([row(payload)], {key: "A"})
            self.assertEqual(
                (event["action"], event["method"], event["slot"], event["person"]),
                ("unlock", method, slot, "A"),
            )

    def test_distinct_and_unmapped(self):
        names = {"43/face/0": "A"}
        for record in [
            row("2b0800000000"),
            row("2c0600000000"),
            row("2bff00000000"),
            row(source=16),
            row(flags=0),
        ]:
            self.assertIsNone(operations([record], names)[0]["person"])

    def test_pair_and_door(self):
        records = [row(seconds=4), row(kind=3, source=128), row(kind=2, flags=0)]
        self.assertEqual(len(operations(records, {})), 1)
        self.assertEqual(operations(records[-1:], {})[0]["action"], "unlock")
        self.assertEqual(operations([row(flags=68)], {})[0]["action"], "failed")
        self.assertEqual(operations([row(flags=32)], {})[0]["action"], "half_lock")
        self.assertEqual(operations([row(flags=0)], {})[0]["action"], "lock")
        self.assertEqual(len(operations([row(), row("2b0601000000", seq=1)], {})), 2)

    def test_unlock_without_separate_latch_event(self):
        for code, method in [
            (1, "pin"),
            (2, "nfc"),
            (3, "fingerprint"),
            (6, "face"),
            (8, "palm_vein"),
        ]:
            credential = f"43/{method}/0"
            records = [
                row(source=18, flags=0, seconds=20),
                row(kind=3, source=128, seconds=2),
                row(f"2b{code:02x}00000000", kind=2, flags=0),
            ]
            lock, unlock = operations(records, {credential: "Alex"})
            self.assertEqual(lock["method"], "auto_lock")
            self.assertIsNone(lock["person"])
            self.assertEqual(unlock["action"], "unlock")
            self.assertEqual(unlock["credential"], credential)
            self.assertEqual(unlock["person"], "Alex")

    def test_no_false_success_on_failure_or_ambiguous_report(self):
        for flags in (4, 128, 129, 255):
            [entry] = operations([row(kind=2, flags=flags)], {"43/face/0": "Alex"})
            self.assertNotEqual(entry["action"], "unlock")
            self.assertIsNone(entry["person"])

    async def test_read_and_increment(self):
        send = AsyncMock(side_effect=[b"\x01", b"\x06" + row(), END])
        rows = await read_history(send, [])
        self.assertEqual(rows, [row()])
        self.assertEqual(
            send.await_args_list,
            [
                call("5700140100000000", retry=0),
                call("57001405", retry=0),
                call("57001405", retry=0),
            ],
        )
        next_row = row(seconds=2)
        send = AsyncMock(side_effect=[b"\x01", b"\x01" + next_row, b"\x01" + row()])
        self.assertEqual(await read_history(send, rows), [next_row, row()])

    async def test_bad_response_never_replaces_cache(self):
        for bad in [None, b"", b"\x02", b"\x01\x99", b"\x01" + bytes(6) + b"x" * 8]:
            with self.assertRaises(HistoryError):
                await read_history(AsyncMock(side_effect=[b"\x01", bad]), [row()])

    async def test_bounded(self):
        send = AsyncMock(
            side_effect=[b"\x01"] + [b"\x01" + row(seconds=-i) for i in range(50)]
        )
        self.assertEqual(len(await read_history(send, [])), 40)
        self.assertEqual(send.await_count, 41)

    async def test_long_scan_limits_records_not_their_age(self):
        rows = [row(seconds=-86400 * i) for i in range(251)]
        send = AsyncMock(side_effect=[b"\1", *(b"\1" + r for r in rows)])
        scanned = []
        recent = await read_history(send, [], on_record=scanned.append)
        self.assertEqual(scanned, rows[:250])
        self.assertEqual(recent, rows[:40])
        self.assertEqual(send.await_count, 251)

    async def test_alternate_cursor_and_empty_history(self):
        send = AsyncMock(side_effect=[b"\1", END, b"\1", b"\1" + row(), END])
        self.assertEqual(await read_history(send, []), [row()])
        self.assertTrue(send.await_args_list[2].args[0].startswith("57001401"))
        self.assertNotEqual(send.await_args_list[2], send.await_args_list[0])
        self.assertEqual(
            await read_history(AsyncMock(side_effect=[b"\1", END, b"\1", END]), []), []
        )

    async def test_interrupted_scan(self):
        cached = [row()]
        for last in [None, b"\1" + row(seconds=1)]:
            send = AsyncMock(side_effect=[b"\1", b"\1" + row(seconds=1), last])
            with self.assertRaises(HistoryError):
                await read_history(send, cached)
            self.assertEqual(cached, [row()])

    async def test_truncated_zeroes_are_not_end_markers(self):
        for short in (b"\x01", b"\x01" + bytes(13)):
            for prefix in ([], [END, b"\x01"], [b"\x01" + row()]):
                send = AsyncMock(side_effect=[b"\x01", *prefix, short, END, END])
                with self.assertRaises(HistoryError):
                    await read_history(send, [])

    def test_latch_only_consumes_one_matching_report(self):
        records = [
            row(seconds=4),
            row(kind=2, flags=0, seconds=3),
            row(kind=2, flags=0),
        ]
        self.assertEqual([e["record_type"] for e in operations(records, {})], [1, 2])
