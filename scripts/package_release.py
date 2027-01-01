"""Build the manual install ZIP from a fixed list of public component files."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = Path("custom_components/switchbot_access")
FILES = (
    "__init__.py",
    "button.py",
    "config_flow.py",
    "history.py",
    "matching.py",
    "sensor.py",
    "sync.py",
    "manifest.json",
    "translations/en.json",
    "brand/icon.png",
    "brand/icon@2x.png",
)
NUMBER = r"(?:0|[1-9][0-9]*)"


def check_version(version, tag=None):
    """Accept stable SemVer only. Never derive a shell argument from arbitrary tags."""
    if not isinstance(version, str) or not re.fullmatch(
        rf"{NUMBER}\.{NUMBER}\.{NUMBER}", version
    ):
        raise ValueError("Expected a stable MAJOR.MINOR.PATCH version")
    if tag is not None and tag != f"v{version}":
        raise ValueError("Git tag must match the integration manifest version")


def package(root, output, tag=None):
    component = root / COMPONENT
    if component.resolve() != component or (component / "manifest.json").is_symlink():
        raise ValueError("Unexpected component path")
    manifest = json.loads((component / "manifest.json").read_bytes())
    if manifest["domain"] != COMPONENT.name:
        raise ValueError("Unexpected integration domain")
    version = manifest["version"]
    check_version(version, tag)
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        for name in FILES:
            path = component / name
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Invalid release file: {name}")
            info = ZipInfo((COMPONENT / name).as_posix())
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
    output.mkdir(exist_ok=True, parents=True)
    target = output / f"switchbot-access-{version}.zip"
    data = content.getvalue()
    target.write_bytes(data)
    (output / "SHA256SUMS").write_text(f"{sha256(data).hexdigest()}  {target.name}\n")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="require this vMAJOR.MINOR.PATCH tag")
    args = parser.parse_args()
    print(package(ROOT, ROOT / "dist", args.tag))
