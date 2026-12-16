import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from inputweave.updater import REPOSITORY, download_setup, select_release


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"example Windows setup"
        self.asset = {
            "name": "InputWeave-Setup-v1.10.0.exe",
            "browser_download_url": (
                f"https://github.com/{REPOSITORY}/releases/download/v1.10.0/"
                "InputWeave-Setup-v1.10.0.exe"
            ),
            "size": len(self.payload),
            "digest": "sha256:" + hashlib.sha256(self.payload).hexdigest(),
            "state": "uploaded",
        }
        self.release_data = {
            "tag_name": "v1.10.0",
            "draft": False,
            "prerelease": False,
            "assets": [self.asset],
        }

    def test_numeric_version_order_and_no_downgrades(self):
        self.assertEqual(select_release(self.release_data, "1.9.9").version, "1.10.0")
        for version in ("1.10.0", "2.0.0"):
            with self.subTest(version=version):
                self.assertIsNone(select_release(self.release_data, version))

    def test_only_stable_verified_setup_is_eligible(self):
        for key in ("draft", "prerelease"):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    select_release(dict(self.release_data, **{key: True}), "1.9.0")
        for key, value in (
            ("digest", None),
            ("size", -1),
            ("browser_download_url", self.asset["browser_download_url"] + ".bak"),
            ("name", "InputWeave-v1.10.0.exe"),
        ):
            with self.subTest(key=key):
                asset = dict(self.asset, **{key: value})
                with self.assertRaises(ValueError):
                    select_release(dict(self.release_data, assets=[asset]), "1.9.0")

    def test_download_writes_only_a_verified_setup(self):
        release = select_release(self.release_data, "1.9.0")
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            for bad_payload in (b"partial", b"x" * len(self.payload), self.payload + b"x"):
                with self.subTest(payload=bad_payload):
                    with patch("inputweave.updater.urlopen", return_value=io.BytesIO(bad_payload)):
                        with self.assertRaises(ValueError):
                            download_setup(release, directory)
                    self.assertEqual(list(directory.iterdir()), [])
            with patch("inputweave.updater.urlopen", return_value=io.BytesIO(self.payload)):
                self.assertEqual(download_setup(release, directory).read_bytes(), self.payload)
