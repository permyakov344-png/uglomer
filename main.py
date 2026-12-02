"""Угломер: Waveshare RP2040-LCD-1.28 (GC9A01 + QMI8658).

Здесь только железо и логика. Вся отрисовка — в ui.py, поэтому макет
на компьютере (tools/make_screen_mockup.py) рисует ровно то же самое.
"""

import math
import time

from machine import ADC, Pin

from lcd_driver import LCD_1inch28
from imu_qmi8658 import QMI8658
import ui

AVG = 10          # отсчётов в скользящем среднем
SMOOTH = 0.35     # сглаживание показания: меньше — плавнее, но ленивее
FPS = 30          # ограничение кадров, чтобы не жечь батарею
FLASH_FRAMES = 20 # сколько кадров подсвечивать обнуление


if __name__ == "__main__":
    LCD = LCD_1inch28()
    LCD.set_bl_pwm(65535)
    imu = QMI8658()
    vbat = ADC(Pin(29))
    btn = Pin(0, Pin.IN, Pin.PULL_UP)

    bx = [0.0] * AVG
    bz = [0.0] * AVG
    idx = 0
    ref = 0.0
    shown = 0.0
    flash = 0
    prev = 1

    while True:
        t0 = time.ticks_ms()

        # 1. Датчик: X и Z, среднее по AVG отсчётам
        x, _, z = imu.Read_XYZ()
        bx[idx] = x
        bz[idx] = z
        idx = (idx + 1) % AVG
        ax = sum(bx) / AVG
        az = sum(bz) / AVG

        raw = math.degrees(math.atan2(ax, -az))

        # 2. Кнопка GP0 — обнуление в текущем положении
        now = btn.value()
        if prev == 1 and now == 0:
            ref = raw
            flash = FLASH_FRAMES
        prev = now

        angle = raw - ref
        if angle > 180:
            angle -= 360
        elif angle < -180:
            angle += 360

        # 3. Сглаживание для плавной анимации (по кратчайшему пути,
        #    иначе на переходе через ±180 число крутится через весь экран)
        d = angle - shown
        if d > 180:
            d -= 360
        elif d < -180:
            d += 360
        shown += d * SMOOTH
        if shown > 180:
            shown -= 360
        elif shown < -180:
            shown += 360

        # 4. Батарея: делитель ×2 на GP29
        volt = vbat.read_u16() * 3.3 / 65535 * 2

        # 5. Кадр
        ui.draw(LCD, shown, volt, flash)
        LCD.show()
        if flash > 0:
            flash -= 1

        # 6. Держим не больше FPS кадров в секунду
        delay = 1000 // FPS - time.ticks_diff(time.ticks_ms(), t0)
        if delay > 0:
            time.sleep_ms(delay)
