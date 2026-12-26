import hashlib
import importlib.metadata as md
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP = DIST / "bundle/AnchorHop"
REL = DIST / "release"
NAME = "AnchorHop-v1.6.1-windows-x64"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def licenses():
    dest = APP / "licenses"
    dest.mkdir(exist_ok=True)
    for p in (ROOT / "packaging").glob("*GPL*.txt"):
        shutil.copy(p, dest)
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", dest / "Python.txt")
    for name in (
        "Pillow",
        "PyYAML",
        "psutil",
        "cryptography",
        "cffi",
        "pywin32",
        "PyInstaller",
    ):
        d = md.distribution(name)
        for p in d.files:
            if "license" in p.name.lower() and ".dist-info" in str(p):
                shutil.copy(
                    d.locate_file(p),
                    dest
                    / (name + "-" + str(p).split(".dist-info/")[-1].replace("/", "-")),
                )
    shutil.copy(ROOT / "THIRD_PARTY_NOTICES.md", APP)
    assert (dest / "LGPL-3.0-only.txt").exists()


def inventory(folder):
    return {
        p.relative_to(folder).as_posix(): sha(p)
        for p in folder.rglob("*")
        if p.is_file()
    }


def audit(folder):
    import marshal

    from PyInstaller.archive.readers import CArchiveReader

    errors = []
    # Short symbols such as CY are only meaningful in project code, not binary byte streams.
    needles = [
        str(Path.home()),
        str(ROOT),
        ROOT.parent.parent.name,
        "con" + "gyu",
        "ARUN_PUBLIC_" + "HOMEPAGES",
        "CY" + "-JP-",
        "机场",
        "日本代理",
    ]
    encoded = [x.encode(enc) for x in needles for enc in ("utf8", "utf-16le")]

    def scan(name, b, owned=False):
        if any(n in b for n in encoded):
            errors.append(name)
        if owned and any(
            n in b for n in (b"CY", "日本".encode(), b"tkinter", b"ImageTk")
        ):
            errors.append(name)

    for p in folder.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() in (
            ".sqlite",
            ".sqlite3",
            ".db",
            ".yaml",
            ".yml",
            ".lnk",
            ".py",
        ) or (p.suffix.lower() == ".exe" and p.name != "AnchorHop.exe"):
            errors.append(p.name)
        scan(p.name, p.read_bytes())
        scan(p.name, str(p.relative_to(folder)).encode())
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():
                    scan(name, z.read(name))
    arc = CArchiveReader(str(folder / "AnchorHop.exe"))
    for name in arc.toc:
        if name.endswith(".pyz"):
            pyz = arc.open_embedded_archive(name)
            for m in pyz.toc:
                obj = pyz.extract(m)
                if obj is not None:
                    scan(
                        m, marshal.dumps(obj), m.startswith(("frontend_qt", "backend."))
                    )
        else:
            scan(name, arc.extract(name), name == "app")
    if errors:
        raise ValueError(sorted(set(errors)))


def smoke(archive):
    with tempfile.TemporaryDirectory(prefix="AnchorHop-check-") as d:
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            z.extractall(d)
        root = Path(d) / "AnchorHop"
        exe = root / "AnchorHop.exe"
        assert inventory(root) == inventory(APP)
        audit(root)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "QT_"))
        }
        env.update(
            APPDATA=d,
            LOCALAPPDATA=d,
            PATH=os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"],
        )
        for args in [["--self-test"], ["--demo", "--smoke-exit"]]:
            start = time.perf_counter()
            import win32gui
            import win32process

            child = subprocess.Popen([str(exe), *args], cwd=d, env=env)
            visible = []

            def inspect(hwnd, extra, child=child, visible=visible, start=start):
                if (
                    win32process.GetWindowThreadProcessId(hwnd)[1] == child.pid
                    and win32gui.IsWindowVisible(hwnd)
                    and win32gui.GetWindowText(hwnd) == "AnchorHop"
                ):
                    visible.append(time.perf_counter() - start)
                return True

            try:
                while child.poll() is None and time.perf_counter() - start < 25:
                    if not visible:
                        try:
                            win32gui.EnumWindows(inspect, None)
                        except win32gui.error:
                            pass
                    time.sleep(0.01)
                assert child.poll() == 0, child.poll()
                print(
                    "first visible seconds",
                    round(visible[0], 3) if visible else "unobserved",
                )
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
            print(args, "start to exit", round(time.perf_counter() - start, 3), "s")
            assert not any(
                p.info.get("exe") == str(exe) for p in psutil.process_iter(["exe"])
            )
        assert inventory(root) == inventory(APP)
        print("ZIP roundtrip and scan OK. No remaining app processes.")


def main():
    licenses()
    contents = inventory(APP)
    (DIST / "inventory.json").write_text(json.dumps(contents, indent=2))
    REL.mkdir(exist_ok=True)
    z = DIST / (NAME + "-portable.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as out:
        for n in sorted(contents):
            out.write(APP / n, "AnchorHop/" + n)
    print(
        "files",
        len(contents),
        "bytes",
        sum((APP / n).stat().st_size for n in contents),
        "ZIP bytes",
        z.stat().st_size,
    )
    smoke(z)
    z = z.replace(REL / z.name)
    binaries = [z]
    compiler = shutil.which("ISCC.exe") or next(
        (
            p
            for p in [
                Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe",
                Path(os.environ["LOCALAPPDATA"]) / "Programs/Inno Setup 6/ISCC.exe",
            ]
            if p.is_file()
        ),
        None,
    )
    if compiler:
        subprocess.run(
            [str(compiler), str(ROOT / "packaging/AnchorHop.iss")], check=True
        )
        binaries.append(REL / (NAME + "-setup.exe"))
    else:
        print("ISCC unavailable")
    (REL / "SHA256SUMS.txt").write_text(
        "".join(f"{sha(p)}  {p.name}\n" for p in binaries), encoding="ascii"
    )


if __name__ == "__main__":
    main()
