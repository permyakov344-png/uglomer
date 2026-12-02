"""Макет интерфейса: рисует ui.draw() на картинке вместо экрана.

Используется тот же код, что на плате, поэтому картинка совпадает с экраном.
На компьютере нет модуля framebuf, поэтому ui.py сам переходит на
поштучную отрисовку — результат тот же.

Запуск:  python tools/make_screen_mockup.py
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import ui  # noqa: E402

W = H = 240


def to_rgb(v):
    """RGB565 -> RGB888 с учётом BGR-панели (в rgb() каналы уже переставлены)."""
    r = (v >> 11) & 0x1F
    g = (v >> 5) & 0x3F
    b = v & 0x1F
    return (b * 255 // 31, g * 255 // 63, r * 255 // 31)


class FakeFB:
    """Повторяет ту часть API framebuf, которой пользуется ui.py."""

    def __init__(self):
        self.img = Image.new("RGB", (W, H), (0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def fill(self, color):
        self.d.rectangle((0, 0, W - 1, H - 1), fill=to_rgb(color))

    def fill_rect(self, x, y, w, h, color):
        if w <= 0 or h <= 0:
            return
        self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=to_rgb(color))

    def ellipse(self, x, y, xr, yr, color, f=True):
        box = (x, y, x + 2 * xr, y + 2 * yr)
        if f:
            self.d.ellipse(box, fill=to_rgb(color))
        else:
            self.d.ellipse(box, outline=to_rgb(color))


def render(angle, volt, flash):
    fb = FakeFB()
    ui.draw(fb, angle, volt, flash)
    # круглый экран: за пределами окружности ничего не видно
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, W - 1, H - 1), fill=255)
    out = Image.new("RGB", (W, H), (0, 0, 0))
    out.paste(fb.img, (0, 0), mask)
    return out


def bezel(img, k):
    size = W * k
    pad = 14 * k // 3
    frame = Image.new("RGB", (size + 2 * pad, size + 2 * pad), (14, 14, 16))
    ImageDraw.Draw(frame).ellipse((0, 0, frame.width - 1, frame.height - 1),
                                  fill=(28, 28, 32))
    frame.paste(img, (pad, pad))
    return frame


def caption(img, text, font):
    canvas = Image.new("RGB", (img.width, img.height + 46), (14, 14, 16))
    canvas.paste(img, (0, 0))
    d = ImageDraw.Draw(canvas)
    tw = d.textlength(text, font=font)
    d.text(((img.width - tw) / 2, img.height + 10), text, font=font, fill=(168, 168, 176))
    return canvas


def main():
    out_dir = os.path.join(ROOT, "docs", "screens")
    os.makedirs(out_dir, exist_ok=True)

    font_path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf")
    font = ImageFont.truetype(font_path, 26)

    scenes = [
        ("01-nol", 0.0, 4.05, 0, "0.0° — зелёный, ноль выставлен"),
        ("02-ugol", 12.3, 4.05, 0, "12.3° — белый, рабочий диапазон"),
        ("03-naklon", 47.8, 3.10, 0, "47.8° — красный, большой наклон"),
        ("04-obnulenie", 0.0, 4.05, 20, "Нажали GP0 — кольцо вспыхнуло"),
    ]

    tiles = []
    for name, angle, volt, flash, text in scenes:
        img = bezel(render(angle, volt, flash).resize((W * 3, H * 3), Image.NEAREST), 3)
        img.save(os.path.join(out_dir, name + ".png"))
        tiles.append(caption(img, text, font))
        print("OK docs/screens/%s.png" % name)

    # общая картинка: первые три состояния в ряд
    row = tiles[:3]
    gap = 24
    total_w = sum(t.width for t in row) + gap * (len(row) - 1)
    sheet = Image.new("RGB", (total_w, max(t.height for t in row)), (14, 14, 16))
    x = 0
    for t in row:
        sheet.paste(t, (x, 0))
        x += t.width + gap
    sheet.save(os.path.join(ROOT, "docs", "interfeys.png"))
    print("OK docs/interfeys.png  %dx%d" % sheet.size)


if __name__ == "__main__":
    main()
