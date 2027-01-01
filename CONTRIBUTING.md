# Contributing to SwitchBot Access History

This Home Assistant integration reads the history of an existing SwitchBot Bluetooth Lock Ultra. Keep routine history reads local and PIN name sync optional. Changes must leave lock operation and credential enrollment to the existing device integrations.

## Report a problem

Search [existing issues](https://github.com/Shanksg/SwitchBot-Logger/issues) first. Include the Home Assistant version, integration version, lock and keypad models, firmware versions, and whether Bluetooth uses an adapter or a proxy. Describe what you expected, what happened, and how to reproduce it.

Use synthetic examples. Remove real names, addresses, credential IDs, timestamps, access history and device identifiers. Never include PINs, API tokens, secrets, encryption keys, raw Bluetooth replies, backups or unredacted diagnostics. If a report involves sensitive information, contact the maintainer privately before sharing details.

## Develop and test

1. Fork the repository, create a branch from `main`, and keep each pull request focused on one change.
2. Use Python 3.14 in a virtual environment. Run these commands from the repository root on Linux.

   ```sh
   python3.14 -m venv .venv
   . .venv/bin/activate
   python -m pip install -r requirements-test.txt ruff==0.14.3
   ruff check --no-respect-gitignore custom_components tests scripts
   ruff format --check --no-respect-gitignore custom_components tests scripts
   python -m unittest discover -s tests -v
   python scripts/package_release.py
   (cd dist && sha256sum -c SHA256SUMS)
   ```

3. Add a regression test for each bug fix. The suite uses a temporary Home Assistant instance, synthetic lock records and simulated API responses. No physical lock or account is needed.
4. For Bluetooth changes, describe any hardware testing separately. Check an ordinary unlock, relock, history refresh and label persistence after reload if you have a suitable test device. Flag anything you could only simulate.
5. If you add runtime files, update the package allowlist in `scripts/package_release.py`. Check `git status` because this repository explicitly allows only selected paths. Include the relevant tests, translations and user documentation.

## Open a pull request

Target `main`. Explain the change, any impact on existing entities or labels, the checks you ran and any remaining limitations. Call out changes to stored data, network traffic or dependencies. Leave version bumps and tags to the maintainer unless the change is a release proposal.

[@Shanksg](https://github.com/Shanksg) maintains this repository. Contributions are covered by the [MIT License](LICENSE). See [Verification and releases](README.md#verification-and-releases) for the release process.
