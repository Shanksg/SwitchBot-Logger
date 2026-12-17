"""Check installation boundaries independently of the test host's HA environment."""

import ast
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "switchbot_access"


class TestRelease(unittest.TestCase):
    def test_only_one_integration(self):
        self.assertEqual(
            list((ROOT / "custom_components").rglob("manifest.json")),
            [COMPONENT / "manifest.json"],
        )
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["domain"], COMPONENT.name)
        self.assertEqual(manifest["dependencies"], ["switchbot"])
        self.assertEqual(manifest["requirements"], [])
        self.assertTrue((COMPONENT / "brand/icon.png").is_file())
        for item in COMPONENT.rglob("*"):
            self.assertFalse(item.is_symlink())
            if item.is_file() and "__pycache__" not in item.parts:
                self.assertIn(item.suffix, {".py", ".json", ".png"})

    def test_no_direct_network_or_subprocess_dependencies(self):
        forbidden = {
            "aiohttp",
            "requests",
            "httpx",
            "http",
            "socket",
            "urllib",
            "subprocess",
            "ctypes",
            "websockets",
        }
        for path in COMPONENT.rglob("*.py"):
            tree = ast.parse(path.read_bytes())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    self.assertNotIn(module.split(".")[0], forbidden, path)


class ReleasePackageTests(unittest.TestCase):
    def test_stable_semver_and_tag_agreement(self):
        from scripts.package_release import check_version

        for version in ("0.3.1", "1.2.3", "12.0.0"):
            check_version(version, "v" + version)
        for version in (
            "v1.0.0",
            "01.2.3",
            "1.1",
            "1.2.3-rc.1",
            "1.2.3+meta",
            "1/2/3",
            "1.0.0\n",
            None,
        ):
            with self.assertRaises(ValueError):
                check_version(version)
        for tag in ("", "1.2.3", "v1.2.4", "v1.2.3-rc.1", "v1.2.3\n"):
            with self.assertRaises(ValueError):
                check_version("1.2.3", tag)

    def test_only_runtime_files_and_reproducible_checksum(self):
        import hashlib
        import shutil
        import tempfile
        from zipfile import ZipFile
        from scripts.package_release import package, FILES

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            relative = COMPONENT.relative_to(ROOT)
            component = root / relative
            shutil.copytree(COMPONENT, component)
            (component / "private.py").write_text("dummy")
            (component / "example.txt").write_text("dummy")
            target = package(root, root / "out")
            with ZipFile(target) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(
                    archive.namelist(), [str(relative / file) for file in FILES]
                )
                for name in archive.namelist():
                    self.assertEqual(archive.read(name), (ROOT / name).read_bytes())
            self.assertEqual(
                target.read_bytes(), package(root, root / "again").read_bytes()
            )
            expected = hashlib.sha256(target.read_bytes()).hexdigest()
            self.assertEqual(
                (target.parent / "SHA256SUMS").read_text(),
                f"{expected}  {target.name}\n",
            )
            (component / "sensor.py").unlink()
            (component / "sensor.py").symlink_to(component / "private.py")
            with self.assertRaises(ValueError):
                package(root, root / "bad")
