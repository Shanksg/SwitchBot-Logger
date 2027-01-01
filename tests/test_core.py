"""Exercise the custom component in a temporary, offline Home Assistant instance."""

import asyncio
import json
import tempfile
import unittest
from importlib.metadata import requires, version
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, patch
from homeassistant.exceptions import HomeAssistantError

import probatio
import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.components.marketplace.repositories.integration import (
    _check_loadable_manifest,
)
from homeassistant.components.marketplace.utils.validate import (
    REPOSITORY_MANIFEST_VALUES,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from switchbot import SwitchbotLockUltra
from test_history import END, row

from custom_components.switchbot_access.matching import local_minute

DOMAIN = "switchbot_access"
ROOT = Path(__file__).resolve().parents[1]


class TestCore(unittest.IsolatedAsyncioTestCase):
    def test_core_supplies_form_schema_library(self):
        # The component relies on Core's schema library instead of installing its own.
        self.assertIn(f"probatio=={version('probatio')}", requires("homeassistant"))

    def test_manifests(self):
        _check_loadable_manifest(ROOT / "custom_components" / DOMAIN, DOMAIN)
        for key, value in json.loads((ROOT / "hacs.json").read_text()).items():
            self.assertEqual(REPOSITORY_MANIFEST_VALUES[key](value), value)

    async def test_core(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        (Path(sandbox.name) / "custom_components").symlink_to(
            ROOT / "custom_components"
        )
        hass = core.HomeAssistant(sandbox.name)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        entries = hass.config_entries = config_entries.ConfigEntries(hass, {})
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        self.addAsyncCleanup(hass.async_stop, force=True)
        hass.config.components.add("switchbot")
        parent = config_entries.ConfigEntry(
            domain="switchbot",
            title="Front door",
            data={"sensor_type": "lock_ultra"},
            version=1,
            minor_version=1,
            source="user",
            unique_id="test_lock",
            options={},
            discovery_keys=MappingProxyType({}),
            subentries_data=(),
            state=config_entries.ConfigEntryState.LOADED,
        )
        entries._entries[parent.entry_id] = parent
        send = AsyncMock(
            spec=SwitchbotLockUltra._send_command,
            side_effect=[b"\1", b"\1" + row(), END],
        )
        parent.runtime_data = SimpleNamespace(
            device=SimpleNamespace(_send_command=send)
        )
        lock = er.async_get(hass).async_get_or_create(
            "lock",
            "switchbot",
            "test_lock",
            config_entry=parent,
            suggested_object_id="front_door",
        )
        hass.states.async_set(lock.entity_id, "locked")
        flow = await entries.flow.async_init(DOMAIN, context={"source": "user"})
        self.assertEqual(flow["type"], "form", flow)
        selection = flow["data_schema"]({"lock": parent.entry_id})
        result = await entries.flow.async_configure(flow["flow_id"], selection)
        self.assertEqual(result["type"], "create_entry", result)
        entry = result["result"]
        await hass.async_block_till_done()
        self.assertEqual(
            entry.state, config_entries.ConfigEntryState.LOADED, entry.reason
        )
        registry = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        ids = {e.translation_key: e.entity_id for e in registry}
        self.assertEqual(
            set(ids),
            {
                "last_operation",
                "last_unlock",
                "last_unlock_method",
                "history_status",
                "read_history",
                "find_older_ids",
                "sync_pins",
            },
        )

        async def configure(choice):
            form = await entries.options.async_init(entry.entry_id)
            self.assertEqual(form["type"], "form")
            fields = probatio.to_field_list(
                form["data_schema"], custom_serializer=cv.custom_serializer
            )
            listing = fields[0]["selector"]["select"]
            self.assertEqual(listing["mode"], "list")
            choices = listing["options"]
            self.assertEqual(
                choices[-1], {"value": "match", "label": "Match names from app history"}
            )
            actions = {"pins", "disconnect", "learn"}
            self.assertEqual([v["value"] for v in choices[:2]], ["learn", "pins"])
            credentials = [v for v in choices[:-1] if v["value"] not in actions]
            self.assertEqual(
                {v["value"] for v in credentials}, set(entry.runtime_data.seen)
            )
            for item in credentials:
                key = item["value"]
                self.assertIn(key, item["label"])
                self.assertIn(local_minute(entry.runtime_data.seen[key]), item["label"])
                self.assertIn(
                    entry.options.get("names", {}).get(key, "Unassigned"), item["label"]
                )
            return await entries.options.async_configure(
                form["flow_id"], form["data_schema"]({"credential": choice})
            )

        async def press():
            await hass.services.async_call(
                "button", "press", {"entity_id": ids["read_history"]}, blocking=True
            )

        refreshed = asyncio.Event()
        unsubscribe = entry.runtime_data.async_add_listener(refreshed.set)
        await hass.async_start()
        await asyncio.wait_for(refreshed.wait(), timeout=4)

        def state(key):
            return hass.states.get(ids[key])

        self.assertEqual(state("last_unlock").state, "43/face/0")
        self.assertEqual(state("last_unlock_method").state, "face")
        self.assertEqual(state("history_status").state, "ready")
        options = await configure("43/face/0")
        self.assertEqual(options["type"], "form", options)
        for unsafe in ("000000", "Guest 00-00", "[Guest](https://example.org)"):
            invalid = await entries.options.async_configure(
                options["flow_id"], options["data_schema"]({"name": unsafe})
            )
            self.assertEqual(invalid["errors"]["base"], "invalid_name")
            self.assertFalse(entry.options.get("names"))
        await entries.options.async_configure(
            options["flow_id"],
            options["data_schema"]({"name": "Alex"}),
        )
        await hass.async_block_till_done()
        self.assertEqual(state("last_unlock").state, "Alex")
        self.assertFalse(
            {"person", "credential", "slot", "timestamp"}
            & state("last_unlock_method").attributes.keys()
        )
        self.assertEqual(send.await_count, 3)
        self.assertEqual(state("last_operation").state, "unlock · Alex (face)")
        send.side_effect = [b"\1", b"\1" + row()]
        await press()
        self.assertEqual(send.await_count, 5)
        send.side_effect = [
            b"\1",
            b"\1" + row(source=16, flags=0, seconds=10),
            b"\1" + row(),
        ]
        refreshed.clear()
        hass.states.async_set(lock.entity_id, "unlocked")
        await hass.async_block_till_done()
        self.assertIsNotNone(entry.runtime_data.cancel_timer)
        await asyncio.wait_for(refreshed.wait(), timeout=8)
        unsubscribe()
        self.assertEqual(state("last_operation").attributes["method"], "manual")
        self.assertEqual(len(state("last_operation").attributes["recent"]), 2)
        self.assertEqual(state("last_unlock").state, "Alex")
        card = yaml.safe_load((ROOT / "examples/history-card.yaml").read_text())
        template = (
            card["content"]
            .replace("sensor.front_door_access_last_operation", ids["last_operation"])
            .replace("sensor.front_door_access_history_status", ids["history_status"])
        )
        rendered = Template(template, hass).async_render(strict=True)
        self.assertIn("Face | Alex", rendered)
        self.assertIn("Lock | Manual", rendered)
        self.assertNotIn("out of date", rendered)
        send.side_effect = TimeoutError("secret")
        await entry.runtime_data.async_refresh()
        self.assertEqual(state("history_status").state, "error")
        self.assertNotIn("secret", str(state("history_status").attributes))
        self.assertEqual(state("last_unlock").state, "Alex")
        self.assertIn("out of date", Template(template, hass).async_render(strict=True))
        options = await configure("43/face/0")
        await entries.options.async_configure(options["flow_id"], {"name": ""})
        await hass.async_block_till_done()
        self.assertEqual(state("last_unlock").state, "43/face/0")
        # An Ultra that does not pull the latch emits type 2 with zero flags,
        # followed by an automatic relock. Reproduce the observed order.
        batch = []
        for index, (source, payload) in enumerate(
            [
                (15, "2b010b010000"),
                (15, "2b030a000000"),
                (22, "000000000000"),
                (15, "2b030a000000"),
                (22, "000000000000"),
            ]
        ):
            offset = 1000 - index * 100
            batch.extend(
                [
                    row("000000000000", source=18, flags=0, seconds=offset),
                    row(payload, kind=2, source=source, flags=0, seconds=offset - 20),
                ]
            )
        send.side_effect = [b"\1", *(b"\1" + record for record in batch), END]
        await press()
        self.assertEqual(state("last_operation").state, "lock · auto_lock")
        self.assertEqual(state("last_unlock").state, "43/pin/11")
        self.assertEqual(state("last_unlock_method").state, "pin")
        recent = state("last_operation").attributes["recent"]
        self.assertEqual(
            [r["method"] for r in recent if r["action"] == "unlock"],
            ["pin", "fingerprint", "lock_button", "fingerprint", "lock_button"],
        )
        self.assertIsNone(recent[5]["person"])
        options = await configure("43/pin/11")
        await entries.options.async_configure(
            options["flow_id"],
            options["data_schema"]({"name": "Sam"}),
        )
        await hass.async_block_till_done()
        self.assertEqual(state("last_unlock").state, "Sam")
        self.assertEqual(state("last_unlock_method").state, "pin")
        self.assertIn("PIN | Sam", Template(template, hass).async_render(strict=True))
        # Only the longer manual scan can reach this palm slot. The existing
        # head must not stop the scan or the subsequent short refresh.
        earlier = row("2b0800000000", kind=2, flags=0, seconds=-86400)
        nfc = row("2b0203000000", kind=2, flags=0, seconds=-80)
        records = batch + [row(kind=3, seconds=-i) for i in range(44)] + [nfc, earlier]
        send.side_effect = [b"\1", *(b"\1" + r for r in records), END]
        with patch(
            "custom_components.switchbot_access.asyncio", wraps=asyncio
        ) as runtime:
            await hass.services.async_call(
                "button", "press", {"entity_id": ids["find_older_ids"]}, blocking=True
            )
            history = entry.runtime_data
            await history.scan_task
            runtime.timeout.assert_called_once_with(180)
        self.assertEqual(state("history_status").attributes["scan_records"], 56)
        self.assertEqual(state("history_status").attributes["known_ids"], 5)
        self.assertEqual(state("history_status").attributes["record_count"], 40)
        self.assertEqual(state("last_unlock").state, "Sam")
        options = await configure("match")
        first, palm = history.scan_events[1], history.scan_events[-1]
        rows = (
            f"{local_minute(first['timestamp'])} pin Existing label\n"
            f"{local_minute(palm['timestamp'])} palm_vein New label"
        )
        review = await entries.options.async_configure(
            options["flow_id"], options["data_schema"]({"rows": rows})
        )
        self.assertEqual(review["step_id"], "review")
        self.assertEqual(review["description_placeholders"]["skipped"], "1")
        self.assertEqual(entry.options["names"], {"43/pin/11": "Sam"})
        self.assertEqual(review["data_schema"]({}), {"apply": ["43/palm_vein/0"]})
        await entries.options.async_configure(
            review["flow_id"], review["data_schema"]({})
        )
        self.assertEqual(
            entry.options["names"], {"43/pin/11": "Sam", "43/palm_vein/0": "New label"}
        )
        send.side_effect = [b"\1", b"\1" + records[0]]
        await press()
        self.assertTrue(await entries.async_reload(entry.entry_id))
        self.assertEqual(len(entry.runtime_data.seen), 5)
        self.assertIn("43/palm_vein/0", entry.runtime_data.seen)
        options = await configure("43/palm_vein/0")
        self.assertEqual(
            options["description_placeholders"]["credential"], "43/palm_vein/0"
        )
        await entries.options.async_configure(
            options["flow_id"],
            options["data_schema"]({"name": "Taylor"}),
        )
        self.assertEqual(
            entry.options["names"], {"43/pin/11": "Sam", "43/palm_vein/0": "Taylor"}
        )
        # A saved log block supplies time, method and label only once.
        self.assertEqual(state("history_status").attributes["unassigned_ids"], 3)
        new_read = [
            row(seconds=2400),
            row("2b030a000000", seconds=2200),
            row("2b010b010000", seconds=2000),
        ]
        send.side_effect = [b"\1", *(b"\1" + r for r in new_read), END]
        await press()
        history = entry.runtime_data
        rows = [f"SWITCHBOT-LOGS/1 {dt_util.DEFAULT_TIME_ZONE}"]
        for event, name in zip(history.events, ("Casey", "Lou", "Renamed")):
            rows.append(f"{local_minute(event['timestamp'])} {event['method']} {name}")
        options = await configure("match")
        review = await entries.options.async_configure(
            options["flow_id"], options["data_schema"]({"rows": "\n".join(rows)})
        )
        self.assertEqual(review["step_id"], "review")
        self.assertEqual(
            set(review["data_schema"]({})["apply"]), {"43/face/0", "43/fingerprint/10"}
        )
        self.assertEqual(state("last_unlock").state, "43/face/0")
        self.assertTrue(state("last_unlock").attributes["needs_name"])
        await entries.options.async_configure(
            review["flow_id"], review["data_schema"]({})
        )
        await hass.async_block_till_done()
        self.assertEqual(state("last_unlock").state, "Casey")
        self.assertEqual(entry.options["names"]["43/pin/11"], "Sam")
        self.assertEqual(state("history_status").attributes["unassigned_ids"], 1)
        self.assertFalse(state("last_unlock").attributes["needs_name"])

        # Running again offers only the changed PIN, unchecked until approved.
        async def repeat_import(block):
            form = await configure("match")
            return await entries.options.async_configure(
                form["flow_id"], form["data_schema"]({"rows": block})
            )

        block = "\n".join(rows)
        bad_zone = await repeat_import(
            block.replace(str(dt_util.DEFAULT_TIME_ZONE), "Other/Zone", 1)
        )
        self.assertEqual(bad_zone["errors"]["base"], "invalid_zone")
        review = await repeat_import(block)
        self.assertEqual(review["data_schema"]({})["apply"], [])
        await entries.options.async_configure(
            review["flow_id"], review["data_schema"]({"apply": ["43/pin/11"]})
        )
        await hass.async_block_till_done()
        self.assertEqual(entry.options["names"]["43/pin/11"], "Renamed")
        self.assertEqual((await repeat_import(block))["reason"], "unchanged")
        self.assertTrue(await entries.async_reload(entry.entry_id))
        send.side_effect = [b"\1", b"\1" + row("2b030a000000", seconds=2600), END]
        await press()
        self.assertEqual(state("last_unlock").state, "Lou")
        send.side_effect = [b"\1", b"\1" + row("2b0607000000", seconds=2700), END]
        await press()
        self.assertEqual(state("last_unlock").state, "43/face/7")
        self.assertTrue(state("last_unlock").attributes["needs_name"])
        self.assertEqual(state("history_status").attributes["unassigned_ids"], 2)
        # Removing one label must not drop another slot's import metadata.
        form = await configure("43/face/0")
        await entries.options.async_configure(form["flow_id"], {"name": ""})
        self.assertNotIn("43/face/0", entry.options["imported"])
        self.assertIn("43/fingerprint/10", entry.options["imported"])
        # Upgrades can carry invalid names from early builds. Never echo them.
        key = "43/face/7"
        entries.async_update_entry(
            entry,
            options={
                **entry.options,
                "names": {**entry.options["names"], key: "000000"},
            },
        )
        await hass.async_block_till_done()
        self.assertTrue(state("last_unlock").attributes["needs_name"])
        self.assertEqual(state("history_status").attributes["unassigned_ids"], 3)
        form = await entries.options.async_init(entry.entry_id)
        self.assertNotIn(
            "000000",
            str(
                probatio.to_field_list(
                    form["data_schema"], custom_serializer=cv.custom_serializer
                )
            ),
        )
        edit = await entries.options.async_configure(
            form["flow_id"], {"credential": key}
        )
        self.assertNotIn(
            "000000",
            str(
                probatio.to_field_list(
                    edit["data_schema"], custom_serializer=cv.custom_serializer
                )
            ),
        )
        await entries.options.async_configure(edit["flow_id"], {"name": ""})

        history = entry.runtime_data
        line = f"{local_minute(history.events[0]['timestamp'])} face Guest"
        for block in (line, f"SWITCHBOT-LOGS/1 {dt_util.DEFAULT_TIME_ZONE}\n{line}"):
            proposal = await repeat_import(block)
            self.assertEqual(proposal["step_id"], "review")
            history.scan_events = [
                {**history.events[0], "sequence": 22, "credential": "43/face/8"}
            ]
            rejected = await entries.options.async_configure(
                proposal["flow_id"], {"apply": [key]}
            )
            self.assertEqual(rejected["reason"], "history_changed")
            self.assertNotIn(key, entry.options["names"])
            history.scan_events = []

        send.side_effect = [b"\1", b"\1" + row(), b"\1"]
        history.find_older_ids()
        await history.scan_task
        self.assertEqual(state("history_status").state, "scan_incomplete")
        self.assertEqual((await repeat_import(line))["reason"], "history_changed")
        self.assertEqual(state("last_unlock").state, key)
        send.side_effect = [b"\1", END, b"\1", END]
        history.find_older_ids()
        await history.scan_task
        self.assertEqual(state("history_status").state, "ready")
        self.assertEqual(state("history_status").attributes["record_count"], 0)
        self.assertEqual(state("last_unlock").state, "unknown")

        async def submit(form, values):
            return await entries.options.async_configure(
                form["flow_id"], form["data_schema"](values)
            )

        hass.states.async_set(
            "person.example", "home", {"friendly_name": "Example resident"}
        )

        async def learn(method):
            form = await configure("learn")
            self.assertEqual(form["step_id"], "learn")
            fields = probatio.to_field_list(
                form["data_schema"], custom_serializer=cv.custom_serializer
            )
            self.assertIn("Example resident", str(fields))
            self.assertNotIn("000000", str(fields))
            send.side_effect = [b"\1", b"\1" + row(seconds=3000), END]
            return await submit(form, {"name": "Visitor", "method": method})

        anchor = row(seconds=3000)
        options_text = await async_get_translations(hass, "en", "options", [DOMAIN])
        self.assertIn(
            "unlock time",
            options_text[f"component.{DOMAIN}.options.step.clock_retry.title"],
        )
        with patch("custom_components.switchbot_access.config_flow.time") as clock:
            clock.time.return_value = 1797403002
            clock.monotonic.return_value = 1
            detect = await learn("face")
            self.assertEqual(detect["step_id"], "detect")
            send.side_effect = [b"\1", b"\1" + anchor]
            retry = await submit(detect, {})
            self.assertEqual(retry["errors"]["base"], "learn_wait")
            clock.monotonic.return_value = 122
            self.assertEqual((await submit(retry, {}))["reason"], "learn_expired")
            detect = await learn("face")
            send.side_effect = [b"\1", b"\1" + row(seconds=2990), b"\1" + anchor]
            retry = await submit(detect, {})
            self.assertEqual(retry["step_id"], "clock_retry")
            self.assertIn(
                "No name saved",
                str(
                    probatio.to_field_list(
                        retry["data_schema"], custom_serializer=cv.custom_serializer
                    )
                ),
            )
            form = await submit(retry, {"retry": "restart"})
            self.assertEqual(form["step_id"], "learn")
            send.side_effect = [b"\1", b"\1" + anchor, END]
            detect = await submit(form, {"name": "Visitor", "method": "face"})
            send.side_effect = [b"\1", b"\1" + row(seconds=3003), b"\1" + anchor]
            clock.monotonic.side_effect = [241, 243]
            self.assertEqual((await submit(detect, {}))["reason"], "learn_expired")
            clock.monotonic.side_effect = None
            self.assertNotIn("Visitor", entry.options["names"].values())
            # An earlier use recorded before a clock correction can appear
            # later than the current unlock. Don't offer an unsavable match.
            detect = await learn("face")
            clock.time.return_value = 1797403010
            send.side_effect = [b"\1", b"\1" + row(seconds=3006), b"\1" + anchor]
            with patch.dict(
                entry.runtime_data.seen, {"43/face/0": "2030-01-01T00:00:00+00:00"}
            ):
                self.assertEqual((await submit(detect, {}))["step_id"], "clock_retry")
            entries.options.async_abort(detect["flow_id"])
            for choice, skew, elapsed in (
                ("no", 0, 10),
                ("no", -120, 10),
                ("yes", 0, 121),
                ("yes", 120, 119),
            ):
                start = clock.monotonic.return_value
                clock.time.return_value = 1797403002 + skew
                detect = await learn("fingerprint")
                clock.monotonic.return_value = start + 8
                clock.time.return_value = 1797403010 + skew
                send.side_effect = [
                    b"\1",
                    b"\1" + row("2b030a000000", seconds=3005),
                    b"\1" + anchor,
                ]
                confirm = await submit(detect, {})
                self.assertEqual(confirm["step_id"], "confirm_learn", confirm)
                fields = probatio.to_field_list(
                    confirm["data_schema"], custom_serializer=cv.custom_serializer
                )
                self.assertEqual("Lock time" in str(fields), bool(skew))
                self.assertEqual(entry.options["names"]["43/fingerprint/10"], "Lou")
                clock.monotonic.return_value = start + elapsed
                result = await submit(confirm, {"confirm": choice})
                if choice == "no":
                    self.assertEqual(result["reason"], "cancelled")
                    self.assertEqual(entry.options["names"]["43/fingerprint/10"], "Lou")
                elif elapsed > 120:
                    self.assertEqual(result["type"], "abort")
                    self.assertEqual(result["reason"], "learn_expired")
                    self.assertEqual(entry.options["names"]["43/fingerprint/10"], "Lou")
                else:
                    self.assertEqual(result["type"], "create_entry")
            await hass.async_block_till_done()
            self.assertEqual(state("last_unlock").state, "Visitor")

        async def sync():
            await hass.services.async_call(
                "button", "press", {"entity_id": ids["sync_pins"]}, blocking=True
            )

        form = await configure("learn")
        send.side_effect = TimeoutError("private detail")
        self.assertEqual(
            (await submit(form, {"method": "face", "name": "Example resident"}))[
                "reason"
            ],
            "learn_failed",
        )
        self.assertNotIn("Example resident", entry.options["names"].values())
        parent.runtime_data.device.get_address = lambda: "02:00:00:00:00:01"
        with patch(
            "custom_components.switchbot_access.sync.fetch_pins",
            return_value=("020000000002", {"11": "Wrong", "801": "Account"}),
        ) as fetch:
            with self.assertRaises(HomeAssistantError):
                await sync()
            fetch.assert_not_called()
            form = await configure("pins")
            self.assertEqual(form["step_id"], "pins")
            inputs = probatio.to_field_list(
                form["data_schema"], custom_serializer=cv.custom_serializer
            )
            self.assertTrue(
                all(f["selector"]["text"]["type"] == "password" for f in inputs)
            )
            with patch.dict(
                entry.runtime_data.seen, {"43/pin/12": "2026-01-02T00:00:00+00:00"}
            ):
                follow = await submit(
                    form, {"token": "fixture-only", "secret": "fixture-only"}
                )
                self.assertEqual(follow["step_id"], "follow", follow)
                self.assertEqual(
                    follow["data_schema"]({}), {"slot_11": "skip", "slot_12": "skip"}
                )
                retry = await submit(follow, {"slot_11": "801", "slot_12": "801"})
                self.assertEqual(retry["errors"]["base"], "duplicate_pin")
                self.assertNotIn("pin_sync", entry.data)
                await submit(retry, {"slot_11": "801"})
            self.assertEqual(entry.options["pin_links"], {"43/pin/11": "801"})
            self.assertEqual(entry.options["names"]["43/pin/11"], "Account")
            self.assertNotIn("fixture-only", str(entry.options))
            self.assertTrue(await entries.async_reload(entry.entry_id))
            fetch.assert_awaited_once()
            fetch.return_value = ("020000000003", {"801": "Other keypad"})
            with self.assertRaises(HomeAssistantError):
                await sync()
            self.assertEqual(entry.options["names"]["43/pin/11"], "Account")
            fetch.return_value = ("020000000002", {"11": "Wrong"})
            with self.assertRaises(HomeAssistantError):
                await sync()
            self.assertEqual(entry.options["names"]["43/pin/11"], "Account")
            fetch.return_value = ("020000000002", {"801": "Changed", "11": "Wrong"})
            await sync()
            await hass.async_block_till_done()
            self.assertEqual(entry.options["names"]["43/pin/11"], "Changed")
            self.assertEqual(entry.options["names"]["43/fingerprint/10"], "Visitor")
            self.assertEqual(
                state("history_status").attributes["pin_sync"]["changed"], 1
            )
            self.assertNotIn("fixture-only", str(state("history_status").attributes))
            await submit(await configure("43/pin/11"), {"name": "Local"})
            self.assertFalse(entry.options.get("pin_links"))
            # Legacy slot lists cannot authorize sync, even when IDs coincide.
            entries.async_update_entry(
                entry, options={**entry.options, "follow_pins": ["43/pin/11"]}
            )
            fetch.reset_mock()
            with self.assertRaises(HomeAssistantError):
                await sync()
            fetch.assert_not_called()
            self.assertEqual(entry.options["names"]["43/pin/11"], "Local")
            await submit(await configure("disconnect"), {})
            self.assertNotIn("pin_sync", entry.data)
            self.assertNotIn("follow_pins", entry.options)
            self.assertEqual(entry.options["names"]["43/pin/11"], "Local")
        self.assertTrue(await entries.async_unload(entry.entry_id))

    def test_wrong_parent_never_receives_bluetooth_requests(self):
        from custom_components.switchbot_access import AccessHistory
        from custom_components.switchbot_access.history import HistoryError

        device = SimpleNamespace(_send_command=AsyncMock())
        for domain, model in [("switchbot", "keypad_vision"), ("other", "lock_ultra")]:
            parent = SimpleNamespace(
                state=config_entries.ConfigEntryState.LOADED,
                domain=domain,
                data={"sensor_type": model},
                runtime_data=SimpleNamespace(device=device),
            )
            instance = SimpleNamespace(
                hass=SimpleNamespace(
                    config_entries=SimpleNamespace(async_get_entry=lambda _: parent)
                ),
                entry=SimpleNamespace(data={"lock": "test"}),
            )
            with self.assertRaises(HistoryError):
                AccessHistory._sender(instance)
