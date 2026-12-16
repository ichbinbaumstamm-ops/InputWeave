import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from inputweave import hidhide


class HidHideIntegrationTests(unittest.TestCase):
    def test_inspection_matches_bluetooth_ids_and_reads_selected_rows(self):
        valve = r"HID\{HID_GUID}_VID&000228DE_PID&1303\Bluetooth"
        generic = r"HID\GENERIC\Controller"
        parent = r"USB\VID_28DE&PID_1302\Parent"
        virtual = r"HID\VID_28DE&PID_11FF\Virtual"
        disconnected = r"HID\VID_28DE&PID_1303\Offline"
        entries = [
            ("Generic HID", valve, "", True, False),
            ("Steam Controller", generic, parent, True, True),
            ("Steam Virtual Gamepad", virtual, "", True, True),
            ("Steam Controller", disconnected, "", False, True),
        ]
        inventory = [
            {"friendlyName": name, "devices": [{
                "deviceInstancePath": path,
                "baseContainerDeviceInstancePath": base,
                "present": present,
                "gamingDevice": gaming,
                "usage": "Game pad" if gaming else "Vendor defined",
            }]}
            for name, path, base, present, gaming in entries
        ]
        stdout = "\n".join((
            "--cloak-off", "--inv-off",
            f'--dev-hide "{valve.lower()}"',
            f'--dev-hide "{parent.lower()}"',
            r'--app-reg "C:\Games\Steam\steam.exe"',
            " " + json.dumps(inventory, indent=2),
        ))
        cli = Path("HidHideCLI.exe")
        completed = subprocess.CompletedProcess([], 0, stdout, "")
        with patch.object(hidhide.subprocess, "run", return_value=completed) as run:
            status = hidhide.inspect_configuration(cli)
        self.assertEqual(
            run.call_args.args[0],
            [str(cli), "--cloak-state", "--inv-state", "--dev-list", "--app-list", "--dev-all"],
        )
        self.assertFalse(status.cloak_enabled)
        self.assertFalse(status.inverse_mode)
        self.assertTrue(status.steam_allowed)
        self.assertEqual(status.steam_devices, (
            hidhide.SteamDevice("Generic HID", "2026", "1303", "Vendor defined", True, False, True),
            hidhide.SteamDevice("Steam Controller", "2026", "1302", "Game pad", True, True, True),
            hidhide.SteamDevice("Steam Controller", "2026", "1303", "Game pad", False, True, False),
        ))

    def test_inspection_handles_cli_errors_and_empty_device_lists(self):
        cli = Path("HidHideCLI.exe")
        with patch.object(hidhide, "_read_cli", return_value="--cloak-on\n--inv-on\n[]\n"):
            self.assertEqual(hidhide.inspect_configuration(cli), hidhide.HidHideStatus(True, True, False, ()))
        with patch.object(hidhide, "_read_cli", return_value="\n[]\n"):
            with self.assertRaises(ValueError):
                hidhide.inspect_configuration(cli)
        with patch.object(
            hidhide.subprocess, "run",
            return_value=subprocess.CompletedProcess([], 0, "", "Access denied"),
        ):
            with self.assertRaises(OSError):
                hidhide.inspect_configuration(cli)

    def test_driver_setup_leaves_installed_or_unknown_services_alone(self):
        for state in ("installed", "running", "unknown"):
            with self.subTest(state=state):
                with (
                    patch.object(hidhide, "service_state", return_value=state),
                    patch.object(hidhide, "run_elevated_setup") as run,
                ):
                    hidhide.install_missing(Path("setup.exe"), Event(), lambda: None)
                run.assert_not_called()

    def test_driver_setup_rejects_an_invalid_bundled_installer(self):
        with (
            patch.object(hidhide, "service_state", return_value="missing"),
            patch.dict("os.environ", {"PROCESSOR_ARCHITEW6432": "AMD64"}),
            patch.object(hidhide, "verify_installer", return_value=False),
            patch.object(hidhide, "run_elevated_setup") as run,
        ):
            result = hidhide.install_missing(Path("setup.exe"), Event(), lambda: None)
        self.assertEqual(result, "installer_verification_failed")
        run.assert_not_called()

    def test_finds_current_cli_install_layout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cli = root / hidhide.HIDHIDE_CLI_RELATIVE_PATH
            cli.parent.mkdir(parents=True)
            cli.touch()

            self.assertEqual(hidhide.find_cli(str(root), None), cli)

    def test_finds_legacy_x64_cli_install_layout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cli = root / hidhide.HIDHIDE_CLI_RELATIVE_PATH
            cli.parent.mkdir(parents=True)
            legacy_cli = cli.parent / "x64" / cli.name
            legacy_cli.parent.mkdir()
            legacy_cli.touch()

            self.assertEqual(hidhide.find_cli(str(root), None), legacy_cli)

    def test_allow_list_adds_only_the_requested_executable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = Path(temp_dir) / "InputWeave.exe"
            cli = Path(temp_dir) / "HidHideCLI.exe"
            app.touch()
            cli.touch()
            inverse_state = subprocess.CompletedProcess([], 0, "--inv-off\n", "")
            completed = subprocess.CompletedProcess([], 0, "", "")

            with patch(
                "inputweave.hidhide.subprocess.run",
                side_effect=[inverse_state, completed],
            ) as run:
                ok, state = hidhide.register_application(app, cli)

            self.assertTrue(ok)
            self.assertEqual(state, "registered")
            args = run.call_args_list[1].args[0]
            self.assertEqual(args, [str(cli), "--app-reg", str(app.resolve())])

    def test_does_not_change_inverse_hidhide_mode(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = Path(temp_dir) / "InputWeave.exe"
            cli = Path(temp_dir) / "HidHideCLI.exe"
            app.touch()
            cli.touch()
            inverse_state = subprocess.CompletedProcess([], 0, "--inv-on\n", "")

            with patch(
                "inputweave.hidhide.subprocess.run", return_value=inverse_state
            ) as run:
                ok, state = hidhide.register_application(app, cli)

            self.assertFalse(ok)
            self.assertEqual(state, "inverse_mode_enabled")
            run.assert_called_once()

    def test_rejects_non_executable_application_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = Path(temp_dir) / "not-an-app.txt"
            app.touch()
            with patch("inputweave.hidhide.subprocess.run") as run:
                ok, state = hidhide.register_application(
                    app, Path(temp_dir) / "HidHideCLI.exe"
                )

            self.assertFalse(ok)
            self.assertEqual(state, "application_path_invalid")
            run.assert_not_called()

    def test_source_run_does_not_whitelist_python(self):
        with patch.object(sys, "frozen", False, create=True):
            with patch("inputweave.hidhide.register_application") as register:
                self.assertEqual(
                    hidhide.configure_current_application(), (True, "source_run")
                )
            register.assert_not_called()

    def test_bundled_installer_matches_verified_official_asset(self):
        installer = (
            Path(__file__).resolve().parents[1]
            / "resources"
            / hidhide.HIDHIDE_INSTALLER_NAME
        )
        self.assertTrue(hidhide.verify_installer(installer))


if __name__ == "__main__":
    unittest.main()
