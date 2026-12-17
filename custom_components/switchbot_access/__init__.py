"""Local operation history for an existing SwitchBot Bluetooth Lock Ultra."""

import asyncio
import logging
from datetime import UTC, datetime

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .matching import labeled_events
from .history import HistoryError, operations, read_history

DOMAIN = "switchbot_access"
PLATFORMS = (Platform.SENSOR, Platform.BUTTON)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)


def credential_store(hass, entry):
    return Store(
        hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True, atomic_writes=True
    )


def lock_entity(hass, entry_id):
    """Resolve the actual lock, including user-renamed entities."""
    return next(
        (
            entity.entity_id
            for entity in er.async_entries_for_config_entry(
                er.async_get(hass), entry_id
            )
            if entity.domain == "lock" and not entity.disabled
        ),
        None,
    )


class AccessHistory(DataUpdateCoordinator[list[bytes]]):
    """Serialize history scans and keep the last complete response on failure."""

    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry)
        self.entry = entry
        self.info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer="SwitchBot",
            model="Lock Ultra history",
        )
        self.error = None
        self.last_read = None
        self.cancel_timer = None
        self.store = credential_store(hass, entry)
        self.seen: dict[str, str] = {}
        self.read_lock = asyncio.Lock()
        self.pin_result = None
        self.scan_task = None
        self.scanning = False
        self.scan_records = 0
        self.scan_error = None
        self.scan_events = []

    @property
    def events(self):
        return labeled_events(
            operations(self.data_or_none or [], {}), self.entry.options
        )

    async def remember(self, records):
        """Keep just the most recent timestamp per credential across scans."""
        updated = self.seen.copy()
        for event in operations(records, {}):
            key = event["credential"]
            if key and event["timestamp"] > updated.get(key, ""):
                updated[key] = event["timestamp"]
        if updated != self.seen:
            await self.store.async_save(updated)
            self.seen = updated

    def _sender(self):
        parent = self.hass.config_entries.async_get_entry(self.entry.data["lock"])
        if parent is None or parent.state is not ConfigEntryState.LOADED:
            raise HistoryError("SwitchBot Bluetooth is offline")
        if (
            parent.domain != "switchbot"
            or parent.data.get("sensor_type") != "lock_ultra"
        ):
            raise HistoryError("Expected a SwitchBot Bluetooth Lock Ultra")
        send = getattr(
            getattr(parent.runtime_data, "device", None), "_send_command", None
        )
        if not callable(send):
            raise HistoryError("Unsupported PySwitchbot version")
        return send

    @callback
    def find_older_ids(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_records = 0
        self.scan_error = None
        self.async_update_listeners()
        self.scan_task = self.entry.async_create_background_task(
            self.hass, self._find_older_ids(), "Find older SwitchBot credentials"
        )

    async def _find_older_ids(self):
        rows = []

        def progress(record):
            rows.append(record)
            self.scan_records = len(rows)
            if len(rows) % 25 == 0:
                self.async_update_listeners()

        try:
            async with self.read_lock:
                try:
                    async with asyncio.timeout(180):
                        recent = await read_history(
                            self._sender(),
                            [],
                            on_record=progress,
                        )
                except HistoryError as err:
                    self.scan_error = str(err)
                except TimeoutError:
                    self.scan_error = "Older history scan timed out"
                except Exception as err:
                    self.scan_error = f"Bluetooth scan failed ({type(err).__name__})"
                # Save even a partial set of validated IDs. A failed scan must
                # never replace the normal dashboard history with partial data.
                self.scan_events = [] if self.scan_error else operations(rows, {})
                await self.remember(rows)
                if not self.scan_error:
                    self.last_read = datetime.now(UTC).isoformat()
                    self.error = None
                    self.async_set_updated_data(recent)
        except Exception as err:
            self.scan_error = f"Credential scan failed ({type(err).__name__})"
        finally:
            self.scanning = False
            self.async_update_listeners()

    async def _async_update_data(self):
        async with self.read_lock:
            return await self._read_recent()

    async def _read_recent(self):
        cached = self.data_or_none or []
        try:
            async with asyncio.timeout(45):
                records = await read_history(self._sender(), cached)
            await self.remember(records)
        except HistoryError as err:
            self.error = str(err)
        except TimeoutError:
            self.error = "Bluetooth read timed out"
        except Exception as err:
            # BLE exceptions may include sensitive data. Report only the class.
            self.error = f"Bluetooth read failed ({type(err).__name__})"
        else:
            self.last_read = datetime.now(UTC).isoformat()
            self.error = None
            return records
        _LOGGER.warning("Unable to update lock history: %s", self.error)
        return cached

    @callback
    def cancel_pending(self):
        if self.cancel_timer:
            self.cancel_timer()
            self.cancel_timer = None

    @callback
    def schedule(self, delay, retry=True):
        self.cancel_pending()

        @callback
        def run(_now):
            self.cancel_timer = None
            self.entry.async_create_background_task(
                self.hass, self.scan(retry), "Read SwitchBot history"
            )

        self.cancel_timer = async_call_later(self.hass, delay, run)

    async def scan(self, retry):
        previous = self.data_or_none
        await self.async_refresh()
        if (
            retry
            and self.cancel_timer is None
            and (
                self.error
                or previous == self.data
                or (self.events and self.events[0]["action"] == "unlock_report")
            )
        ):
            # Some locks store their operation a few seconds after reporting state.
            self.schedule(12, False)

    @callback
    def state_changed(self, event):
        before, after = event.data["old_state"], event.data["new_state"]
        if (
            after
            and after.state in ("locked", "unlocked", "open", "jammed")
            and (not before or before.state != after.state)
        ):
            self.schedule(5)

    @callback
    def start(self, hass):
        self.schedule(1)


async def _redisplay(hass, entry):
    entry.runtime_data.async_update_listeners()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    parent = hass.config_entries.async_get_entry(entry.data["lock"])
    if (
        not parent
        or parent.state is not ConfigEntryState.LOADED
        or not (entity_id := lock_entity(hass, parent.entry_id))
    ):
        raise ConfigEntryNotReady("Waiting for the SwitchBot Bluetooth lock")
    history = entry.runtime_data = AccessHistory(hass, entry)
    history.seen = await history.store.async_load() or {}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_redisplay))
    entry.async_on_unload(history.cancel_pending)
    entry.async_on_unload(
        async_track_state_change_event(hass, entity_id, history.state_changed)
    )
    entry.async_on_unload(async_at_started(hass, history.start))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await credential_store(hass, entry).async_remove()
