"""Refresh without operating the lock."""

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError

from .sync import SyncError, apply_pins, observed_pins, pin_inventory

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            ReadHistory(entry.runtime_data),
            FindOlderIDs(entry.runtime_data),
            SyncPins(entry.runtime_data),
        ]
    )


class ReadHistory(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "read_history"

    def __init__(self, history):
        self.history = history
        self._attr_device_info = history.info
        self._attr_unique_id = f"{history.entry.unique_id}_read"

    async def async_press(self):
        await self.history.async_refresh()
        if self.history.error:
            raise HomeAssistantError(self.history.error)


class FindOlderIDs(ReadHistory):
    _attr_translation_key = "find_older_ids"

    def __init__(self, history):
        super().__init__(history)
        self._attr_unique_id = f"{history.entry.unique_id}_find_older_ids"

    async def async_press(self):
        self.history.find_older_ids()


class SyncPins(ReadHistory):
    """Only update explicitly approved PIN slots on request."""

    _attr_translation_key = "sync_pins"

    def __init__(self, history):
        super().__init__(history)
        self._attr_unique_id = f"{history.entry.unique_id}_sync_pins"

    async def async_press(self):
        history = self.history
        entry = history.entry
        auth = entry.data.get("pin_sync")
        links = entry.options.get("pin_links")
        if not auth or not auth.get("binding") or not links:
            raise HomeAssistantError(
                "Open Configure → Set up or change PIN sync and link each slot to a passcode entry."
            )
        before = entry.options
        try:
            _, labels = await pin_inventory(history, auth)
            if (
                entry.state is not ConfigEntryState.LOADED
                or entry.runtime_data is not history
                or entry.data.get("pin_sync") != auth
                or entry.options is not before
            ):
                raise SyncError("sync_failed")
            options = apply_pins(history, links, labels)
        except SyncError as err:
            history.pin_result = {"status": str(err)}
            history.async_update_listeners()
            raise HomeAssistantError(
                "PIN sync failed. Check History status and review the sync settings in Configure."
            ) from None
        matched = {key for key, api_id in links.items() if api_id in labels}
        history.pin_result = {
            "status": "ready",
            "matched": len(matched),
            "changed": sum(
                labels[links[k]] != before.get("names", {}).get(k) for k in matched
            ),
            "missing": len(links) - len(matched),
            "pending": len(observed_pins(history) - links.keys()),
        }
        if options != before:
            history.hass.config_entries.async_update_entry(entry, options=options)
        history.async_update_listeners()
