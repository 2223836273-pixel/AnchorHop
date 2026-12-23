"""Per-user shell integration. Never pin, execute or resolve a link via Shell."""

import os
import sys
import tempfile
import uuid
from pathlib import Path

import pythoncom
from win32com.propsys import propsys, pscon
from win32com.shell import shell

APP_ID = "A-run.AnchorHop"


def known_folder(menu=False):
    folder = shell.FOLDERID_Programs if menu else shell.FOLDERID_Desktop
    return Path(shell.SHGetKnownFolderPath(folder, 0, None))


def _owned(path):
    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink,
        None,
        pythoncom.CLSCTX_INPROC_SERVER,
        shell.IID_IShellLink,
    )
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    return store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == APP_ID


def _write(path, target):
    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink,
        None,
        pythoncom.CLSCTX_INPROC_SERVER,
        shell.IID_IShellLink,
    )
    link.SetPath(str(target))
    link.SetWorkingDirectory(str(target.parent))
    link.SetIconLocation(str(target), 0)
    link.SetDescription("AnchorHop · by A-run")
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(
        pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR)
    )
    store.Commit()
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 1)


def manage(action, menu=False):
    pythoncom.CoInitialize()
    try:
        path = known_folder(menu) / "AnchorHop.lnk"
        if path.is_symlink() or (path.exists() and not _owned(path)):
            raise FileExistsError("同名快捷方式不属于 AnchorHop")
        if action == "remove":
            path.unlink(missing_ok=True)
            return
        if action not in ("create", "repair"):
            raise ValueError(action)
        target = Path(sys.executable).resolve(strict=True)
        roots = [tempfile.gettempdir(), os.getenv("TEMP"), os.getenv("TMP")]
        if (
            any(part.startswith("_MEI") for part in target.parts)
            or target.name.lower() != "anchorhop.exe"
            or any(target.is_relative_to(Path(p).resolve()) for p in roots if p)
        ):
            raise ValueError("请从稳定位置启动 AnchorHop.exe")
        tmp = path.with_name(uuid.uuid4().hex + ".lnk")
        try:
            _write(tmp, target)
            if not _owned(tmp):
                raise ValueError("快捷方式校验失败")
            if path.exists() and action == "repair" and _owned(path):
                os.replace(tmp, path)
            else:
                tmp.rename(path)
        finally:
            tmp.unlink(missing_ok=True)
        return path
    finally:
        pythoncom.CoUninitialize()
