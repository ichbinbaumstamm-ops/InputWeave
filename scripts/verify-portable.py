"""Verify runtime dependencies at the paths used by the frozen executable."""

import argparse
from pathlib import Path, PureWindowsPath

from PyInstaller.archive.readers import CArchiveReader


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("executable", "vigem_client", "resources", "pygame"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()

    archive = CArchiveReader(str(args.executable))
    expected = {
        "vgamepad/win/vigem/client/x64/ViGEmClient.dll": args.vigem_client,
        "resources/HidHide_1.5.230_x64.exe": args.resources / "HidHide_1.5.230_x64.exe",
        "resources/pyproject.toml": args.resources.parent / "pyproject.toml",
        "resources/ViGEmBus_1.22.0_x64_x86_arm64.exe": (
            args.resources / "ViGEmBus_1.22.0_x64_x86_arm64.exe"
        ),
        **{dll: args.pygame / dll for dll in ("SDL2.dll", "SDL3.dll")},
    }
    for relative_path, original in expected.items():
        member = str(PureWindowsPath(relative_path))
        if member not in archive.toc:
            parser.exit(1, f"Executable is missing {member}\n")
        if archive.extract(member) != original.read_bytes():
            parser.exit(1, f"Executable contains the wrong file at {member}\n")

    print(
        "Verified packaged SDL libraries, ViGEm client DLL, driver installers, and version metadata."
    )


if __name__ == "__main__":
    main()
