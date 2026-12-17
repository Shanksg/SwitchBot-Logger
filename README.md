# SwitchBot Logger for Home Assistant

**SwitchBot Access History** reads a SwitchBot Lock Ultra’s event log over Bluetooth. View the last unlock, its method and recent door activity even after the lock relocks. The integration can label a known keypad slot on later unlocks without the SwitchBot app running.

This is an independent, experimental project. It sends only history cursor and read requests. It has no lock controls. Use the history as a convenience display. A named credential cannot establish who entered, and a stale reading could be misleading. Keep this data out of access decisions and alarm controls.

## What you need

- **Home Assistant Core** with the built-in [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) and [SwitchBot Bluetooth](https://www.home-assistant.io/integrations/switchbot/) integrations. The test environment uses Core 2026.12.2 with PySwitchbot 3.8.4. Other combinations are unverified.
- **Lock Ultra** configured in SwitchBot Bluetooth with an enabled, working lock entity. Cloud or Matter alone cannot provide this connection. Other lock models, including Ultra Max, are outside the tested scope.
- **A local Bluetooth adapter or proxy that can make active connections** within range. Receiving advertisements alone is insufficient. For local discovery enable active scanning, or use SwitchBot account discovery if the scanner is passive. A proxy must also have a free connection slot.
- **Optional keypad** paired with the lock for keypad unlock methods. Development used Keypad Vision. No additional Home Assistant keypad entry is needed to read the lock history.
- **One custom integration** from this repo. No additional custom probe, Python package, developer token, SwitchBot hub or Mac is required for ordinary use. The optional Mac helper only assists with importing display names.

## Setup

1. In **Settings → Devices & services**, set up Bluetooth. If needed, add **SwitchBot Bluetooth** and choose the lock. Complete the [encrypted device setup](https://www.home-assistant.io/integrations/switchbot/#adding-encrypted-switchbot-devices) there. OAuth, SwitchBot account login and manual key setup are handled by the built-in integration. Never enter these credentials in SwitchBot Access History.
2. Confirm that the built-in lock entity reflects a normal state change. Close the device view in the SwitchBot app. Disable any older custom readers for this lock because simultaneous readers can move the history cursor. Keep the built-in integration enabled.
3. Download and extract the source ZIP for the version you want. Copy only `custom_components/switchbot_access` into your Home Assistant configuration directory under `custom_components`. Check that `/config/custom_components/switchbot_access/manifest.json` exists on HA OS. Keep the translations and brand folders. Restart Home Assistant.
4. Open **Settings → Devices & services → Add integration → SwitchBot Access History**. Choose the Lock Ultra. Repeat for each supported lock. Each lock keeps its own history and names.
5. On the new access device, wait for **History status** to show `ready`. After the next normal unlock, check the time and method against the lock’s log. Try **Read history** if needed. There is no need to operate the door for setup.

For upgrades, back up Home Assistant, replace the component folder, restart and refresh your browser. Keep the existing configuration entry to retain names. To uninstall, remove the Access History entry, remove its component folder and restart. The built-in SwitchBot Bluetooth entry can stay in place.

## Entities and dashboard

| Entity | Purpose |
| --- | --- |
| Last operation | Latest action and label, credential ID or method. The `recent` attribute holds up to 20 operations, newest first. |
| Last unlock | Latest completed unlock in the current window. Attributes include `timestamp`, `method`, `credential`, `person` and `needs_name`. |
| Last unlock method | Method such as `pin`, `fingerprint`, `face`, `nfc`, `palm_vein` or `manual`. |
| History status | Scan state and diagnostics including `error`, `record_count`, `scan_records`, `known_ids` and `unassigned_ids`. |
| Read history | Refresh up to 40 raw records, with a 45-second timeout. |
| Find older IDs | Read up to 250 raw records or three minutes from the newest record. Use sparingly to conserve battery. |

To display the history, add a **Manual** dashboard card and paste [history-card.yaml](examples/history-card.yaml). Replace both example entity IDs with your Last operation and History status IDs. The card uses Home Assistant local time and flags stale data and unnamed slots.

The integration reads at startup and about five seconds after a relevant lock state change. An inconclusive automatic read can retry once after 12 seconds. Operations that leave the lock state unchanged may wait until another refresh. Contact and configuration records are filtered out. The reader combines matching unlock and latch records within six seconds. An uncertain `unlock_report` does not advance Last unlock. Labels and event meanings depend on firmware.

## How names work

Bluetooth history gives a keypad identifier, method and slot. For example, `43/face/0` means keypad 43 and face slot zero. A PIN slot is an index. **This integration cannot download a complete enrollment list or automatically synchronize name changes.** It learns IDs only after use. Different credentials can share a label.

**Home Assistant only.** Run **Find older IDs**, wait for `ready`, then choose **Configure** on the integration entry. Select an ID and save a plain display name. Leave it blank to clear it. Manual edits replace any imported history mapping for that slot. For a batch, choose **Match names from app history** and paste one dated line per unlock, for example `2025-01-02 14:35 fingerprint Guest`. This mode skips existing names and conflicting matches. Use labels of 1–60 characters with at least one letter and fewer than four digits. Never use PINs, passwords, links or markup.

**Optional Mac import.** This uses the official SwitchBot app’s visible English Logs view and macOS Accessibility. It requires a Mac able to run the signed-in app, Xcode Command Line Tools, a 24-hour clock and the same time zone identifier as Home Assistant. Skip this method if you prefer to avoid Accessibility access.

1. In the Mac app, open **Lock Ultra → Logs** for the same door. Scroll back to load the most recent use of each credential. Return to the top and wait for loading to finish. The helper recognizes English date headings within the last 30 days.
2. From the source folder run `zsh mac-import/import.command`. The script builds the helper locally. If needed, review **System Settings → Privacy & Security → Accessibility** for the terminal or helper. Revoke the permission after import if no longer needed.
3. Press Return to read twice and copy matching PIN, fingerprint and face events. This replaces the local clipboard with private times, methods and display labels. Clipboard managers can keep copies. Leave Terminal open and close SwitchBot to free the Bluetooth connection.
4. In Home Assistant on the same Mac, run **Find older IDs** and wait for `ready`. Open **Configure → Match names from app history** and paste the whole block, including its header. Press Return in Terminal after pasting. The helper also attempts to clear its unchanged copy after five minutes or an interrupt. If it is force-quit, clear the clipboard yourself.
5. Review the proposed matches before saving. The app view lacks a lock ID. Check the selected door carefully. Each match needs one successful unlock on each side for the same local minute and method, including the latest observed use of that ID. Ambiguous minutes are skipped. New matches start selected and replacements require explicit selection.

After import the Mac can stay off. A newly used ID appears without a name. Repeat the import or set a label manually. For a rename, wait for the next use and review the replacement. Earlier matched events can keep their old labels. **Clear a deleted credential’s label before reusing the slot.** A reused slot may otherwise show the previous name. Labels remain local to Home Assistant.

## Troubleshooting and privacy

- **No lock offered** — check the model, built-in integration, enabled entity and whether this lock already has an entry. Reload Access History if you renamed the lock entity.
- **Timeout, refused read or incomplete scan** — check range and proxy connections, close competing app views and retry once. The last successful history can remain visible on failure. A partial long scan may still add observed IDs. Repeat the long scan successfully before matching names.
- **Missing names** — check time zones, the most recent use and the available history window. Run the long scan again after a reload if you need older matches. The count includes inactive and deleted slots. A newer uncertain unlock report can block an older name match until the next confirmed use. If history changes during review, refresh the log and start the import again.
- **Privacy** — users with entity access can see times, labels and slot IDs. Home Assistant stores the latest observed time per ID and saves labels and up to 250 matched event times and labels per imported ID in entry options. The recent list is excluded from Recorder, but other states, attributes, logs and backups may retain personal data. Protect access to Home Assistant and backups.
- **Reporting problems** — include Core and firmware versions, the status error and method. Remove names, timestamps, addresses, IDs, PINs, keys and account information. Never post raw logs, screenshots of access history, exports or diagnostics without reviewing and redacting them.

## Verification and releases

[GitHub Actions](https://github.com/Shanksg/SwitchBot-Logger/actions) runs a redacted Gitleaks scan of fetched Git history, linting and tests on pull requests to main, pushes to main and version tags. Linux builds the install ZIP. macOS also compiles and tests the optional Swift importer. The release job is skipped for pull requests and branch pushes.

For a manual install, download `switchbot-access-X.Y.Z.zip` and `SHA256SUMS` from the same [release](https://github.com/Shanksg/SwitchBot-Logger/releases). Run `shasum -a 256 -c SHA256SUMS` in the download folder before extracting. The install archive contains only the integration. Download the source archive separately if you want the Mac helper.

For maintainers, the entity IDs, state meanings, supported attributes and import format are the compatibility surface. While the project is at 0.x, use a patch increment for fixes and a minor increment for new features or breaking changes. Document breaking changes. From 1.0.0 onward, use major for incompatible changes, minor for compatible features and patch for compatible fixes.

1. Update `version` in `custom_components/switchbot_access/manifest.json` in a reviewed PR. Use stable SemVer with no leading zeros, prerelease suffix or build metadata.
2. Test the package locally with `python scripts/package_release.py`. Check the ZIP and checksum in `dist/`. Merge the PR after the checks pass.
3. From an up-to-date main checkout, create an annotated tag named `vX.Y.Z` matching the manifest, then push that tag explicitly. Only tag reviewed commits. Restrict release tag creation to trusted maintainers in repository settings.
4. The workflow checks the tag against the manifest, verifies the tagged commit belongs to main and publishes the tested archive, checksum and generated release notes. No extra GitHub token is required. Never move an existing release tag.

## Testing and limitations

With Python 3.14 in a fresh virtual environment, run the following from the repository root. The pinned packages are for development only.

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

The suite uses synthetic events and a temporary Home Assistant instance with a simulated Bluetooth transport. The Mac-only test compiles the optional helper and replays synthetic labels without reading an app or clipboard. Before deploying, verify a normal unlock, automatic relock, history refresh and name persistence after reload on your own firmware.

The reader relies on PySwitchbot’s private `_send_command` interface. Core updates may require changes. Protocol references include the [SwitchBot Ledger notes](https://github.com/marl1w/switchbot-ledger-ha/blob/main/docs/protocol.md), [Lock Ultra samples](https://github.com/hacker-home-chile/ha-switchbot-lock-logs/issues/3) and [another Bluetooth decoder](https://github.com/KifKick/ha-switchbot-ble/blob/main/custom_components/ha_switchbot_ble/sbble/devices/locks/lock_history.py).
