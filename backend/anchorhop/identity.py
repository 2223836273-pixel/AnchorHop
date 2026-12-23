import ctypes as C
import io
import os
import re
import uuid
from ctypes import wintypes as W
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .live import proc_name
from .rules import Problem

SITES = {}


def local(path):
    s = os.path.expandvars(str(path).strip('"'))
    if (
        not re.match(r"^[A-Za-z]:[\\/]", s)
        or ":" in s[2:]
        or C.windll.kernel32.GetDriveTypeW(s[:2] + "\\") not in (2, 3, 5, 6)
    ):
        return None
    p = Path(s)
    return p if p.is_file() else None


def link_info(p):
    # Query IShellLink without Resolve, execution or network link tracking.
    ole = C.OleDLL("ole32")
    v = C.c_void_p

    def gid(x):
        return (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(x).bytes_le)

    def call(o, i, types, *values):
        fn = C.cast(o, C.POINTER(C.POINTER(v))).contents[i]
        hr = C.WINFUNCTYPE(C.c_long, v, *types)(fn)(o, *values)
        if hr < 0:
            raise ValueError("invalid link")

    obj = v()
    pf = v()
    uninit = False
    try:
        try:
            ole.CoInitializeEx(None, 2)
            uninit = True
        except OSError as e:
            if (e.winerror & 0xFFFFFFFF) != 0x80010106:
                raise
        ole.CoCreateInstance(
            gid("00021401-0000-0000-C000-000000000046"),
            None,
            1,
            gid("000214F9-0000-0000-C000-000000000046"),
            C.byref(obj),
        )
        call(obj, 0, [v, v], gid("0000010b-0000-0000-C000-000000000046"), C.byref(pf))
        call(pf, 5, [W.LPCWSTR, W.DWORD], str(p), 0)
        target = C.create_unicode_buffer(32768)
        ico = C.create_unicode_buffer(32768)
        idx = C.c_int()
        call(obj, 3, [v, C.c_int, v, W.DWORD], target, len(target), None, 4)
        call(obj, 16, [v, C.c_int, v], ico, len(ico), C.byref(idx))
        return target.value, ico.value, idx.value
    finally:
        for ptr in (pf, obj):
            if ptr:
                call(ptr, 2, [])
        if uninit:
            ole.CoUninitialize()


def resolve_file(f):
    p = local(f)
    if not p or p.suffix.lower() not in (".lnk", ".exe"):
        raise Problem("请选择本地的 .lnk 快捷方式或 .exe 程序。")
    exe = p
    icon = p
    index = 0
    title = ""
    if p.suffix.lower() == ".lnk":
        try:
            target, ic, n = link_info(p)
            exe = local(target)
            title = p.stem
            icon = local(ic) if ic else None
            if icon and icon.suffix.lower() in (".exe", ".ico", ".dll"):
                index = n
            else:
                icon = exe
        except Exception:
            exe = None
    if not exe or exe.suffix.lower() != ".exe":
        raise Problem("未找到实际程序。请先打开该软件，再从运行进程里选。")
    if exe.name.lower() in (
        "explorer.exe",
        "cmd.exe",
        "wscript.exe",
        "cscript.exe",
        "rundll32.exe",
        "update.exe",
        "powershell.exe",
        "pwsh.exe",
        "launcher.exe",
        "msiexec.exe",
        "msedge_proxy.exe",
        "chrome_proxy.exe",
        "applicationframehost.exe",
    ):
        raise Problem("这个文件指向通用启动器。请运行目标软件，改用「选运行进程」。")
    return proc_name(exe.name), [str(exe), str(icon), index, title]


def description(p):
    try:
        ver = C.windll.version
        n = ver.GetFileVersionInfoSizeW(str(p), None)
        if not 0 < n < 2000000:
            return ""
        data = C.create_string_buffer(n)
        if not ver.GetFileVersionInfoW(str(p), 0, n, data):
            return ""
        val = C.c_void_p()
        length = W.UINT()

        def get(k):
            return (
                ver.VerQueryValueW(data, k, C.byref(val), C.byref(length))
                and val.value
                and length.value
            )

        langs = []
        if get(r"\VarFileInfo\Translation"):
            words = C.cast(val, C.POINTER(W.WORD))
            langs = [
                "%04x%04x" % (words[2 * i], words[2 * i + 1])
                for i in range(min(8, length.value // 4))
            ]
        for k in ["FileDescription", "ProductName"]:
            for lang in langs + ["040904b0", "080404b0"]:
                if get("\\StringFileInfo\\" + lang + "\\" + k):
                    s = (
                        C.wstring_at(val, length.value)
                        .strip("\0 ")
                        .split("\n")[0]
                        .strip()
                    )
                    if s and len(s) < 64:
                        return re.sub(r"(?i)\.exe$", "", s)
    except Exception:
        pass
    return ""


def exe_image(path, index=0):
    u = C.WinDLL("user32")
    g = C.WinDLL("gdi32")
    H = C.c_void_p
    u.PrivateExtractIconsW.argtypes = [
        W.LPCWSTR,
        C.c_int,
        C.c_int,
        C.c_int,
        H,
        H,
        W.UINT,
        W.UINT,
    ]
    g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = (
        g.SelectObject.restype
    ) = H
    n = 32
    ico = H()
    if (
        u.PrivateExtractIconsW(str(path), index, n, n, C.byref(ico), None, 1, 0) != 1
        or not ico
    ):
        return
    dc = H(g.CreateCompatibleDC(None))
    old = None
    bmp = None
    try:
        header = (C.c_int32 * 10)(40, n, -n, (32 << 16) + 1, 0, 4 * n * n, 0, 0, 0, 0)
        bits = H()
        bmp = H(g.CreateDIBSection(dc, C.byref(header), 0, C.byref(bits), None, 0))
        if not bmp or not bits:
            return
        old = H(g.SelectObject(dc, bmp))
        if not u.DrawIconEx(dc, 0, 0, ico, n, n, 0, None, 3):
            return
        im = Image.frombytes(
            "RGBA", (n, n), C.string_at(bits, n * n * 4), "raw", "BGRA"
        )
        if im.getchannel("A").getbbox():
            return im
        return im.convert("RGB").convert("RGBA")
    finally:
        if old:
            g.SelectObject(dc, old)
        if bmp:
            g.DeleteObject(bmp)
        if dc:
            g.DeleteDC(dc)
        u.DestroyIcon(ico)


@lru_cache(4096)
def site(key):
    key = key.lower().rstrip(".").removesuffix("/32")
    if key.startswith("www."):
        key = key[4:]
    parts = key.split(".")
    for i in range(len(parts) - 1):
        root = ".".join(parts[i:])
        if root in SITES:
            prefix = ".".join(parts[:i])
            return SITES[root] + (" · " + prefix if prefix else ""), root
    try:
        key = key.encode("ascii").decode("idna")
    except Exception:
        pass
    return key, key


def icon_png(path, index=0):
    image = exe_image(path, index)
    if image is None:
        return None
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def process_paths():
    import psutil

    out = {}
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            name = (proc.info.get("name") or "").strip()
            exe = (proc.info.get("exe") or "").strip()
            if name and exe and name.casefold() not in out:
                out[name.casefold()] = exe
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    return out
