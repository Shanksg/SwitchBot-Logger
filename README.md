# SwitchBot Logger for Home Assistant

**SwitchBot Access History** reads a SwitchBot Lock Ultra’s event log over Bluetooth. See the last unlock, its method and recent door activity even after the door relocks. Once you name a keypad slot, Home Assistant shows its label on future unlocks without the SwitchBot app running.

This is an independent, experimental project. It reads local history and can optionally request PIN names from the SwitchBot public API. It has no lock controls. Use the history as a convenience display. A named credential cannot establish who entered, and a stale reading could be misleading. Keep this data out of access decisions and alarm controls.

| Feature | Local Bluetooth | Optional SwitchBot API |
| --- | --- | --- |
| Read lock history and identify keypad slots | Automatic after a lock state change | — |
| Name a face, fingerprint or PIN slot | Learn next unlock or enter a label | — |
| Refresh linked PIN names | — | On demand |
| Fetch face or fingerprint names from SwitchBot | Unavailable | Unavailable |

<!-- ha-marketplace:exclude-start -->

## Quick start

1. On Home Assistant Core 2026.12.0 or later, [set up your Lock Ultra](https://www.home-assistant.io/integrations/switchbot/#adding-encrypted-switchbot-devices) in the built-in **SwitchBot Bluetooth** integration. Check that its lock entity works.
2. [Install SwitchBot Access History](#install) through the Marketplace or from the latest release.
3. Go to **Settings → Devices & services → Add integration → SwitchBot Access History**. Choose the lock and wait for **History status** to show `ready`.
4. Check **Last unlock**. Use [Learn next unlock](#learn-next-unlock-locally) to name a face, fingerprint or PIN slot. You can also [add the dashboard card](#entities-and-dashboard).

<!-- ha-marketplace:exclude-end -->

## What you need

- **Home Assistant Core 2026.12.0 or later** with the built-in [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) and [SwitchBot Bluetooth](https://www.home-assistant.io/integrations/switchbot/) integrations. The test environment uses Core 2026.12.2 with PySwitchbot 3.8.4. Other combinations are unverified.
- **Lock Ultra** configured in SwitchBot Bluetooth with an enabled, working lock entity. Cloud or Matter alone cannot provide this connection. Other lock models, including Ultra Max, are outside the tested scope.
- **A local Bluetooth adapter or proxy that can make active connections** within range. Receiving advertisements alone is insufficient. For local discovery enable active scanning, or use SwitchBot account discovery if the scanner is passive. A proxy must also have a free connection slot.
- **Optional keypad** paired with the lock for keypad unlock methods. Development used Keypad Vision. No additional Home Assistant keypad entry is needed to read the lock history.
- **One custom integration** from this repo. Once the lock is set up, local history and labeling work without a Mac, hub, developer token or separate helper. Optional PIN sync requires internet access and a SwitchBot developer token and secret.

<!-- ha-marketplace:exclude-start -->

## Install

### Home Assistant Marketplace

[![Open SwitchBot Access History in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Shanksg&repository=SwitchBot-Logger&category=integration)

This project is available as a custom repository. Sign in as a Home Assistant administrator and use the badge above, or open **Settings → Marketplace → Add from link**. Connect GitHub if prompted, enter `Shanksg/SwitchBot-Logger`, select **Integration** and install. Restart if prompted, then follow [Setup](#setup).

Keep GitHub connected for updates to custom repositories. Check **Settings → Updates** for new releases. The Marketplace reads the integration folder directly from the repository. See [Marketplace help](https://www.home-assistant.io/integrations/marketplace/) for details.

### Manual installation

1. Open the [latest release](https://github.com/Shanksg/SwitchBot-Logger/releases/latest). Under **Assets**, download `switchbot-access-X.Y.Z.zip` and `SHA256SUMS` from that release.
2. In the download folder, run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. Confirm the ZIP passes before extracting it.
3. Copy the extracted `switchbot_access` folder, including `translations` and `brand`, into your Home Assistant configuration directory under `custom_components`. On Home Assistant OS, check that `/config/custom_components/switchbot_access/manifest.json` exists.
4. Restart Home Assistant and follow [Setup](#setup).

For manual upgrades, back up Home Assistant, replace the component folder, restart and refresh your browser. Keep the configuration entry to retain names. Use one installation method at a time. A Marketplace update can overwrite manually installed files.

<!-- ha-marketplace:exclude-end -->

## Setup

1. In **Settings → Devices & services**, set up Bluetooth. If needed, add **SwitchBot Bluetooth** and choose the lock. Complete the [encrypted device setup](https://www.home-assistant.io/integrations/switchbot/#adding-encrypted-switchbot-devices) there. OAuth, SwitchBot account login and manual key setup are handled by the built-in integration. Never enter these credentials in SwitchBot Access History.
2. Confirm that the built-in lock entity reflects a normal state change. Close the device view in the SwitchBot app. Disable any older custom readers for this lock because simultaneous readers can move the history cursor. Keep the built-in integration enabled.
3. Open **Settings → Devices & services → Add integration → SwitchBot Access History**. Choose the Lock Ultra. Repeat for each supported lock. Each lock keeps its own history and names.
4. On the new access device, wait for **History status** to show `ready`. After the next normal unlock, check the time and method against the lock’s log. Try **Read history** if needed. There is no need to operate the door for setup.

To uninstall, remove the Access History entry, then uninstall through the Marketplace or remove the manually installed component folder and restart. The built-in SwitchBot Bluetooth entry can stay in place.

## Entities and dashboard

<!-- ha-marketplace:exclude-start -->

![Dashboard preview with fictional fingerprint, PIN and face unlocks followed by automatic locking](examples/history-card.svg)

<!-- ha-marketplace:exclude-end -->

| Entity | Purpose |
| --- | --- |
| Last operation | Latest action and label, credential ID or method. The `recent` attribute holds up to 20 operations, newest first. |
| Last unlock | Latest completed unlock in the current window. Attributes include `timestamp`, `method`, `credential`, `person` and `needs_name`. |
| Last unlock method | Method such as `pin`, `fingerprint`, `face`, `nfc`, `palm_vein` or `manual`. |
| History status | Scan state and diagnostics including `last_success`, `error`, `record_count`, `scan_records`, `known_ids` and `unassigned_ids`. |
| Sync PIN names | Refresh approved PIN names from SwitchBot once. Requires setup under **Configure**. |
| Read history | Refresh up to 40 raw records, with a 45-second timeout. |
| Find older IDs | Read up to 250 raw records, newest first. The scan times out after three minutes of Bluetooth reading. Records can be days or weeks old. Use sparingly to conserve battery. |

To display the history, add a **Manual** dashboard card and paste [history-card.yaml](examples/history-card.yaml). Replace both example entity IDs with your **Last operation** and **History status** IDs. The card uses Home Assistant local time and shows the number of unnamed slots.

**Check freshness.** The card warns whenever **History status** differs from `ready`. It does not check the age of the last read. If an event seems missing, check the `last_success` attribute on **History status** and press **Read history**.

The integration reads at startup and about five seconds after a relevant lock state change. An inconclusive automatic read can retry once after 12 seconds. Operations that leave the lock state unchanged may wait until another refresh. Contact and configuration records are filtered out. The reader combines matching unlock and latch records within six seconds. An uncertain `unlock_report` does not advance Last unlock. Labels and event meanings depend on firmware.

## How names work

Home Assistant receives the keypad number, method and slot after a credential is used. For example, `43/face/0` means keypad 43 and face slot zero. A PIN slot is an index. The Bluetooth events contain no display names. The [Keypad Vision API](https://github.com/OpenWonderLabs/SwitchBotAPI/blob/main/devices/locks-security/keypad-vision.md) exposes a passcode list. We found no fingerprint or face labels there. Existing names survive an upgrade. No helper application, clipboard or background sync is required.

### Learn next unlock locally

1. Open **Settings → Devices & services → SwitchBot Access History → Configure** for this lock. Select **Learn next unlock**, choose face, fingerprint or PIN, and select a Home Assistant person or type a display name. This copies just the label. Never type your door code into Home Assistant.
2. When **Ready for one unlock** appears, you have **two minutes to unlock, check the history and confirm**. If you use the inside button to leave, wait for the door to lock again. Use the selected credential once at the keypad. Wait a few seconds, then submit in Home Assistant. If the event hasn't arrived yet, submit again within the same window without unlocking twice.
3. Check the detected ID, local time and name before confirming. A failed read, wrong method, ambiguous unlock or expired window leaves names unchanged. The integration never enrolls credentials or sends an unlock command.
4. The matched event and future uses of that slot carry the name. Repeat when adding or renaming a credential. Another person could use the keypad during learning, so check the event carefully.

If the lock and Home Assistant clocks disagree, the confirmation shows how far the lock time falls outside the learning window. Home Assistant still requires one matching unlock and a Bluetooth read within two minutes. For a time mismatch, the new record must appear ahead of the original record in history and carry a later lock timestamp. The integration keeps the original event time. Confirm only if the slot and method match your test.

### Optional on-demand PIN sync

**Upgrading from 0.4.x** — Saved labels remain in place. Review them and set up PIN sync once more to link slots explicitly. Older selections based on matching numbers cannot authorize a sync.

1. **Home Assistant must have seen at least one PIN slot in the lock history.** Look for an ID such as `43/pin/2` under **Configure**. If none appears, try **Find older IDs** or wait for the next normal PIN unlock and press **Read history**. Wait for **History status** to show `ready`. Sync requires one observed keypad number and a single Keypad Vision linked to this Lock Ultra in the SwitchBot inventory.
2. Open **Configure → Set up or change PIN sync**. The first time, enter the [SwitchBot developer token and secret](https://github.com/OpenWonderLabs/SwitchBotAPI#authentication). Later visits reuse the saved credentials. Home Assistant requests the passcode list from `https://api.switch-bot.com/v1.1/devices`. Verify the keypad and each Bluetooth slot using its last use or **Learn next unlock**. An API ID and a Bluetooth slot can have the same number and belong to different passcodes.
3. For each slot, select the verified SwitchBot passcode entry or leave **Skip**. Each entry can link to only one slot. Submitting replaces the set of links and saves the selected names and credentials. Skipping every slot cancels. Home Assistant stores the token and secret in its config entry, which may be readable in configuration files and backups. Treat these as full account API credentials. Never paste them into templates or issue reports.
4. Press **Sync PIN names** on the access device after a rename. Each press requests the list once and updates only approved slots for the same keypad and lock. There is no scheduled or startup cloud request. Check the `pin_sync` attribute on **History status** for the result. Reloading the integration or saving new sync settings clears that result. Missing or conflicting IDs keep their labels. To include a newly observed slot, repeat the selection in Configure.
5. New PIN labels apply to records later than the last use Home Assistant has seen for each slot. Use **Read history** before syncing if any recent events are missing. Use **Configure → Disconnect PIN sync** to remove the stored credentials and retain all names. Choose this before replacing or rotating credentials. Earlier backups may still contain the old keys.

### Edit or import labels

**Renaming a slot?** Use [Learn next unlock](#learn-next-unlock-locally) to apply the new label from the confirmed unlock onward. A manual edit clears the slot’s saved label history and can change the name shown on earlier events in the dashboard. It leaves the lock’s own log unchanged.

To edit manually, open **Configure**, select an ID and save a plain display name. Leave it blank to clear it. Use 1–60 characters with at least one letter and fewer than four digits. Never include PINs, passwords, links or markup.

Manual edits, learning and accepted imports stop PIN sync for the affected slot. **Clear labels before reusing slots.** A reassigned slot can otherwise show the previous label.

**Match names from app history** accepts previously saved `SWITCHBOT-LOGS/1` blocks in the Home Assistant time zone or plain dated rows like `2025-01-02 14:35 fingerprint Guest`. Run **Find older IDs** first. Use the correct door. Plain rows skip existing names. A versioned block needs the latest use of each slot and a unique event in the same minute with the same method. Review the suggestions before saving. Old events without evidence can remain unnamed.

## Troubleshooting and privacy

- **No lock offered** — check the model, built-in integration, enabled entity and whether this lock already has an entry. Reload Access History if you renamed the lock entity.
- **Timeout, refused read or incomplete scan** — check range and proxy connections, close competing app views and retry once. The last successful history can remain visible on failure. A partial long scan may still add observed IDs. Repeat the long scan successfully before matching names.
- **Missing names** — check time zones, the most recent use and the available history window. Run the long scan again after a reload if you need older matches. The count includes inactive and deleted slots. A newer uncertain unlock report can block an older name match until the next confirmed use. If history changes during review, refresh the log and start the import again.
- **Privacy** — users with entity access can see times, labels and slot IDs. Home Assistant stores the latest observed time per ID and saves labels and up to 250 matched event times and labels per renamed or imported ID in entry options. The recent list is excluded from Recorder, but other states, attributes, logs and backups may retain personal data. Protect access to Home Assistant and backups.
- **Reporting problems** — include Core and firmware versions, the status error and method. Remove names, timestamps, addresses, IDs, PINs, keys and account information. Never post raw logs, screenshots of access history, exports or diagnostics without reviewing and redacting them.

<!-- ha-marketplace:exclude-start -->

## Compatibility and testing

The automated tests use a temporary Home Assistant instance with simulated Bluetooth and SwitchBot API responses. On your own firmware, verify a normal unlock, automatic relock, history refresh and name persistence after reload.

The reader relies on PySwitchbot’s private `_send_command` interface. Core updates may require changes. Protocol references include the [SwitchBot Ledger notes](https://github.com/marl1w/switchbot-ledger-ha/blob/main/docs/protocol.md), [Lock Ultra samples](https://github.com/hacker-home-chile/ha-switchbot-lock-logs/issues/3) and [another Bluetooth decoder](https://github.com/KifKick/ha-switchbot-ble/blob/main/custom_components/ha_switchbot_ble/sbble/devices/locks/lock_history.py).

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, testing, privacy guidance, pull requests and the [release process](CONTRIBUTING.md#verification-and-releases). Maintained by [@Shanksg](https://github.com/Shanksg) under the [MIT License](LICENSE).

<!-- ha-marketplace:exclude-end -->
