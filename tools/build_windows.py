"""Create a portable, unsigned Windows x64 preview in a new directory only.

Requires CPython 3.13 for Windows (Tcl 8.6.15) and PyInstaller 6.22.3.
Run from a trusted, clean checkout. No downloads or installation at runtime.
"""
from importlib import metadata
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import tkinter

ROOT = Path(__file__).resolve().parents[1]
FILES = ("pinproof/report.css", "pinproof/planner.html",
         "pinproof/pinproof.ico", "examples/intent-rename.json")


def build(destination):
    if sys.platform != "win32" or platform.machine() != "AMD64":
        raise SystemExit("Build using Windows x64.")
    version = tkinter.Tcl().eval("info patchlevel")
    if version != "8.6.15":
        raise SystemExit("Review the matching Tcl and Tk notices before changing versions.")
    dest = Path(destination).resolve()
    dest.mkdir(parents=True, exist_ok=False)
    cmd = [sys.executable, "-B", "-m", "PyInstaller", "--name", "PinProof",
           "--windowed", "--onedir", "--noupx", "--noconfirm", "--log-level", "WARN",
           "--icon", str(ROOT / "pinproof/pinproof.ico"), "--distpath", str(dest / "dist"),
           "--workpath", str(dest / "build"), "--specpath", str(dest)]
    for fn in FILES:
        cmd.extend(["--add-data", f"{ROOT / fn}{os.pathsep}{Path(fn).parent}"])
    env = os.environ.copy()
    env["PYINSTALLER_CONFIG_DIR"] = str(dest / "cache")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    subprocess.run(cmd + [str(ROOT / "PinProof.pyw")], cwd=ROOT, check=True, env=env)
    package = dest / "dist" / "PinProof"
    notices = package / "licenses"
    notices.mkdir()
    shutil.copyfile(ROOT / "LICENSE", notices / "PinProof-MIT.txt")
    py = Path(sys.base_prefix)
    shutil.copyfile(py / "LICENSE.txt", notices / "Python.txt")
    shutil.copyfile(py / "tcl/tk8.6/license.terms", notices / "Tk.txt")
    shutil.copyfile(ROOT / "tools/licenses/Tcl-8.6.15.txt", notices / "Tcl.txt")
    copy = next(f for f in metadata.files("pyinstaller") if str(f).endswith("/licenses/COPYING.txt"))
    shutil.copyfile(copy.locate(), notices / "PyInstaller.txt")
    shutil.copyfile(ROOT / "docs/desktop.md", package / "使用说明.md")
    # Check with the development-time import paths removed.
    clean = {k: v for k, v in os.environ.items() if k.upper() not in {
        "PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY", "PYTHONSTARTUP"}}
    subprocess.run([str(package / "PinProof.exe"), "--self-check"],
                   cwd=dest, env=clean, timeout=45, check=True)
    print("Bundle self-check passed:", package)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python tools/build_windows.py out/build-windows")
    build(sys.argv[1])
