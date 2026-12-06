"""把 qrisk 的真实终端输出渲染成 PNG 截图，供 README / 文档引用。

用法：
    python3 -m qrisk <地址> --max-tx 3 > /tmp/term.txt
    python3 scripts/make_screenshot.py /tmp/term.txt figures/terminal_eth.png
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
# 终端截图包含任意中文，必须用完整 CJK 字体（而非图表的子集字体）
CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

BG = (22, 27, 34)
FG = (210, 220, 230)
GREEN = (110, 231, 183)
RED = (255, 118, 117)
YELLOW = (255, 203, 107)
GREY = (130, 145, 160)
HEADER_BG = (35, 43, 54)


def pick_font(size: int):
    for p in (CJK, MONO):
        try:
            if p.endswith(".ttc"):
                return ImageFont.truetype(p, size, index=0)
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


def colorize(line: str) -> tuple[str, tuple]:
    """返回 (清洗后的文本, 颜色)。emoji 用 ASCII 替代以适配字体。"""
    s = line
    s = s.replace("🔴", "●").replace("🟡", "●").replace("🟢", "●").replace("⚪", "●")
    s = s.replace("⚠", "!")
    if "高风险" in s or re.search(r"●.*高风险", s):
        return s, RED
    if "中风险" in s:
        return s, YELLOW
    if "低风险" in s or "未发现公钥暴露证据" in s:
        return s, GREEN
    if s.strip().startswith("$") or s.strip().startswith("qrisk"):
        return s, GREEN
    return s, FG


def render(text: str, out: Path, title: str = "qrisk v0.1") -> None:
    lines = text.rstrip("\n").split("\n")
    font = pick_font(15)
    small = pick_font(13)
    pad = 18
    line_h = 24
    # 用真实像素宽度测量最长行，避免中文/长行被截断
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    max_w = 0
    for l in lines:
        clean, _ = colorize(l)
        bbox = probe.textbbox((0, 0), clean, font=font)
        max_w = max(max_w, bbox[2] - bbox[0])
    width = min(1600, max_w + pad * 2 + 20)
    height = len(lines) * line_h + pad * 2 + 34

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    # 标题栏 + 三个圆点
    draw.rectangle([0, 0, width, 34], fill=HEADER_BG)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        x = 14 + i * 20
        draw.ellipse([x, 12, x + 12, 24], fill=c)
    draw.text((width // 2, 9), title, font=small, fill=GREY, anchor="mt")

    y = 34 + pad
    for line in lines:
        clean, color = colorize(line)
        draw.text((pad, y), clean, font=font, fill=color)
        y += line_h

    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"截图生成: {out}  ({width}x{height})")


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    title = sys.argv[3] if len(sys.argv) > 3 else "qrisk v0.1 — on-chain quantum risk scanner"
    render(src.read_text(encoding="utf-8"), dst, title)
