"""Install and configure the official HidHide runtime for portable builds."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable

from inputweave.windows_setup import run_elevated_setup

LOGGER = logging.getLogger("InputWeave")

HIDHIDE_VERSION = "1.5.230"
HIDHIDE_INSTALLER_NAME = "HidHide_1.5.230_x64.exe"
HIDHIDE_INSTALLER_SHA256 = (
    "F4BBBCB82E6258641B887C74BC81C4C5F66E4AA811808DFC304347687B7605F6"
)
HIDHIDE_RELEASE_URL = "https://github.com/nefarius/HidHide/releases/tag/v1.5.230.0"
HIDHIDE_CLI_RELATIVE_PATH = (
    Path("Nefarius Software Solutions") / "HidHide" / "HidHideCLI.exe"
)
VALVE_DEVICE_ID = re.compile(
    r"(?:VID_28DE&PID_|VID&(?:[0-9A-F]{4})?28DE_PID&)([0-9A-F]{4})(?![0-9A-F])",
    re.IGNORECASE,
)
STEAM_PRODUCTS = {
    "1101": "2015", "1102": "2015", "1105": "2015", "1106": "2015", "1142": "2015",
    "1302": "2026", "1303": "2026", "1304": "2026", "1305": "2026",
}


@dataclass(frozen=True)
class SteamDevice:
    name: str
    model: str
    product: str
    usage: str
    present: bool
    gaming: bool
    hidden: bool


@dataclass(frozen=True)
class HidHideStatus:
    cloak_enabled: bool
    inverse_mode: bool
    steam_allowed: bool
    steam_devices: tuple[SteamDevice, ...]


def _read_cli(cli: Path, *commands: str) -> str:
    result = subprocess.run(
        [str(cli), *commands],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode or result.stderr.strip():
        raise OSError("HidHide CLI could not complete its query")
    return result.stdout


def inspect_configuration(cli: Path) -> HidHideStatus:
    """Read the exact device rows shown by the HidHide Configuration Client."""
    output = _read_cli(
        cli, "--cloak-state", "--inv-state", "--dev-list", "--app-list", "--dev-all"
    )
    lines = output.splitlines()
    if (
        len(lines) < 3
        or lines[0] not in ("--cloak-on", "--cloak-off")
        or lines[1] not in ("--inv-on", "--inv-off")
    ):
        raise ValueError("Unexpected HidHide CLI response")
    hidden_paths = set()
    steam_allowed = False
    for index, line in enumerate(lines[2:], start=2):
        if line.lstrip().startswith("["):
            containers = json.loads("\n".join(lines[index:]))
            break
        if match := re.fullmatch(r'--dev-hide "(.+)"', line):
            hidden_paths.add(match[1].casefold())
        elif match := re.fullmatch(r'--app-reg "(.+)"', line):
            executable = match[1].replace("/", "\\").rsplit("\\", 1)[-1]
            steam_allowed |= executable.casefold() == "steam.exe"
        elif line.strip():
            raise ValueError("Unexpected HidHide configuration entry")
    else:
        raise ValueError("Missing HidHide device inventory")

    steam_devices = []
    if not isinstance(containers, list):
        raise ValueError("Unexpected HidHide device inventory")
    for container in containers:
        for device in container["devices"]:
            path = device["deviceInstancePath"]
            parent = device.get("baseContainerDeviceInstancePath", "")
            hardware_id = VALVE_DEVICE_ID.search(path) or VALVE_DEVICE_ID.search(parent)
            if hardware_id is None:
                continue
            product = hardware_id[1].upper()
            if product in STEAM_PRODUCTS:
                steam_devices.append(
                    SteamDevice(
                        name=container["friendlyName"],
                        model=STEAM_PRODUCTS[product],
                        product=product,
                        usage=device.get("usage", ""),
                        present=device["present"],
                        gaming=device["gamingDevice"],
                        hidden=any(value.casefold() in hidden_paths for value in (path, parent)),
                    )
                )
    return HidHideStatus(
        cloak_enabled=lines[0] == "--cloak-on",
        inverse_mode=lines[1] == "--inv-on",
        steam_allowed=steam_allowed,
        steam_devices=tuple(steam_devices),
    )


def service_state() -> str:
    """Return the Windows service state without treating errors as absence."""
    if os.name != "nt":
        return "unsupported"

    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    try:
        result = subprocess.run(
            [str(system_root / "System32" / "sc.exe"), "query", "HidHide"],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        LOGGER.exception("Could not inspect the HidHide service")
        return "unknown"

    output = result.stdout + result.stderr
    if "1060" in output or "does not exist" in output.lower():
        return "missing"
    if result.returncode != 0:
        return "unknown"
    return "running" if "RUNNING" in output else "installed"


def find_cli(
    program_files: str | None = None,
    program_files_x86: str | None = None,
) -> Path | None:
    """Find HidHideCLI across current and older official install layouts."""
    roots = [
        program_files
        or os.environ.get("ProgramW6432")
        or os.environ.get("ProgramFiles"),
        program_files_x86 or os.environ.get("ProgramFiles(x86)"),
    ]
    seen: set[str] = set()
    for root in roots:
        if not root:
            continue
        base = Path(root) / HIDHIDE_CLI_RELATIVE_PATH
        for candidate in (base, base.parent / "x64" / base.name):
            key = os.path.normcase(str(candidate))
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file():
                return candidate
    return None


def verify_installer(installer: Path) -> bool:
    """Verify the bundled release asset before starting it with elevation."""
    try:
        with installer.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest().upper()
        return digest == HIDHIDE_INSTALLER_SHA256
    except (OSError, ValueError):
        return False


def install_missing(
    installer: Path, shutdown: Event, on_start: Callable[[], None]
) -> str:
    """Run the official setup through Windows UAC when HidHide is absent."""
    current_state = service_state()
    if current_state in ("running", "installed"):
        return "already_installed"
    if current_state != "missing":
        return "service_state_unknown"
    architecture = (
        os.environ.get("PROCESSOR_ARCHITEW6432")
        or os.environ.get("PROCESSOR_ARCHITECTURE")
        or platform.machine()
    ).casefold()
    if architecture not in {"amd64", "x86_64", "x64"}:
        return "unsupported_architecture"
    if not verify_installer(installer):
        return "installer_verification_failed"
    return run_elevated_setup(installer, shutdown, on_start)


def register_application(
    executable: str | Path, cli: Path | None = None
) -> tuple[bool, str]:
    """Add only this executable to HidHide's allow list; preserve all other entries."""
    cli = cli or find_cli()
    if cli is None:
        return False, "cli_missing"

    try:
        app_path = Path(executable).resolve(strict=True)
    except (OSError, RuntimeError):
        return False, "application_path_unavailable"
    if app_path.suffix.lower() != ".exe" or not app_path.is_absolute():
        return False, "application_path_invalid"

    try:
        state_result = subprocess.run(
            [str(cli), "--inv-state"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        inverse_state = state_result.stdout.strip().casefold()
        if state_result.returncode != 0 or state_result.stderr.strip() or inverse_state not in ("--inv-on", "--inv-off"):
            LOGGER.warning(
                "HidHide inverse mode could not be checked: %s",
                (state_result.stderr or state_result.stdout).strip(),
            )
            return False, "cli_failed"
        if inverse_state == "--inv-on":
            LOGGER.warning(
                "HidHide inverse mode is enabled; leaving the user's global setting unchanged"
            )
            return False, "inverse_mode_enabled"

        result = subprocess.run(
            [str(cli), "--app-reg", str(app_path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        LOGGER.exception("Could not register InputWeave with HidHide")
        return False, "cli_failed"

    if result.returncode != 0 or result.stderr.strip():
        LOGGER.warning(
            "HidHide registration failed with exit code %s: %s",
            result.returncode,
            (result.stderr or result.stdout).strip(),
        )
        return False, "cli_failed"

    LOGGER.info("Registered the current InputWeave executable with HidHide")
    return True, "registered"


def configure_current_application(
    executable: str | Path | None = None,
) -> tuple[bool, str]:
    """Whitelist a packaged app build, never the system-wide Python interpreter."""
    if executable is None:
        if not getattr(sys, "frozen", False):
            return True, "source_run"
        executable = sys.executable
    return register_application(executable)
