import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

root = Path(__file__).resolve().parents[1]
os.chdir(root)
art = root / "assets/branding"
out = root / "packaging/anchorhop.ico"
sizes = [16, 24, 32, 48, 64, 128, 256]
frames = []
for n in sizes:
    img = Image.open(art / f"anchorhop-{n}.png")
    if not img.getbbox() or img.getbbox()[0] > n // 5:
        img = Image.open(art / "anchorhop-1024.png").resize(
            (n, n), Image.Resampling.LANCZOS
        )
    frames.append(img)
frames[-1].save(
    out, format="ICO", sizes=[(n, n) for n in sizes], append_images=frames[:-1]
)
for n in sizes:
    b = Image.open(out).ico.getimage((n, n)).getbbox()
    assert b and b[0] < n * 0.2 and b[2] > n * 0.8
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--workpath",
        "dist/work",
        "--distpath",
        "dist/bundle",
        "packaging/AnchorHop.spec",
    ],
    check=True,
)


from release import main

main()
