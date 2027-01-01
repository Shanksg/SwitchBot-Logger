# SwitchBot Logger for Home Assistant

**SwitchBot Access History** reads a SwitchBot Lock Ultra’s event log over Bluetooth. View the last unlock, its method and recent door activity even after the lock relocks. The integration can label a known keypad slot on later unlocks without the SwitchBot app running.

This is an independent, experimental project. It reads local history and can optionally request PIN names from the SwitchBot public API. It has no lock controls. Use the history as a convenience display. A named credential cannot establish who entered, and a stale reading could be misleading. Keep this data out of access decisions and alarm controls.

## What you need

- **Home Assistant Core 2026.12.0 or later** with the built-in [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) and [SwitchBot Bluetooth](https://www.home-assistant.io/integrations/switchbot/) integrations. The test environment uses Core 2026.12.2 with PySwitchbot 3.8.4. Other combinations are unverified.
- **Lock Ultra** configured in SwitchBot Bluetooth with an enabled, working lock entity. Cloud or Matter alone cannot provide this connection. Other lock models, including Ultra Max, are outside the tested scope.
- **A local Bluetooth adapter or proxy that can make active connections** within range. Receiving advertisements alone is insufficient. For local discovery enable active scanning, or use SwitchBot account discovery if the scanner is passive. A proxy must also have a free connection slot.
- **Optional keypad** paired with the lock for keypad unlock methods. Development used Keypad Vision. No additional Home Assistant keypad entry is needed to read the lock history.
- **One custom integration** from this repo. No additional custom probe, Python package, developer token, SwitchBot hub or Mac is required for ordinary use. Only the optional PIN sync needs a SwitchBot developer token, secret and internet access.

<!-- ha-marketplace:exclude-start -->

## Install

### Home Assistant Marketplace

[![Open SwitchBot Access History in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Shanksg&repository=SwitchBot-Logger&category=integration)

The link works once the repository is public. To install before catalog listing, sign in as a Home Assistant administrator and open **Settings → Marketplace → Add from link**. Connect GitHub if prompted, enter `Shanksg/SwitchBot-Logger`, select **Integration** and install. Restart if prompted, then follow **Setup** below.

Keep GitHub connected for updates to custom repositories. Check **Settings → Updates** for new releases. The Marketplace reads the integration folder directly from the repository. See [Marketplace help](https://www.home-assistant.io/integrations/marketplace/) for details.

### Manual installation and private testing

Download the **install** artifact from a successful [Actions run](https://github.com/Shanksg/SwitchBot-Logger/actions) or use a [published release](https://github.com/Shanksg/SwitchBot-Logger/releases). Unpack the artifact if applicable, then verify and extract the inner `switchbot-access-X.Y.Z.zip`. Copy only `custom_components/switchbot_access` into your configuration directory under `custom_components`. On HA OS, check that `/config/custom_components/switchbot_access/manifest.json` exists. Keep the translations and brand folders. Restart Home Assistant.

For manual upgrades, back up Home Assistant, replace the component folder, restart and refresh your browser. Keep the configuration entry to retain names. Use one installation method at a time. A Marketplace update can overwrite manually installed files.

<!-- ha-marketplace:exclude-end -->

## Setup

1. In **Settings → Devices & services**, set up Bluetooth. If needed, add **SwitchBot Bluetooth** and choose the lock. Complete the [encrypted device setup](https://www.home-assistant.io/integrations/switchbot/#adding-encrypted-switchbot-devices) there. OAuth, SwitchBot account login and manual key setup are handled by the built-in integration. Never enter these credentials in SwitchBot Access History.
2. Confirm that the built-in lock entity reflects a normal state change. Close the device view in the SwitchBot app. Disable any older custom readers for this lock because simultaneous readers can move the history cursor. Keep the built-in integration enabled.
3. Open **Settings → Devices & services → Add integration → SwitchBot Access History**. Choose the Lock Ultra. Repeat for each supported lock. Each lock keeps its own history and names.
4. On the new access device, wait for **History status** to show `ready`. After the next normal unlock, check the time and method against the lock’s log. Try **Read history** if needed. There is no need to operate the door for setup.

To uninstall, remove the Access History entry, then uninstall through the Marketplace or remove the manually installed component folder and restart. The built-in SwitchBot Bluetooth entry can stay in place.

## Entities and dashboard

| Entity | Purpose |
| --- | --- |
| Last operation | Latest action and label, credential ID or method. The `recent` attribute holds up to 20 operations, newest first. |
| Last unlock | Latest completed unlock in the current window. Attributes include `timestamp`, `method`, `credential`, `person` and `needs_name`. |
| Last unlock method | Method such as `pin`, `fingerprint`, `face`, `nfc`, `palm_vein` or `manual`. |
| History status | Scan state and diagnostics including `error`, `record_count`, `scan_records`, `known_ids` and `unassigned_ids`. |
| Sync PIN names | Refresh approved PIN names from SwitchBot once. Requires setup under **Configure**. |
| Read history | Refresh up to 40 raw records, with a 45-second timeout. |
| Find older IDs | Read up to 250 raw records, newest first. The scan times out after three minutes of Bluetooth reading. Records can be days or weeks old. Use sparingly to conserve battery. |

To display the history, add a **Manual** dashboard card and paste [history-card.yaml](examples/history-card.yaml). Replace both example entity IDs with your Last operation and History status IDs. The card uses Home Assistant local time and flags stale data and unnamed slots.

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

1. Use **Find older IDs** if needed and wait for **History status** to show `ready`. Sync supports a single observed keypad number and a single Keypad Vision linked to this Lock Ultra in the public inventory.
2. Under **Configure → Set up or change PIN sync**, enter the [SwitchBot developer token and secret](https://github.com/OpenWonderLabs/SwitchBotAPI#authentication). Home Assistant makes a signed read of `https://api.switch-bot.com/v1.1/devices` to list the available passcode entries. Verify the keypad and each Bluetooth slot using its last use or **Learn next unlock**. An API ID and a Bluetooth slot can have the same number and belong to different passcodes.
3. For each slot, select the verified SwitchBot passcode entry or leave **Skip**. Each entry can link to only one slot. Submitting replaces the set of links and saves the selected names and credentials. Skipping every slot cancels. Home Assistant stores the token and secret in its config entry, which may be readable in configuration files and backups. Treat these as full account API credentials. Never paste them into templates or issue reports.
4. Press **Sync PIN names** on the access device after a rename. Each press requests the list once and updates only approved slots for the same keypad and lock. There is no scheduled or startup cloud request. The `pin_sync` attribute on **History status** shows the last button result since restart. Missing or conflicting IDs keep their labels. To include a newly observed slot, repeat the selection in Configure.
5. New PIN labels apply to records later than the last use Home Assistant has seen for each slot. Use **Read history** before syncing if any recent events are missing. Use **Configure → Disconnect PIN sync** to remove the stored credentials and retain all names. Choose this before replacing or rotating credentials. Earlier backups may still contain the old keys.

### Edit or import labels

Under **Configure**, select an ID and save a plain display name. Leave it blank to clear it. Manual edits reset the slot's imported history. Manual edits, learning and accepted imports stop PIN sync for the affected slot. **Clear labels before reusing slots.** A slot can be reassigned and a label cannot prove identity. Use labels of 1–60 characters with at least one letter and fewer than four digits. Never include PINs, passwords, links or markup.

**Match names from app history** still accepts previously saved `SWITCHBOT-LOGS/1` blocks in the Home Assistant time zone or plain dated rows like `2025-01-02 14:35 fingerprint Guest`. Run **Find older IDs** first. Use the correct door. Plain rows skip existing names. A versioned block needs the latest use of each slot and a unique event in the same minute with the same method. Review the suggestions before saving. Old events without evidence can remain unnamed.

## Troubleshooting and privacy

- **No lock offered** — check the model, built-in integration, enabled entity and whether this lock already has an entry. Reload Access History if you renamed the lock entity.
- **Timeout, refused read or incomplete scan** — check range and proxy connections, close competing app views and retry once. The last successful history can remain visible on failure. A partial long scan may still add observed IDs. Repeat the long scan successfully before matching names.
- **Missing names** — check time zones, the most recent use and the available history window. Run the long scan again after a reload if you need older matches. The count includes inactive and deleted slots. A newer uncertain unlock report can block an older name match until the next confirmed use. If history changes during review, refresh the log and start the import again.
- **Privacy** — users with entity access can see times, labels and slot IDs. Home Assistant stores the latest observed time per ID and saves labels and up to 250 matched event times and labels per renamed or imported ID in entry options. The recent list is excluded from Recorder, but other states, attributes, logs and backups may retain personal data. Protect access to Home Assistant and backups.
- **Reporting problems** — include Core and firmware versions, the status error and method. Remove names, timestamps, addresses, IDs, PINs, keys and account information. Never post raw logs, screenshots of access history, exports or diagnostics without reviewing and redacting them.

<!-- ha-marketplace:exclude-start -->

## Verification and releases

[GitHub Actions](https://github.com/Shanksg/SwitchBot-Logger/actions) runs Hassfest, a redacted Gitleaks scan of fetched Git history, linting, tests and a Linux ZIP build. Public repositories also run the full Marketplace validation action. After making the repo public, run **Actions → Verify and prepare release → Run workflow** on main. Both validators must pass before preparing a release.

For a manual install, download `switchbot-access-X.Y.Z.zip` and `SHA256SUMS` from the same [release](https://github.com/Shanksg/SwitchBot-Logger/releases). Run `shasum -a 256 -c SHA256SUMS` in the download folder before extracting. The install archive contains only the integration.

For maintainers, the entity IDs, state meanings, supported attributes and import format are the compatibility surface. While the project is at 0.x, use a patch increment for fixes and a minor increment for new features or breaking changes. Document breaking changes. From 1.0.0 onward, use major for incompatible changes, minor for compatible features and patch for compatible fixes.

1. For the next version, run `python -m scripts.version bump patch --note "Describe the change for users."` from the repository root. Choose `patch`, `minor` or `major`. Repeat `--note` for additional changes. Put upgrade instructions first. This updates the manifest and [changelog](CHANGELOG.md) together. Review both files in a PR.
2. Preview the release text with `python -m scripts.version notes`. Build locally with `python scripts/package_release.py`. Verify the ZIP and checksum, then test on a physical lock before publishing.
3. After merging, create and push an annotated tag `vX.Y.Z` matching the manifest on the reviewed main commit. Protect version tags in GitHub. Never move an existing release tag.
4. On a public repository, a matching tag triggers a **draft** GitHub release after CI checks the tag, main ancestry and checksum. Review the attached ZIP, SHA-256 checksum, changelog entry and generated notes. Only **Publish release** makes the release available. Merging alone creates no release.
5. To request a [catalog listing](https://contributors.home-assistant.io/marketplace/guides/catalog/), submit the repository to `hacs/default` after publishing a stable release. Include the release and both successful validation runs.

## Testing and limitations

With Python 3.14 in a fresh virtual environment, run the following from the repository root. The pinned packages are for development only. [Home Assistant Core 2026.12.0](https://github.com/home-assistant/core/blob/2026.12.0/pyproject.toml) and the tested 2026.12.2 both supply `probatio==0.13.0` for form schemas. The integration uses Core's version directly.

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

The suite uses synthetic events and a temporary Home Assistant instance with a simulated Bluetooth transport. Cloud tests use simulated inventory responses. Before deploying, verify a normal unlock, automatic relock, history refresh and name persistence after reload on your own firmware.

The reader relies on PySwitchbot’s private `_send_command` interface. Core updates may require changes. Protocol references include the [SwitchBot Ledger notes](https://github.com/marl1w/switchbot-ledger-ha/blob/main/docs/protocol.md), [Lock Ultra samples](https://github.com/hacker-home-chile/ha-switchbot-lock-logs/issues/3) and [another Bluetooth decoder](https://github.com/KifKick/ha-switchbot-ble/blob/main/custom_components/ha_switchbot_ble/sbble/devices/locks/lock_history.py).

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, testing, privacy guidance and pull requests. Maintained by [@Shanksg](https://github.com/Shanksg) under the [MIT License](LICENSE).

<!-- ha-marketplace:exclude-end -->
