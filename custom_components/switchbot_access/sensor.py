"""Last operation and last unlock with bounded dashboard history."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .matching import safe_names

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            AccessSensor(entry.runtime_data, key)
            for key in (
                "last_operation",
                "last_unlock",
                "last_unlock_method",
                "history_status",
            )
        ]
    )


class AccessSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"recent"})

    def __init__(self, history, key):
        super().__init__(history)
        self._attr_device_info = history.info
        self._attr_unique_id = f"{history.entry.unique_id}_{key}"
        self._attr_translation_key = key
        self.key = key
        if key == "history_status":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    def latest(self, events):
        if self.key in ("last_unlock", "last_unlock_method"):
            return next(
                (event for event in events if event["action"] == "unlock"), None
            )
        return events[0] if events else None

    @property
    def native_value(self):
        if self.key == "history_status":
            if self.coordinator.scanning:
                return "scanning"
            if self.coordinator.scan_error:
                return "scan_incomplete"
            if self.coordinator.error:
                return "error"
            return "ready" if self.coordinator.last_read else "waiting"
        event = self.latest(self.coordinator.events)
        if not event:
            return None
        if self.key == "last_unlock_method":
            return event["method"]
        who = event["person"] or event["credential"] or event["method"]
        if self.key == "last_unlock":
            return who
        detail = f"{who} ({event['method']})" if event["person"] else who
        return f"{event['action']} · {detail}"

    @property
    def extra_state_attributes(self):
        if self.key == "last_unlock_method":
            return {}

        if self.key == "history_status":
            return {
                "pin_sync": self.coordinator.pin_result
                if self.coordinator.entry.data.get("pin_sync")
                else None,
                "last_success": self.coordinator.last_read,
                "error": self.coordinator.error or self.coordinator.scan_error,
                "scan_records": self.coordinator.scan_records,
                "known_ids": len(self.coordinator.seen),
                "unassigned_ids": len(
                    self.coordinator.seen.keys()
                    - safe_names(self.coordinator.entry.options).keys()
                ),
                "record_count": len(self.coordinator.data_or_none or []),
            }
        events = self.coordinator.events
        event = self.latest(events)
        attrs = dict(event or {})
        if self.key == "last_unlock":
            attrs["needs_name"] = bool(
                event
                and event["credential"]
                and event["credential"]
                not in safe_names(self.coordinator.entry.options)
            )
        if self.key == "last_operation":
            attrs["recent"] = events[:20]
        return attrs
