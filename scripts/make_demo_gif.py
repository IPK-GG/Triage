"""Assemble the captured console frames into a README demo GIF."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FRAMES = ROOT / "sandbox_tmp" / "demo_frames"
OUT = ROOT / "docs" / "demo.gif"
WIDTH = 1000
CAPTION_H = 42

CAPTIONS = {
    "01-runs": "1/7 评测运行：5 个版本，41.4% → 94.8%",
    "02-run": "2/7 v4 Run：94.8%，只剩多订单歧义 6 条",
    "03-trace": "3/7 Trace：失败证据（歧义订单退错）",
    "04-diff": "4/7 Run diff：+53.4 pp（95% CI 不跨 0）",
    "05-playground": "5/7 Playground：真实调用工具并修改世界状态",
    "06-playground-baseline": "6/7 原始版对比：同一请求多退 20 元运费",
    "07-report": "7/7 报告：可复现证据链",
}


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/arial.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> int:
    paths = sorted(FRAMES.glob("*.png"))
    if not paths:
        print(f"no frames under {FRAMES}")
        return 2
    frames: list[Image.Image] = []
    label_font = font(17)
    for path in paths:
        image = Image.open(path).convert("RGB")
        height = int(image.height * WIDTH / image.width)
        image = image.resize((WIDTH, height), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (WIDTH, height + CAPTION_H), (11, 15, 20))
        canvas.paste(image, (0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.text((16, height + 10), CAPTIONS.get(path.stem, path.stem), fill=(229, 231, 235), font=label_font)
        frames.append(canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=256))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=1600,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB, {len(frames)} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
