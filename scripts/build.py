"""Genera dist/MouseInputSwitcher.exe, un solo fichero sin consola, con PyInstaller."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mouse_input_switcher.icon import make_icon, save_ico  # noqa: E402

icon = ROOT / "assets" / "icon.ico"
save_ico(icon)
make_icon(128).save(ROOT / "assets" / "icon.png")

subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "MouseInputSwitcher",
        "--icon",
        str(icon),
        "--paths",
        str(ROOT / "src"),
        # Los motores de Windows de pystray y pynput se cargan en tiempo de ejecución.
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "pynput.mouse._win32",
        "--hidden-import",
        "pynput.keyboard._win32",
        str(ROOT / "src" / "mouse_input_switcher" / "__main__.py"),
    ],
    check=True,
    cwd=ROOT,
)
print(f"Listo: {ROOT / 'dist' / 'MouseInputSwitcher.exe'}")
