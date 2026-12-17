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
