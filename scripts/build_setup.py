"""
Build HalcyonSetup.exe, the one file people download (packaging/Setup.cs says what it does).

    python -m scripts.build_setup                 # dist/HalcyonSetup.exe and its SHA-256

It packs the files git tracks, without the tests and the development tools, and compiles the program
around them with csc.exe, the C# compiler that is part of every Windows: nothing is downloaded.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Development only: nothing Halcyon runs imports these (tests/test_setup_exe.py checks).
LEFT_OUT = (".github/", ".gitattributes", ".gitignore", "bench/", "docs/archive/", "docs/images/", "packaging/",
            "pyproject.toml", "requirements-test.txt", "scripts/", "tests/", "training/")


def version() -> str:
    """The window's own version, "0.3.0" or "0.3.0-beta.1" (read, not imported)."""
    return re.search(r'^__version__ = "([^"]+)"', (ROOT / "ui" / "app.py").read_text(encoding="utf-8"), re.M)[1]


def shipped_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    names = [name for name in listed.decode("utf-8").split("\0") if name]
    return sorted(name for name in names if not name.startswith(LEFT_OUT) and (ROOT / name).is_file())


def package() -> bytes:
    """The zip inside the program. The same files always give the same bytes: no times, one order."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in shipped_files():
            data = (ROOT / name).read_bytes()
            if name.endswith(".bat"):      # cmd.exe misreads labels in a file with bare line feeds
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return buffer.getvalue()


def compiler() -> Path | None:
    csc = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    return csc if csc.is_file() else None


def build(out: Path) -> Path:
    csc = compiler()
    if csc is None:
        raise SystemExit("csc.exe was not found: HalcyonSetup.exe is built on Windows.")
    out.mkdir(parents=True, exist_ok=True)
    exe, packed, info = out / "HalcyonSetup.exe", out / "halcyon.zip", out / "Version.cs"
    number = version()
    packed.write_bytes(package())
    info.write_text("using System.Reflection;\n"
                    f'[assembly: AssemblyVersion("{number.split("-")[0]}.0")]\n'
                    f'[assembly: AssemblyInformationalVersion("{number}")]\n', encoding="utf-8")
    command = [str(csc), "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+", "/codepage:65001",
               "/warnaserror+", f"/out:{exe}", f"/win32icon:{ROOT / 'ui' / 'halcyon.ico'}",
               f"/win32manifest:{ROOT / 'packaging' / 'setup.manifest'}", f"/resource:{packed},halcyon.zip",
               "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
               "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Web.Extensions.dll",
               str(ROOT / "packaging" / "Setup.cs"), str(ROOT / "packaging" / "SetupWindow.cs"), str(info)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    finally:
        packed.unlink()
        info.unlink()
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (out / "HalcyonSetup.exe.sha256").write_text(f"{digest}  HalcyonSetup.exe\n", encoding="ascii",
                                                     newline="\n")      # sha256sum -c reads a \r as part of the name
    return exe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="where to put it (default: dist)")
    parser.add_argument("--tag", help="refuse unless the window's version is this tag's (v0.3.0)")
    args = parser.parse_args()
    if args.tag and args.tag != f"v{version()}":
        print(f"The tag is {args.tag}, but ui/app.py says {version()}.", file=sys.stderr)
        return 1
    exe = build(args.out)
    print(f"{exe}  {exe.stat().st_size / 1e6:.2f} MB  version {version()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
