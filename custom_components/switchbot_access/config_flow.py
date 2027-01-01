"""Select a core lock, then label observed keypad credentials locally."""

import time

import probatio  # Provided and pinned by Home Assistant Core.
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import DOMAIN, lock_entity
from .sync import (
    SyncError,
    apply_pins,
    observed_pins,
    pin_inventory,
    learn_event,
    update_names,
)
from .matching import (
    EXPORT_PREFIX,
    ZoneMismatch,
    import_events,
    local_minute,
    suggest_names,
    valid_label,
    safe_names,
)


class AccessFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        choices = {
            parent.entry_id: f"{parent.title} ({entity_id})"
            for parent in self.hass.config_entries.async_entries("switchbot")
            if parent.data.get("sensor_type") == "lock_ultra"
            and (entity_id := lock_entity(self.hass, parent.entry_id))
        }
        if not choices:
            return self.async_abort(reason="no_lock")
        if user_input is not None:
            lock = user_input["lock"]
            if lock not in choices:
                return self.async_abort(reason="no_lock")
            await self.async_set_unique_id(lock)
            self._abort_if_unique_id_configured()
            parent = self.hass.config_entries.async_get_entry(lock)
            return self.async_create_entry(
                title=f"{parent.title} access", data={"lock": lock}
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {probatio.Required("lock"): probatio.In(choices)}
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NamesFlow()


def match_snapshot(history, events):
    """Capture the full set of possible matches without retaining pasted names."""
    return (
        dict(history.seen),
        frozenset(
            (
                e["credential"],
                e["timestamp"],
                e["sequence"],
                e["record_type"],
                e["action"],
            )
            for e in events
            if e["credential"]
        ),
    )


def detach_pin(options, key):
    options.pop("follow_pins", None)
    if key in options.get("pin_links", {}):
        links = dict(options["pin_links"])
        del links[key]
        options["pin_links"] = links


def detach_sync(options, key):
    detach_pin(options, key)
    if key in options.get("since", {}):
        options["since"] = {k: t for k, t in options["since"].items() if k != key}


class NamesFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        names = safe_names(entry.options)
        seen = (
            entry.runtime_data.seen
            if entry.state is config_entries.ConfigEntryState.LOADED
            else {}
        )
        keys = set(entry.options.get("names", {})) | set(seen)
        if entry.state is not config_entries.ConfigEntryState.LOADED:
            return self.async_abort(reason="no_credentials")
        if user_input is not None:
            key = user_input["credential"]
            if key == "learn":
                return await self.async_step_learn()
            if key == "pins":
                if auth := entry.data.get("pin_sync"):
                    return await self.pin_preview(auth)
                return await self.async_step_pins()
            if key == "disconnect" and entry.data.get("pin_sync"):
                return await self.async_step_disconnect()
            if key == "match":
                return await self.async_step_match()
            if key not in keys:
                return self.async_abort(reason="no_credentials")
            self.credential = key
            return await self.async_step_manual()

        # Pass row labels in the form so even a cached frontend translation
        # bundle can display the full list of IDs without a navigation menu.
        choices = [
            {"value": "learn", "label": "Learn next unlock"},
            {"value": "pins", "label": "Set up or change PIN sync"},
        ]
        if entry.data.get("pin_sync"):
            choices.append({"value": "disconnect", "label": "Disconnect PIN sync"})
        for key in sorted(keys, key=lambda k: (seen.get(k, ""), k), reverse=True):
            when = local_minute(seen[key]) if key in seen else "No recent use"
            label = f"{key} · {names.get(key, 'Unassigned')} · {when}"
            choices.append({"value": key, "label": label})
        choices.append({"value": "match", "label": "Match names from app history"})
        return self.async_show_form(
            step_id="init",
            description_placeholders={"count": str(len(keys))},
            data_schema=probatio.Schema(
                {
                    probatio.Required("credential"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.LIST,
                            sort=False,
                        )
                    )
                }
            ),
        )

    async def async_step_learn(self, user_input=None):
        errors = {}
        if self.config_entry.state is not config_entries.ConfigEntryState.LOADED:
            return self.async_abort(reason="learn_failed")
        if user_input is not None:
            name = user_input["name"].strip()
            if not valid_label(name):
                errors["base"] = "invalid_name"
            else:
                history = self.config_entry.runtime_data
                if history.scanning:
                    return self.async_abort(reason="scanning")
                await history.async_refresh()
                if history.error or history.scanning:
                    return self.async_abort(reason="learn_failed")
                self.method = user_input["method"]
                self.name = name
                self.anchor = history.data[0] if history.data else None
                self.started = int(time.time())
                self.deadline = time.monotonic() + 120
                self.original = dict(self.config_entry.options.get("names", {}))
                return await self.async_step_detect()
        suggestions = set(safe_names(self.config_entry.options).values())
        suggestions.update(
            state.name
            for state in self.hass.states.async_all("person")
            if valid_label(state.name)
        )
        return self.async_show_form(
            step_id="learn",
            errors=errors,
            data_schema=probatio.Schema(
                {
                    probatio.Required("method"): probatio.In(
                        {"face": "Face", "fingerprint": "Fingerprint", "pin": "PIN"}
                    ),
                    probatio.Required("name"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=sorted(suggestions),
                            custom_value=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                    if suggestions
                    else probatio.All(str, probatio.Length(max=60)),
                }
            ),
        )

    async def async_step_detect(self, user_input=None):
        errors = {}
        if user_input is not None:
            if time.monotonic() > self.deadline:
                return self.async_abort(reason="learn_expired")
            entry = self.config_entry
            if (
                entry.state is not config_entries.ConfigEntryState.LOADED
                or entry.runtime_data.scanning
            ):
                return self.async_abort(reason="learn_failed")
            history = entry.runtime_data
            await history.async_refresh()
            if time.monotonic() > self.deadline:
                return self.async_abort(reason="learn_expired")
            if history.error or history.scanning:
                return self.async_abort(reason="learn_failed")
            try:
                event = learn_event(
                    history.data,
                    self.anchor,
                    self.method,
                    self.started,
                    min(int(time.time()), self.started + 120),
                )
            except SyncError as err:
                if str(err) == "learn_clock":
                    return await self.async_step_clock_retry()
                return self.async_abort(reason=str(err))
            if event:
                if history.seen.get(event["credential"]) != event["timestamp"]:
                    return await self.async_step_clock_retry()
                self.learned = event
                self.snapshot = match_snapshot(history, history.events)
                return await self.async_step_confirm_learn()
            errors["base"] = "learn_wait"
        return self.async_show_form(
            step_id="detect",
            errors=errors,
            description_placeholders={"method": self.method},
            data_schema=probatio.Schema({}),
        )

    async def async_step_clock_retry(self, user_input=None):
        """Provide a readable restart action even with cached translations."""
        if user_input is not None:
            return await self.async_step_learn()
        return self.async_show_form(
            step_id="clock_retry",
            data_schema=probatio.Schema(
                {
                    probatio.Required("retry"): probatio.In(
                        {
                            "restart": "Could not verify the lock time. No name saved. Restart learning."
                        }
                    )
                }
            ),
        )

    async def async_step_confirm_learn(self, user_input=None):
        entry = self.config_entry
        key = self.learned["credential"]
        stamp = self.learned["timestamp"]
        if user_input is not None:
            if user_input["confirm"] != "yes":
                return self.async_abort(reason="cancelled")
            if time.monotonic() > self.deadline:
                return self.async_abort(reason="learn_expired")
            if entry.state is not config_entries.ConfigEntryState.LOADED:
                return self.async_abort(reason="learn_failed")
            history = entry.runtime_data
            if (
                history.error
                or history.scanning
                or history.seen.get(key) != stamp
                or self.snapshot != match_snapshot(history, history.events)
                or self.original.get(key) != entry.options.get("names", {}).get(key)
            ):
                return self.async_abort(reason="learn_ambiguous")
            options = update_names(
                entry.options,
                {key: (self.name, stamp)},
                history.events + history.scan_events,
            )
            detach_pin(options, key)
            return self.async_create_entry(title="", data=options)
        previous = safe_names(entry.options).get(key, "Unassigned")
        label = f"{key} · {local_minute(stamp)} · {previous} → {self.name}"
        if offset := self.learned.get("outside_window"):
            direction = "before" if offset < 0 else "after"
            label = f"Lock time {abs(offset)}s {direction} the HA window · {label}"
        return self.async_show_form(
            step_id="confirm_learn",
            data_schema=probatio.Schema(
                {
                    probatio.Required("confirm"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {"value": "yes", "label": label},
                                {"value": "no", "label": "Cancel without saving"},
                            ],
                            sort=False,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_pins(self, user_input=None):
        if user_input is not None:
            return await self.pin_preview(
                {k: user_input[k].strip() for k in ("token", "secret")}
            )
        password = selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        )
        return self.async_show_form(
            step_id="pins",
            data_schema=probatio.Schema(
                {
                    probatio.Required("token"): password,
                    probatio.Required("secret"): password,
                }
            ),
        )

    async def pin_preview(self, auth):
        entry = self.config_entry
        if entry.state is not config_entries.ConfigEntryState.LOADED:
            return self.async_abort(reason="sync_failed")
        history = entry.runtime_data
        self.original = dict(entry.options.get("names", {}))
        self.original_auth = entry.data.get("pin_sync")
        self.original_links = dict(entry.options.get("pin_links", {}))
        try:
            binding, self.api_labels = await pin_inventory(history, auth)
        except SyncError as err:
            return self.async_abort(reason=str(err))
        self.deadline = time.monotonic() + 300
        self.auth = {**auth, "binding": binding}
        self.pin_fields = {
            f"slot_{key.split('/')[-1]}": key for key in sorted(observed_pins(history))
        }
        return await self.async_step_follow()

    async def async_step_follow(self, user_input=None):
        entry = self.config_entry
        if (
            entry.state is not config_entries.ConfigEntryState.LOADED
            or time.monotonic() > self.deadline
            or entry.runtime_data.scanning
            or self.original != entry.options.get("names", {})
            or self.original_links != entry.options.get("pin_links", {})
            or self.original_auth != entry.data.get("pin_sync")
            or {key.split("/")[0] for key in entry.runtime_data.seen}
            != {self.auth["binding"]["prefix"]}
            or set(self.pin_fields.values()) != observed_pins(entry.runtime_data)
        ):
            return self.async_abort(reason="history_changed")
        errors = {}
        if user_input is not None:
            links = {
                key: user_input[field]
                for field, key in self.pin_fields.items()
                if user_input.get(field, "skip") != "skip"
            }
            if not links or not set(links.values()) <= self.api_labels.keys():
                return self.async_abort(reason="cancelled")
            if len(set(links.values())) != len(links):
                errors["base"] = "duplicate_pin"
            else:
                options = apply_pins(entry.runtime_data, links, self.api_labels)
                entry.runtime_data.pin_result = None
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, "pin_sync": self.auth}
                )
                return self.async_create_entry(title="", data=options)
        names = safe_names(entry.options)
        schema = {}
        for field, key in self.pin_fields.items():
            current = names.get(key, "Unassigned")
            previous = self.original_links.get(key)
            default = previous if previous in self.api_labels else "skip"
            slot = f"{key} · {current} · {local_minute(entry.runtime_data.seen[key])}"
            choices = [{"value": "skip", "label": f"{slot} · Skip"}]
            choices.extend(
                {"value": api_id, "label": f"{key} → {label} (API ID {api_id})"}
                for api_id, label in self.api_labels.items()
            )
            schema[probatio.Required(field, default=default)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=choices,
                    sort=False,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )
        return self.async_show_form(
            step_id="follow",
            errors=errors,
            description_placeholders={"pad": self.auth["binding"]["pad"][-4:]},
            data_schema=probatio.Schema(schema),
        )

    async def async_step_disconnect(self, user_input=None):
        if user_input is not None:
            entry = self.config_entry
            data = dict(entry.data)
            data.pop("pin_sync", None)
            self.hass.config_entries.async_update_entry(entry, data=data)
            options = dict(entry.options)
            options.pop("follow_pins", None)
            options.pop("pin_links", None)
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="disconnect", data_schema=probatio.Schema({})
        )

    async def async_step_manual(self, user_input=None):
        names = dict(self.config_entry.options.get("names", {}))
        key = self.credential
        errors = {}
        if user_input is not None:
            name = user_input.get("name", "").strip()
            if name and not valid_label(name):
                errors["base"] = "invalid_name"
        if user_input is not None and not errors:
            if name:
                names[key] = name
            else:
                names.pop(key, None)
            options = dict(self.config_entry.options)
            detach_sync(options, key)
            if "imported" in options:
                evidence = dict(options["imported"])
                evidence.pop(key, None)
                options["imported"] = evidence
            return self.async_create_entry(title="", data={**options, "names": names})
        return self.async_show_form(
            step_id="manual",
            errors=errors,
            description_placeholders={"credential": key},
            data_schema=probatio.Schema(
                {
                    probatio.Optional(
                        "name",
                        description={
                            "suggested_value": safe_names(
                                self.config_entry.options
                            ).get(key, "")
                        },
                    ): probatio.All(str, probatio.Length(max=60))
                }
            ),
        )

    async def async_step_match(self, user_input=None):
        entry = self.config_entry
        if entry.state is not config_entries.ConfigEntryState.LOADED:
            return self.async_abort(reason="no_credentials")
        errors = {}
        if user_input is not None:
            history = entry.runtime_data
            if history.scanning:
                return self.async_abort(reason="scanning")
            if history.error or history.scan_error:
                return self.async_abort(reason="history_changed")
            try:
                if len(user_input["rows"]) > 50000:
                    raise ValueError("Too many rows")
                rows = user_input["rows"].strip()
                events = history.events + history.scan_events
                self.snapshot = match_snapshot(history, events)
                self.evidence = {}
                self.original = dict(entry.options.get("names", {}))
                if rows.startswith(EXPORT_PREFIX):
                    self.evidence, self.skipped = import_events(
                        rows, events, history.seen
                    )
                    self.proposals = {
                        key: values[max(values)]
                        for key, values in self.evidence.items()
                        if values[max(values)] != self.original.get(key)
                    }
                    if not self.proposals and self.evidence:
                        return self.async_abort(reason="unchanged")
                else:
                    self.proposals, self.skipped = suggest_names(
                        rows, events, self.original
                    )
            except ZoneMismatch:
                errors["base"] = "invalid_zone"
            except ValueError:
                errors["base"] = "invalid_rows"
            else:
                if self.proposals:
                    return await self.async_step_review()
                errors["base"] = "no_matches"
        return self.async_show_form(
            step_id="match",
            errors=errors,
            data_schema=probatio.Schema(
                {
                    probatio.Required("rows"): selector.TextSelector(
                        selector.TextSelectorConfig(multiline=True)
                    )
                }
            ),
        )

    async def async_step_review(self, user_input=None):
        if user_input is not None:
            if self.config_entry.state is not config_entries.ConfigEntryState.LOADED:
                return self.async_abort(reason="history_changed")
            history = self.config_entry.runtime_data
            if (
                history.scanning
                or history.scan_error
                or history.error
                or match_snapshot(history, history.events + history.scan_events)
                != self.snapshot
            ):
                return self.async_abort(reason="history_changed")
            options = dict(self.config_entry.options)
            names = dict(options.get("names", {}))
            imported = dict(options.get("imported", {}))
            for key in user_input["apply"]:
                if key not in self.proposals or names.get(key) != self.original.get(
                    key
                ):
                    continue
                if key in self.evidence:
                    values = self.evidence[key]
                    if history.seen.get(key) != max(values):
                        return self.async_abort(reason="history_changed")
                    # Preserve exact earlier evidence through later resyncs.
                    prior = {**values, **imported.get(key, {})}
                    prior[max(values)] = self.proposals[key]
                    imported[key] = {t: prior[t] for t in sorted(prior)[-250:]}
                detach_sync(options, key)
                names[key] = self.proposals[key]
            if imported:
                options["imported"] = imported
            return self.async_create_entry(title="", data={**options, "names": names})
        options = []
        for key, label in self.proposals.items():
            previous = safe_names(self.config_entry.options).get(key)
            change = f"{previous} → {label}" if previous else label
            options.append({"value": key, "label": f"{key} · {change}"})
        return self.async_show_form(
            step_id="review",
            description_placeholders={"skipped": str(self.skipped)},
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "apply",
                        default=[k for k in self.proposals if k not in self.original],
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )
