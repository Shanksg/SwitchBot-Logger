"""Regression tests for a one-time import scoped to one HA lock."""

import unittest

from homeassistant.util import dt as dt_util
from test_history import row
from custom_components.switchbot_access.history import operations
from custom_components.switchbot_access.matching import (
    local_minute,
    import_events,
    labeled_events,
)


def export(*rows):
    return "\n".join([f"SWITCHBOT-LOGS/1 {dt_util.DEFAULT_TIME_ZONE}", *rows])


def line(e, label):
    return f"{local_minute(e['timestamp'])} {e['method']} {label}"


class ImportTest(unittest.TestCase):
    def test_candidates_and_future_reads_without_app(self):
        events = operations([row(), row("2b030a000000"), row("2b010d000000")], {})
        text = export(*(line(e, n) for e, n in zip(events, ["A", "B", "C"])))
        choices, skipped = import_events(text, events + events, {})
        self.assertEqual(skipped, 0)
        self.assertEqual(set(choices), {"43/face/0", "43/fingerprint/10", "43/pin/13"})
        options = {
            "names": {k: v[max(v)] for k, v in choices.items()},
            "imported": choices,
        }
        fresh = operations(
            [row(seconds=120), row("2b0601000000", seconds=140), row(source=16)], {}
        )
        self.assertEqual(
            [e["person"] for e in labeled_events(fresh, options)], ["A", None, None]
        )

    def test_newest_label_only_for_future_and_old_evidence_preserved(self):
        items = operations([row(seconds=420), row(seconds=120), row()], {})
        a, gap, b = items
        text = export(line(a, "After"), line(b, "Before"))
        choices, _ = import_events(text, items, {})
        self.assertEqual(
            choices["43/face/0"], {a["timestamp"]: "After", b["timestamp"]: "Before"}
        )
        opts = {"names": {"43/face/0": "After"}, "imported": choices}
        self.assertEqual(
            [e["person"] for e in labeled_events(items, opts)],
            ["After", None, "Before"],
        )
        self.assertEqual(import_events(export(line(b, "Before")), items, {})[0], {})
        self.assertEqual(import_events(text, [b], {"43/face/0": a["timestamp"]})[0], {})

    def test_duplicate_slots_times_and_rows_are_not_guessed(self):
        e = operations([row()], {})[0]
        text = export(line(e, "Guest"))
        for second in [row(seconds=1, seq=2), row("2b0601000000"), row(seq=2)]:
            self.assertEqual(
                import_events(text, operations([row(), second], {}), {})[0], {}
            )
        for name in ["Guest", "Another"]:
            self.assertEqual(import_events(text + "\n" + line(e, name), [e], {})[0], {})

    def test_invalid_zone_version_and_unsafe_values(self):
        e = operations([row()], {})[0]
        for text in [
            "SWITCHBOT-LOGS/1 Other/Zone\n" + line(e, "Guest"),
            "SWITCHBOT-LOGS/2 UTC\n" + line(e, "Guest"),
            export(line(e, "123456")),
            export(line(e, "Key 12-34-56")),
            export(line(e, "Unknown")),
            export(line(e, "A\x00x")),
            export(),
        ]:
            with self.assertRaises(ValueError):
                import_events(text, [e], {})
