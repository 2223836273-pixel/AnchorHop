"""Windows WebView2 integration smoke test. No global input events."""

import json
import subprocess
import sys
import tempfile
import threading
import traceback
from importlib.metadata import version
from pathlib import Path

APP_ID = "A-run.AnchorHop"


def require_edge(renderer):
    if renderer != "edgechromium":
        raise RuntimeError("Install Microsoft Edge WebView2 Runtime")


def probe(root):

    import win32com.client
    from win32com.shell import shell

    shell.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    assert shell.GetCurrentProcessExplicitAppUserModelID() == APP_ID
    print("AppID", APP_ID, "pywebview", version("pywebview"))
    try:
        require_edge("mshtml")
    except RuntimeError:
        print("simulated missing runtime: rejected MSHTML")
    else:
        raise AssertionError()
    print("import webview")
    import logging

    import webview
    from webview.dom import DOMEventHandler

    logging.getLogger("pywebview").setLevel(logging.DEBUG)
    files = [root / "演示 程序.exe", root / "中文 快捷方式.lnk"]
    files[0].touch()
    link = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(files[1]))
    link.TargetPath = str(files[0])
    link.Save()
    assert (
        Path(
            win32com.client.Dispatch("WScript.Shell")
            .CreateShortcut(str(files[1]))
            .TargetPath
        )
        == files[0]
    )
    from types import SimpleNamespace
    from unittest.mock import patch

    from webview import util

    called = threading.Event()
    received = []

    def callback(event):
        received.extend(
            Path(f["pywebviewFullPath"]) for f in event["dataTransfer"]["files"]
        )
        called.set()

    handler = DOMEventHandler(callback, prevent_default=True)
    element = SimpleNamespace(_event_handlers={"drop": [handler.callback]})
    stub = SimpleNamespace(dom=SimpleNamespace(_elements={"zone": element}))
    payload = {
        "nodeId": "zone",
        "event": {
            "type": "drop",
            "dataTransfer": {"files": [{"name": f.name} for f in files]},
        },
    }
    with patch.dict(util._dnd_state, paths=[(f.name, str(f)) for f in files]):
        util.js_bridge_call(stub, "pywebviewEventHandler", payload, "probe")
        assert called.wait(2) and received == files
    print(
        "synthetic Python dispatch: pywebviewFullPath Unicode EXE/LNK OK (not OS drag)"
    )
    if "--dispatch" in sys.argv:
        return 0
    bridge = threading.Event()

    class Bridge:
        def echo(self, x):
            if x == "anchor":
                bridge.set()
            return x

    win = webview.create_window(
        "AnchorHop probe",
        html='<body style="margin:0"><div id="zone" style="height:100vh">AnchorHop test</div></body>',
        js_api=Bridge(),
        width=460,
        height=320,
    )
    status = [1]

    def check():
        try:
            from System import Action

            native = win.native
            require_edge(webview.guilib.renderer)

            def ui(fn):
                result = []

                def run():
                    result.append(fn())

                native.Invoke(Action(run))
                return result[0]

            core = ui(lambda: native.webview.CoreWebView2)
            print(
                "edgechromium",
                ui(lambda: core.Environment.BrowserVersionString),
                "DPI",
                ui(lambda: native.DeviceDpi),
                "DPR",
                win.evaluate_js("devicePixelRatio"),
            )
            win.run_js("pywebview.api.echo('anchor')")
            assert bridge.wait(3)
            print("bridge OK")
            got = threading.Event()
            paths = []

            def drop(e):
                paths.extend(
                    f.get("pywebviewFullPath") for f in e["dataTransfer"]["files"]
                )
                got.set()

            zone = win.dom.get_element("#zone")
            zone.events.dragover += DOMEventHandler(
                lambda e: None, prevent_default=True
            )
            zone.events.drop += DOMEventHandler(drop, prevent_default=True)
            data = dict(items=[], files=list(map(str, files)), dragOperationsMask=1)
            for kind in ("dragEnter", "dragOver", "drop"):
                msg = json.dumps(dict(type=kind, x=50, y=50, data=data))
                task = ui(
                    lambda: core.CallDevToolsProtocolMethodAsync(
                        "Input.dispatchDragEvent", msg
                    )
                )
                assert task.Wait(3000)
            assert got.wait(4), "drop not received"
            print("CDP drop", [Path(p).suffix if p else None for p in paths])
            assert list(map(Path, paths)) == files
            print("full paths match + shortcut target OK")
            status[0] = 0
        except Exception:
            traceback.print_exc()
        finally:
            win.destroy()

    def shown():
        import time

        from System import Action

        print("shown", webview.guilib.renderer)

        def report():
            w = win.native.webview
            print(
                "core",
                bool(w.CoreWebView2),
                "DPI",
                win.native.DeviceDpi,
                "src",
                w.Source,
            )
            if w.CoreWebView2:
                print(w.CoreWebView2.Environment.BrowserVersionString)

        time.sleep(7)
        win.native.Invoke(Action(report))

    win.events.shown += shown
    win.events.loaded += check
    print("starting")
    from webview.platforms import winforms

    require_edge(winforms.renderer)
    webview.start(
        gui="edgechromium", private_mode=False, storage_path=str(root / "profile")
    )
    return status[0]


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--child":
        sys.exit(probe(Path(sys.argv[2])))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
        try:
            args = [sys.executable, "-u", __file__, "--child", root]
            if "--dispatch" in sys.argv:
                args.append("--dispatch")
            sys.exit(subprocess.run(args, timeout=45).returncode)
        except subprocess.TimeoutExpired:
            sys.exit("FAIL: WebView2 integration timeout (45s)")
