"""A desktop icon that starts Nasko without the black window."""
from __future__ import annotations

import sys
from pathlib import Path

from .. import config
from .common import quiet
from .registry import tool


def icon_file() -> Path:
    from PIL import Image

    from .. import buddy_art

    path = config.DATA_DIR / "nasko.ico"
    head = buddy_art.draw().crop((7, 6, 41, 40))
    canvas = Image.new("RGBA", (36, 36), (0, 0, 0, 0))
    canvas.paste(head, (1, 1), head)
    canvas.resize((252, 252), Image.NEAREST).resize((256, 256), Image.LANCZOS).save(path, sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
    return path


@tool(confirm=lambda a: "Put a NaskoJarvis icon on your desktop? It starts me without the black window.", category="app", timeout=40)
def make_desktop_icon() -> str:
    """Put a NaskoJarvis icon on the desktop that starts Nasko without a console window."""
    if not config.IS_WINDOWS:
        return "Desktop icons work on Windows only."
    exe = Path(sys.executable).with_name("pythonw.exe")
    if not exe.exists():
        return "I can't find pythonw.exe next to my Python, so use start.bat."

    def q(value) -> str:
        return "'" + str(value).replace("'", "''") + "'"

    script = (f"$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'NaskoJarvis.lnk')); "
              f"$s.TargetPath={q(exe)}; $s.Arguments={q(chr(34) + str(config.ROOT / 'main.py') + chr(34))}; $s.WorkingDirectory={q(config.ROOT)}; $s.IconLocation={q(icon_file())}; $s.Save()")
    res = quiet(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], 30)
    if res.returncode:
        raise RuntimeError(res.stderr.strip()[:200] or "Windows refused")
    return "Done. There's a NaskoJarvis icon on your desktop. To quit me, right-click little Nasko or my icon near the clock."
