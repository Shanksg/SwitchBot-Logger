"""Exercise the optional macOS exporter with invented data and no UI access."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from homeassistant.util import dt as dt_util
from test_history import row
from custom_components.switchbot_access.history import operations
from custom_components.switchbot_access.matching import import_events


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class MacImportTest(unittest.TestCase):
    def test_app_to_home_assistant(self):
        folder = Path(__file__).resolve().parents[1] / "mac-import"
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main.swift"
            binary = Path(tmp) / "example"
            main.write_text("""
import Foundation
let reference = Date(timeIntervalSince1970: 1704067200)
let page = ["Logs", "Jan 1 (Monday)", "Unlocked Sample (Passcode) 00:05",
 "Deadbolt unlocked Sample (Passcode) 00:05", "Unlocked Left (Fingerprint) 00:04",
 "Unlocked Example (Face entry) 00:03", "Unlocked A (Face entry) 00:02",
 "Unlocked B (Face entry) 00:02", "Unlocked Private 1234 (Passcode) 00:01",
 "Unlocked Device button/key 00:00"]
precondition((try? makeExport(["Logs", "Loading"], today: reference)) == nil)
precondition((try? makeExport(["Logs", "Unlocked A (Passcode) 00:01"], today: reference)) == nil)
print(try makeExport(page, today: reference))
""")
            subprocess.run(
                [
                    "swiftc",
                    "-module-cache-path",
                    Path(tmp) / "cache",
                    *folder.glob("*.swift"),
                    "-o",
                    binary,
                ],
                check=True,
            )
            subprocess.run(
                [
                    "swiftc",
                    "-module-cache-path",
                    Path(tmp) / "cache",
                    folder / "Parser.swift",
                    folder / "Export.swift",
                    folder / "Accessibility.swift",
                    main,
                    "-o",
                    binary,
                ],
                check=True,
            )
            block = subprocess.check_output(
                [binary], text=True, env={**os.environ, "TZ": "UTC"}
            )
            self.assertEqual(len(block.splitlines()), 4)
            self.assertNotIn("Private", block)
            self.assertIn(
                block.splitlines()[0], ("SWITCHBOT-LOGS/1 GMT", "SWITCHBOT-LOGS/1 UTC")
            )
            # Apple calls UTC GMT. Use the same identifier on both sides.
            from zoneinfo import ZoneInfo

            old_zone = dt_util.DEFAULT_TIME_ZONE
            self.addCleanup(dt_util.set_default_time_zone, old_zone)
            dt_util.set_default_time_zone(ZoneInfo(block.splitlines()[0].split()[1]))
            data = [
                (1704067200 + 60 * n).to_bytes(4, "big") + row(payload)[4:]
                for n, payload in [
                    (5, "2b0101000000"),
                    (4, "2b0301000000"),
                    (3, "2b0601000000"),
                ]
            ]
            matches, skipped = import_events(block, operations(data, {}), {})
            self.assertEqual(skipped, 0)
            self.assertEqual(
                set(matches), {"43/pin/1", "43/face/1", "43/fingerprint/1"}
            )
