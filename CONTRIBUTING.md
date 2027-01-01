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

[Home Assistant Core 2026.12.0](https://github.com/home-assistant/core/blob/2026.12.0/pyproject.toml) and the tested 2026.12.2 both supply `probatio==0.13.0` for form schemas. The integration uses Core's version directly.

## Open a pull request

Target `main`. Explain the change, any impact on existing entities or labels, the checks you ran and any remaining limitations. Call out changes to stored data, network traffic or dependencies. Leave version bumps and tags to the maintainer unless the change is a release proposal.

[@Shanksg](https://github.com/Shanksg) maintains this repository. Contributions are covered by the [MIT License](LICENSE).

## Verification and releases

[GitHub Actions](https://github.com/Shanksg/SwitchBot-Logger/actions) runs Hassfest, Marketplace validation, a redacted Gitleaks scan of fetched Git history, linting, tests and a Linux ZIP build. Marketplace validation runs only on public repositories. To rerun the checks on `main`, select **Actions → Verify and prepare release → Run workflow**.

To test a build before release, download the **install** artifact from a successful run within seven days. Unpack the artifact to find the integration ZIP, `SHA256SUMS` and release notes. Follow the [manual installation steps](README.md#manual-installation) starting with checksum verification.

### Prepare a release

The entity IDs, state meanings, supported attributes and import format are the compatibility surface. While the project is at 0.x, use a patch increment for fixes and a minor increment for new features or breaking changes. Document breaking changes. From 1.0.0 onward, use major for incompatible changes, minor for compatible features and patch for compatible fixes.

1. For the next version, run `python -m scripts.version bump patch --note "Describe the change for users."` from the repository root. Choose `patch`, `minor` or `major`. Repeat `--note` for additional changes. Put upgrade instructions first. This updates the manifest and [changelog](CHANGELOG.md) together. Review both files in a PR.
2. Preview the release text with `python -m scripts.version notes`. Build locally with `python scripts/package_release.py`. Verify the ZIP and checksum, then test on a physical lock before publishing.
3. After merging, create and push an annotated tag `vX.Y.Z` matching the manifest on the reviewed main commit. Protect version tags in GitHub. Never move an existing release tag.
4. The tag triggers a **draft** GitHub release after all checks pass, including tag verification, `main` ancestry and the archive checksum. Review the attached ZIP and checksum, then compare the release notes with the changelog. Only **Publish release** makes the release available. Merging alone creates no release.

### Optional catalog submission

To request a [catalog listing](https://contributors.home-assistant.io/marketplace/guides/catalog/), submit the repository to `hacs/default` after publishing a stable release. Include the release and both successful validation runs.
