"""Find and verify the Windows setup published by InputWeave on GitHub."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen

REPOSITORY = "ichbinbaumstamm-ops/InputWeave"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_SETUP_BYTES = 100 * 1024 * 1024
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


@dataclass(frozen=True)
class Release:
    version: str
    filename: str
    url: str
    size: int
    sha256: str


def version_parts(version: str) -> tuple[int, ...]:
    match = VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise ValueError("Invalid version")
    return tuple(int(part) for part in match.groups())


def current_version() -> str:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    if getattr(sys, "frozen", False):
        root /= "resources"
    with (root / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


def select_release(data: dict, installed_version: str) -> Release | None:
    tag = data["tag_name"]
    if not isinstance(tag, str) or not tag.startswith("v") or data["draft"] or data["prerelease"]:
        raise ValueError("The release is not a stable version")
    version = tag[1:]
    if version_parts(version) <= version_parts(installed_version):
        return None

    filename = f"InputWeave-Setup-v{version}.exe"
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{filename}"
    for asset in data["assets"]:
        if asset["name"] != filename:
            continue
        digest = asset.get("digest")
        size = asset.get("size")
        if (
            asset.get("browser_download_url") != url
            or asset.get("state") != "uploaded"
            or type(size) is not int
            or not 0 < size <= MAX_SETUP_BYTES
            or not isinstance(digest, str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
        ):
            raise ValueError("Invalid setup metadata")
        return Release(version, filename, url, size, digest.removeprefix("sha256:"))
    raise ValueError("The latest release has no Windows setup")


def check_for_update() -> Release | None:
    request = Request(
        LATEST_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "InputWeave",
        },
    )
    with urlopen(request, timeout=15) as response:
        data = json.loads(response.read(2 * 1024 * 1024))
    return select_release(data, current_version())


def download_setup(release: Release, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / release.filename
    digest = hashlib.sha256()
    received = 0
    temporary_path = None
    try:
        request = Request(release.url, headers={"User-Agent": "InputWeave"})
        with (
            urlopen(request, timeout=20) as response,
            tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output,
        ):
            temporary_path = Path(output.name)
            while chunk := response.read(128 * 1024):
                received += len(chunk)
                if received > release.size:
                    raise ValueError("Setup download exceeded its announced size")
                digest.update(chunk)
                output.write(chunk)
        if received != release.size or digest.hexdigest() != release.sha256:
            raise ValueError("Setup download failed its SHA-256 or size check")
        temporary_path.replace(destination)
        return destination
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def launch_setup(path: Path) -> None:
    import ctypes

    set_dll_directory = ctypes.windll.kernel32.SetDllDirectoryW
    set_dll_directory.argtypes = (ctypes.c_wchar_p,)
    bundled_dll_directory = getattr(sys, "_MEIPASS", None)
    if bundled_dll_directory and not set_dll_directory(None):
        raise ctypes.WinError()
    try:
        # NSIS may start InputWeave again from the same path. Give the
        # restarted one-file app an independent extraction directory.
        environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.Popen([str(path)], cwd=path.parent, env=environment)
    finally:
        if bundled_dll_directory:
            set_dll_directory(bundled_dll_directory)
