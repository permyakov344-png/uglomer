"""Отрисовка интерфейса угломера.

Всё рисование — здесь, отдельно от железа: тот же код используют и плата
(main.py), и генератор картинок для документации (tools/make_screen_mockup.py).
Поэтому макет на компьютере совпадает с экраном.

Стиль: только круглые формы — кольцо, дуга, точки, сглаженные цифры.
Прямых углов и прямоугольных рамок нет.

Панель GC9A01 в этом модуле работает в BGR (MADCTL = 0x98), поэтому красный
и синий каналы переставлены: см. rgb().
"""

import math

try:                      # на плате есть, на компьютере (в макете) — нет
    import framebuf
except ImportError:       # pragma: no cover
    framebuf = None

import courier20
import ui_font

# ─── ЦВЕТА ──────────────────────────────
# Панель BGR: чтобы на экране был красный, в 565 кладём синий канал.
def rgb(r, g, b):
    return ((b & 0xF8) << 8) | ((g & 0xFC) << 3) | (r >> 3)


BLACK = 0x0000
WHITE = rgb(255, 255, 255)
GREEN = rgb(0, 226, 140)      # мятный
AMBER = rgb(255, 190, 60)
RED = rgb(255, 72, 60)
GRAY = rgb(120, 124, 136)
TRACK = rgb(38, 40, 48)

# ─── ГЕОМЕТРИЯ ──────────────────────────
CX, CY = 120, 120
R_ARC = 106            # радиус шкалы
T_ARC = 6              # толщина шкалы
VIS_MAX = 135          # дуга ±135° соответствует углу ±90°
TEXT_H = 14            # ширина символа courier20
TRACK_DIM = rgb(46, 48, 56)   # приглушённая шкала

_ARC = []
for _a in range(-VIS_MAX, VIS_MAX + 1, 2):
    _r = math.radians(_a)
    _ARC.append((int(CX + R_ARC * math.sin(_r) + 0.5),
                 int(CY - R_ARC * math.cos(_r) + 0.5)))


# ─── ПАЛИТРЫ ДЛЯ СГЛАЖЕННОГО ШРИФТА ─────
def _palette(fg):
    """16 оттенков от фона (0) до цвета (15)."""
    fr, fg_, fb = (fg >> 11) & 0x1F, (fg >> 5) & 0x3F, fg & 0x1F
    out = []
    for i in range(16):
        r = (fr * i + 0) // 15
        g = (fg_ * i + 0) // 15
        b = (fb * i + 0) // 15
        out.append((r << 11) | (g << 5) | b)
    return out


_PAL = {}


def palette(color):
    p = _PAL.get(color)
    if p is None:
        p = _PAL[color] = _palette(color)
    return p


class Glyph:
    """Глиф ui_font, готовый к наложению."""

    def __init__(self, ch):
        data, self.w = ui_font.get(ch)
        self.stride = (self.w + 1) // 2
        self.h = ui_font.H
        self._buf = bytearray(data)
        self._fb = None
        if framebuf is not None and hasattr(framebuf, "GS4_HMSB"):
            self._fb = framebuf.FrameBuffer(self._buf, self.w, self.h,
                                            framebuf.GS4_HMSB)

    def blit(self, fb, x, y, color):
        pal = palette(color)
        if self._fb is not None:
            try:
                fb.blit(self._fb, x, y, -1, pal)
                return
            except Exception:
                # прошивка не умеет blit с палитрой — дальше рисуем вручную
                self._fb = None
        # запасной путь: пиксель за пикселем (медленнее, но работает всегда)
        buf = self._buf
        for row in range(self.h):
            base = row * self.stride
            for i in range(self.w):
                byte = buf[base + (i >> 1)]
                v = (byte & 0x0F) if (i & 1) else (byte >> 4)
                if v:
                    fb.fill_rect(x + i, y + row, 1, 1, pal[v])


_GLYPH = {}


def glyph(ch):
    g = _GLYPH.get(ch)
    if g is None:
        g = _GLYPH[ch] = Glyph(ch)
    return g


# ─── ПРИМИТИВЫ ──────────────────────────
def dot(fb, x, y, r, color):
    fb.ellipse(x - r, y - r, r, r, color, True)


def arc(fb, vis_from, vis_to, color):
    """Дуга от vis_from до vis_to (в градусах, 0 — вверх)."""
    i0 = max(0, min(len(_ARC) - 1, int((vis_from + VIS_MAX) / 2)))
    i1 = max(0, min(len(_ARC) - 1, int((vis_to + VIS_MAX) / 2)))
    if i0 > i1:
        i0, i1 = i1, i0
    r = T_ARC // 2
    for i in range(i0, i1 + 1):
        x, y = _ARC[i]
        dot(fb, x, y, r, color)


def text(fb, x, y, s, color):
    """Мелкий текст шрифтом courier20 (как в прошивке)."""
    for ch in s:
        buf, h, w = courier20.get_ch(ch)
        for row in range(h):
            base = row * 2
            i = 0
            while i < w:
                if buf[base + (i >> 3)] & (1 << (i & 7)):
                    j = i
                    while j + 1 < w and buf[base + ((j + 1) >> 3)] & (1 << ((j + 1) & 7)):
                        j += 1
                    fb.fill_rect(x + i, y + row, j - i + 1, 1, color)
                    i = j + 1
                else:
                    i += 1
        x += TEXT_H


def number(fb, angle, color, cy=CY):
    """Число по центру, сглаженным шрифтом. Возвращает правую границу."""
    s = "{:.1f}".format(angle)
    gaps = len(s) - 1
    total = sum(glyph(c).w for c in s) + gaps
    x = CX - total // 2
    y = cy - ui_font.H // 2
    for i, c in enumerate(s):
        g = glyph(c)
        g.blit(fb, x, y, color)
        x += g.w + 1
    return x - 1, y


# ─── ЭКРАН ──────────────────────────────
def draw(fb, angle, volt, flash):
    """Полный кадр. flash — сколько кадров ещё показывать «ноль выставлен»."""
    a = abs(angle)
    if a < 2.0:
        color = GREEN
    elif a < 45.0:
        color = WHITE
    else:
        color = RED

    vis = max(-VIS_MAX, min(VIS_MAX, angle * (VIS_MAX / 90.0)))

    fb.fill(BLACK)

    # шкала целиком, приглушённо
    arc(fb, -VIS_MAX, VIS_MAX, TRACK_DIM)

    # дуга значения от нуля
    if flash > 0:
        arc(fb, -VIS_MAX, VIS_MAX, GREEN)          # подтверждение обнуления
    elif abs(vis) >= 1:
        arc(fb, 0, vis, color)

    # нулевая метка сверху
    dot(fb, CX, CY - R_ARC, 3, color if a < 2.0 else GRAY)

    # число и знак градуса
    right, top = number(fb, angle, color)
    dx, dy = right + 8, top + 9
    fb.ellipse(dx - 4, dy - 4, 4, 4, color, True)
    fb.ellipse(dx - 2, dy - 2, 2, 2, BLACK, True)

    # напряжение: закруглённая полоска + цифры
    if volt > 3.5:
        vc = GREEN
    elif volt > 3.2:
        vc = AMBER
    else:
        vc = RED
    bw, bh, by = 64, 4, 166
    bx = CX - bw // 2
    fb.fill_rect(bx, by, bw, bh, TRACK)
    frac = max(0.0, min(1.0, (volt - 3.0) / 1.2))
    w = int(bw * frac)
    if w > 0:
        fb.fill_rect(bx, by, w, bh, vc)
        dot(fb, bx + w, by + bh // 2, bh // 2, vc)
        dot(fb, bx, by + bh // 2, bh // 2, vc)

    vt = "{:.2f}V".format(volt)
    text(fb, CX - len(vt) * TEXT_H // 2, 178, vt, GRAY)
