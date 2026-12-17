"""Refresh without operating the lock."""

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [ReadHistory(entry.runtime_data), FindOlderIDs(entry.runtime_data)]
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
