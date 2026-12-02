"""Генерирует ui_font.py — сглаженный (4 бита на пиксель) шрифт для дисплея.

Обычный bitmap-шрифт даёт рваные края и «квадратные» цифры. Здесь глифы
растеризуются из TTF в 16 градаций серого, а на плате они накладываются
через blit с палитрой: 16 уровней → 16 оттенков между фоном и цветом цифр.
Так получается сглаживание без тормозов (blit выполняется на C).

Запуск:  python tools/make_font.py
"""

import os

from PIL import Image, ImageDraw, ImageFont

CHARS = "0123456789.-"
FONT_FILE = "seguisb.ttf"   # Segoe UI Semibold
TARGET_H = 62               # высота цифры в пикселях
CANVAS_H = 64
SUPERSAMPLE = 4             # рисуем крупно и уменьшаем — так ровнее края


def load_font(size):
    path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", FONT_FILE)
    return ImageFont.truetype(path, size)


def fit_size():
    """Подбирает кегль так, чтобы высота '0' была ровно TARGET_H."""
    probe = load_font(200)
    bbox = probe.getbbox("0")
    h = bbox[3] - bbox[1]
    return max(8, round(200 * TARGET_H / h))


def render(ch, font, size):
    """Возвращает (width, bytes) — глиф в GS4_HMSB, выровнен по верху цифры."""
    # верх цифры '0' принимаем за y = 0, чтобы все глифы стояли на одной базе
    ref_top = font.getbbox("0")[1]

    canvas_w = size * 2
    img = Image.new("L", (canvas_w * SUPERSAMPLE, CANVAS_H * SUPERSAMPLE), 0)
    d = ImageDraw.Draw(img)
    d.text((0, -ref_top * SUPERSAMPLE), ch, font=load_font(size * SUPERSAMPLE), fill=255)
    img = img.resize((canvas_w, CANVAS_H), Image.LANCZOS)

    px = img.load()
    # горизонтальная обрезка по чернилам
    left, right = None, None
    for x in range(canvas_w):
        if any(px[x, y] > 8 for y in range(CANVAS_H)):
            if left is None:
                left = x
            right = x
    if left is None:                      # пустой глиф
        return 6, bytes(CANVAS_H * 3)

    w = right - left + 1
    stride = (w + 1) // 2
    buf = bytearray(stride * CANVAS_H)
    for y in range(CANVAS_H):
        for x in range(w):
            v = px[left + x, y] * 15 // 255
            if x & 1:
                buf[y * stride + (x >> 1)] |= v
            else:
                buf[y * stride + (x >> 1)] |= v << 4
    return w, bytes(buf)


def main():
    size = fit_size()
    font = load_font(size)

    parts, index, offset = [], {}, 0
    for ch in CHARS:
        w, data = render(ch, font, size)
        index[ch] = (offset, w)
        parts.append(data)
        offset += len(data)
        print("%r  ширина %2d  %5d байт" % (ch, w, len(data)))

    blob = b"".join(parts)
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    lines = [
        "# Автоматически сгенерировано tools/make_font.py — руками не править.",
        "# Шрифт: %s, кегль %d, высота %d px, 16 уровней сглаживания." % (FONT_FILE, size, TARGET_H),
        "",
        "H = %d" % CANVAS_H,
        "SIZE = %d" % size,
        "",
        "_IDX = {",
    ]
    for ch, (off, w) in index.items():
        lines.append("    %r: (%d, %d)," % (ch, off, w))
    lines.append("}")
    lines.append("")
    lines.append("_DATA = bytes.fromhex(")
    hexstr = blob.hex()
    for i in range(0, len(hexstr), 64):
        lines.append('    "%s"' % hexstr[i:i + 64])
    lines.append(")")
    lines.append("")
    lines.append("")
    lines.append("def get(ch):")
    lines.append('    """(memoryview, width) для символа; для неизвестного — пробел."""')
    lines.append("    off, w = _IDX.get(ch, _IDX['.'])")
    lines.append("    stride = (w + 1) // 2")
    lines.append("    return memoryview(_DATA)[off:off + stride * H], w")
    lines.append("")

    out = os.path.join(root, "ui_font.py")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))

    print("\nOK %s  (%d глифов, %.1f КБ)" % (out, len(CHARS), len(blob) / 1024))


if __name__ == "__main__":
    main()
