from __future__ import annotations

import base64
import html
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "dist" / "promo" / "raw"
DOCS_IMG = ROOT / "docs" / "images"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def pick_source(*names: str) -> Path:
    for name in names:
        for base in (RAW_DIR, DOCS_IMG):
            cand = base / name
            if cand.exists():
                return cand
    raise FileNotFoundError(f"Missing screenshot source among: {names}")


def data_uri(path: Path) -> str:
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def single_card_html(
    *,
    width: int,
    height: int,
    theme: str,
    eyebrow: str,
    title: str,
    subtitle: str,
    pills: list[str],
    img_path: Path,
    img_max_h: int,
) -> str:
    is_light = theme == "light"
    bg = (
        "linear-gradient(135deg, #eef5f9 0%, #f8fbfd 52%, #e6f4f1 100%)"
        if is_light
        else "linear-gradient(135deg, #06101e 0%, #0b1f34 54%, #092a3b 100%)"
    )
    grid_rgba = "rgba(15, 23, 42, 0.045)" if is_light else "rgba(148, 163, 184, 0.055)"
    glow1 = "rgba(13, 148, 136, 0.14)" if is_light else "rgba(45, 212, 191, 0.22)"
    glow2 = "rgba(14, 165, 233, 0.12)" if is_light else "rgba(56, 189, 248, 0.16)"
    title_color = "#0f172a" if is_light else "#f8fafc"
    sub_color = "#475569" if is_light else "#94a3b8"
    eyebrow_bg = "rgba(13, 148, 136, 0.10)" if is_light else "rgba(45, 212, 191, 0.12)"
    eyebrow_bd = "rgba(13, 148, 136, 0.28)" if is_light else "rgba(45, 212, 191, 0.34)"
    eyebrow_fg = "#0f766e" if is_light else "#5eead4"
    pill_bg = "rgba(255, 255, 255, 0.86)" if is_light else "rgba(15, 23, 42, 0.72)"
    pill_bd = "rgba(15, 23, 42, 0.12)" if is_light else "rgba(148, 163, 184, 0.22)"
    pill_fg = "#1e293b" if is_light else "#e2e8f0"
    frame_bd = "rgba(15, 23, 42, 0.12)" if is_light else "rgba(148, 163, 184, 0.22)"
    frame_shadow = (
        "0 28px 72px rgba(15, 23, 42, 0.16), 0 8px 24px rgba(15, 23, 42, 0.08)"
        if is_light
        else "0 34px 90px rgba(2, 6, 23, 0.76), 0 0 60px rgba(45, 212, 191, 0.10)"
    )

    pills_html = "".join(f'<span class="pill"><span class="pdot"></span>{html.escape(p)}</span>' for p in pills)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8" /><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{
  width:{width}px;height:{height}px;overflow:hidden;position:relative;
  background:{bg};
  font-family:"Segoe UI","Microsoft YaHei UI",system-ui,sans-serif;
  display:flex;flex-direction:column;align-items:center;justify-content:space-between;
  padding:{int(height*0.042)}px {int(width*0.042)}px {int(height*0.032)}px;
}}
.bg{{
  position:absolute;inset:0;
  background-image:
    radial-gradient(circle at 82% 16%, {glow1}, transparent 42%),
    radial-gradient(circle at 16% 86%, {glow2}, transparent 44%),
    linear-gradient({grid_rgba} 1px, transparent 1px),
    linear-gradient(90deg, {grid_rgba} 1px, transparent 1px);
  background-size:100% 100%,100% 100%,44px 44px,44px 44px;
}}
.header{{
  position:relative;z-index:2;width:100%;max-width:{int(width*0.92)}px;
  display:flex;align-items:flex-end;justify-content:space-between;gap:24px;
}}
.left{{display:flex;flex-direction:column;gap:8px}}
.eyebrow{{
  display:inline-flex;align-items:center;gap:8px;align-self:flex-start;
  background:{eyebrow_bg};border:1px solid {eyebrow_bd};color:{eyebrow_fg};
  padding:5px 14px;border-radius:999px;font-size:14px;font-weight:700;letter-spacing:0.04em;
}}
.dot{{width:8px;height:8px;border-radius:50%;background:#14b8a6;box-shadow:0 0 10px #14b8a6}}
h1{{font-size:{40 if width>=1800 else 34}px;font-weight:800;letter-spacing:-0.02em;color:{title_color};line-height:1.14}}
.sub{{font-size:{17 if width>=1800 else 15}px;color:{sub_color};font-weight:500}}
.pills{{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end;padding-bottom:4px}}
.pill{{
  display:inline-flex;align-items:center;gap:8px;
  background:{pill_bg};border:1px solid {pill_bd};color:{pill_fg};
  padding:8px 14px;border-radius:12px;font-size:14px;font-weight:600;
}}
.pdot{{width:6px;height:6px;border-radius:50%;background:#2dd4bf}}
.stage{{
  position:relative;z-index:2;width:100%;display:flex;align-items:center;justify-content:center;
  flex:1;margin-top:16px;
}}
.frame{{
  border-radius:18px;overflow:hidden;border:1px solid {frame_bd};box-shadow:{frame_shadow};
  background:#0b1220;display:flex;align-items:center;justify-content:center;
}}
.frame img{{display:block;max-height:{img_max_h}px;width:auto;height:auto;max-width:{int(width*0.92)}px}}
</style></head>
<body>
  <div class="bg"></div>
  <div class="header">
    <div class="left">
      <div class="eyebrow"><span class="dot"></span>{html.escape(eyebrow)}</div>
      <h1>{html.escape(title)}</h1>
      <div class="sub">{html.escape(subtitle)}</div>
    </div>
    <div class="pills">{pills_html}</div>
  </div>
  <div class="stage">
    <div class="frame"><img src="{data_uri(img_path)}" alt="preview" /></div>
  </div>
</body></html>"""


def mobile_combo_html(
    *,
    width: int,
    height: int,
    bg_img: Path,
    qr_img: Path,
) -> str:
    pills = ["自动剔除 Windows 规则", "可信局域网 90 秒直传", "内置同网段防火墙放行"]
    pills_html = "".join(f'<span class="pill"><span class="pdot"></span>{html.escape(p)}</span>' for p in pills)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8" /><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{
  width:{width}px;height:{height}px;overflow:hidden;position:relative;
  background:linear-gradient(135deg, #06101e 0%, #0b1f34 54%, #092a3b 100%);
  font-family:"Segoe UI","Microsoft YaHei UI",system-ui,sans-serif;
  display:flex;flex-direction:column;justify-content:space-between;
  padding:38px 66px 32px;
}}
.bg{{
  position:absolute;inset:0;
  background-image:
    radial-gradient(circle at 78% 36%, rgba(45, 212, 191, 0.24), transparent 42%),
    radial-gradient(circle at 18% 82%, rgba(56, 189, 248, 0.16), transparent 44%),
    linear-gradient(rgba(148, 163, 184, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.055) 1px, transparent 1px);
  background-size:100% 100%,100% 100%,44px 44px,44px 44px;
}}
.header{{
  position:relative;z-index:2;display:flex;align-items:flex-end;justify-content:space-between;gap:24px;
}}
.left{{display:flex;flex-direction:column;gap:8px}}
.eyebrow{{
  display:inline-flex;align-items:center;gap:8px;align-self:flex-start;
  background:rgba(45, 212, 191, 0.12);border:1px solid rgba(45, 212, 191, 0.34);color:#5eead4;
  padding:5px 14px;border-radius:999px;font-size:14px;font-weight:700;letter-spacing:0.04em;
}}
.dot{{width:8px;height:8px;border-radius:50%;background:#14b8a6;box-shadow:0 0 10px #14b8a6}}
h1{{font-size:34px;font-weight:800;letter-spacing:-0.02em;color:#f8fafc;line-height:1.14}}
.sub{{font-size:15px;color:#94a3b8;font-weight:500}}
.pills{{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end;padding-bottom:4px}}
.pill{{
  display:inline-flex;align-items:center;gap:8px;
  background:rgba(15, 23, 42, 0.72);border:1px solid rgba(148, 163, 184, 0.22);color:#e2e8f0;
  padding:8px 14px;border-radius:12px;font-size:14px;font-weight:600;
}}
.pdot{{width:6px;height:6px;border-radius:50%;background:#2dd4bf}}
.stage{{
  position:relative;z-index:2;flex:1;margin-top:18px;
  display:flex;align-items:center;justify-content:space-between;gap:28px;
}}
.desktop-wrap{{
  flex:1;border-radius:18px;overflow:hidden;
  border:1px solid rgba(148, 163, 184, 0.20);
  box-shadow:0 28px 70px rgba(2, 6, 23, 0.72);
  opacity:0.94;
}}
.desktop-wrap img{{display:block;width:100%;height:auto;max-height:660px;object-fit:contain}}
.qr-wrap{{
  width:460px;flex-shrink:0;border-radius:20px;overflow:hidden;
  border:1.5px solid rgba(45, 212, 191, 0.42);
  box-shadow:0 32px 84px rgba(2, 6, 23, 0.85), 0 0 54px rgba(45, 212, 191, 0.18);
  background:#0d1522;
}}
.qr-wrap img{{display:block;width:100%;height:auto;max-height:660px;object-fit:contain}}
</style></head>
<body>
  <div class="bg"></div>
  <div class="header">
    <div class="left">
      <div class="eyebrow"><span class="dot"></span>BONUS · LAN QR MOBILE SYNC</div>
      <h1>电脑配好静态 IP，手机一扫直导。</h1>
      <div class="sub">Configure once on Windows, then scan over trusted Wi-Fi with Android FlClash / iOS Clash Mi / Stash.</div>
    </div>
    <div class="pills">{pills_html}</div>
  </div>
  <div class="stage">
    <div class="desktop-wrap"><img src="{data_uri(bg_img)}" alt="Config Center" /></div>
    <div class="qr-wrap"><img src="{data_uri(qr_img)}" alt="LAN QR Dialog" /></div>
  </div>
</body></html>"""


def render_html(html_text: str, out_png: Path, width: int, height: int) -> None:
    if not EDGE.exists():
        raise FileNotFoundError(f"Edge not found at {EDGE}")
    with tempfile.TemporaryDirectory() as td:
        html_file = Path(td) / "card.html"
        html_file.write_text(html_text, encoding="utf-8")
        raw_out = Path(td) / "raw.png"
        cmd = [
            str(EDGE),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={width},{height}",
            f"--screenshot={raw_out}",
            html_file.as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        im = Image.open(raw_out).convert("RGB")
        im.save(out_png, format="PNG", optimize=True)
        if out_png.stat().st_size > 680_000:
            q = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            q.save(out_png, format="PNG", optimize=True)


def main() -> None:
    specs = [
        (
            "showcase-hero-dark.png",
            1920,
            1080,
            single_card_html(
                width=1920,
                height=1080,
                theme="dark",
                eyebrow="ANCHORHOP · WINDOWS COMPANION FOR FLCLASH",
                title="一键配静态 IP，查网络通畅，按应用切节点。",
                subtitle="专为用 Google / Claude / ChatGPT 需要固定静态 IP 的 FlClash 用户打造——告别手改 YAML。",
                pills=["一键配静态 IP", "六段测通畅度", "改软件/网站节点"],
                img_path=pick_source("hero-dark.png"),
                img_max_h=820,
            ),
        ),
        (
            "showcase-hero-light.png",
            1920,
            1080,
            single_card_html(
                width=1920,
                height=1080,
                theme="light",
                eyebrow="ANCHORHOP · WINDOWS COMPANION FOR FLCLASH",
                title="一键配静态 IP，查网络通畅，按应用切节点。",
                subtitle="深浅主题自动跟随系统，随时看清每个软件正在走哪个出口，一键切回固定静态 IP。",
                pills=["一键配静态 IP", "六段测通畅度", "改软件/网站节点"],
                img_path=pick_source("hero-light.png"),
                img_max_h=820,
            ),
        ),
        (
            "showcase-setup.png",
            1600,
            960,
            single_card_html(
                width=1600,
                height=960,
                theme="dark",
                eyebrow="01 · STATIC IP FOR GOOGLE / CLAUDE / AI",
                title="用 AI 要固定静态 IP？告别手改 YAML。",
                subtitle="直接读取本机 FlClash 已有订阅 + 填入静态 IP，一键生成极简双选项卡，并支持按 7 大场景锁定 AI / Google 出口。",
                pills=["离线读取本机订阅", "默认仅 2 个选项卡", "7 大场景锁 AI/Google"],
                img_path=pick_source("setup-scenes-dark.png", "setup-dark.png"),
                img_max_h=740,
            ),
        ),
        (
            "showcase-diagnostics.png",
            1600,
            900,
            single_card_html(
                width=1600,
                height=900,
                theme="dark",
                eyebrow="02 · 6-STEP NETWORK HEALTH CHECK",
                title="网络通不通，六步一眼查清。",
                subtitle="从本机网卡、内核握手、冲突虚拟网卡到中转节点、静态出口与目标网站，逐段测速、直出原因。",
                pills=["01–06 逐段耗时拆解", "自动识别冲突虚拟网卡", "一键复制脱敏诊断"],
                img_path=pick_source("diagnostics-dark.png"),
                img_max_h=670,
            ),
        ),
        (
            "showcase-routing.png",
            1600,
            900,
            single_card_html(
                width=1600,
                height=900,
                theme="dark",
                eyebrow="03 · PER-APP & PER-SITE NODE OVERRIDE",
                title="想改哪个软件或网站的节点，拖进来就改。",
                subtitle="把桌面快捷方式或 .exe 拖入窗口，或直接填域名，单独指定走静态固定出口、普通订阅或直连。",
                pills=["拖入 .exe / .lnk 即加", "支持自定义域名规则", "写入备份与异常回滚"],
                img_path=pick_source("routing-dark.png"),
                img_max_h=670,
            ),
        ),
        (
            "showcase-mobile.png",
            1600,
            900,
            mobile_combo_html(
                width=1600,
                height=900,
                bg_img=pick_source("setup-scenes-dark.png", "setup-dark.png"),
                qr_img=pick_source("qr-mobile-dark.png"),
            ),
        ),
        (
            "showcase-doctor.png",
            1600,
            900,
            single_card_html(
                width=1600,
                height=900,
                theme="dark",
                eyebrow="05 · NETWORK DOCTOR (NEW IN v1.4)",
                title="纯 TUN 丢路由、应用代理失配？一键急救。",
                subtitle="100% 只读全面诊断，覆盖纯 TUN 假 IP 路由缺口、Codex 端口错配、Gemini 代理解析与微软商店双开冲突。",
                pills=["差异预览再确认", "DPAPI 加密备份", "支持一键回滚"],
                img_path=pick_source("doctor-dark.png"),
                img_max_h=670,
            ),
        ),
    ]
    for name, w, h, doc in specs:
        out = DOCS_IMG / name
        render_html(doc, out, w, h)
        im = Image.open(out)
        print(f"{name}: {im.size} | {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
