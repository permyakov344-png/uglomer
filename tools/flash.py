"""Заливка прошивки и файлов на плату через USB.

    python tools/flash.py            залить файлы программы (что изменилось)
    python tools/flash.py --all      залить все файлы принудительно
    python tools/flash.py --fw       прошить MicroPython (.uf2), плата в BOOT
    python tools/flash.py --list     что лежит на плате
    python tools/flash.py --port COM5

Плата должна быть подключена USB-кабелем с передачей данных.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    print("Нет pyserial: python -m pip install pyserial")
    raise SystemExit(1)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Файлы, которые должны лежать на плате
BOARD_FILES = [
    "main.py",
    "ui.py",
    "ui_font.py",
    "lcd_driver.py",
    "imu_qmi8658.py",
    "courier20.py",
    "boolpalette.py",
]

RPI_VID = 0x2E8A          # Raspberry Pi
PY_PORT = 115200


# ─── ПОИСК ПЛАТЫ ────────────────────────
def find_port(explicit=None):
    if explicit:
        return explicit
    ports = [p for p in list_ports.comports() if p.vid == RPI_VID]
    if not ports:
        return None
    # MicroPython REPL обычно PID 0x0005; в BOOT-режиме плата портом не видна
    ports.sort(key=lambda p: 0 if p.pid == 0x0005 else 1)
    return ports[0].device


def find_boot_drive():
    """Диск RPI-RP2 — плата в режиме загрузчика."""
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        path = "%s:\\" % letter
        if os.path.exists(path):
            try:
                if "RPI-RP2" in (os.path.splitdrive(path)[0] or "").upper():
                    return path
            except OSError:
                pass
    # надёжнее: искать по метке тома через powershell
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Volume | Where-Object FileSystemLabel -eq 'RPI-RP2' | "
             "Select-Object -ExpandProperty DriveLetter"],
            capture_output=True, text=True, timeout=20)
        letter = out.stdout.strip().splitlines()
        if letter:
            return letter[0].strip() + ":\\"
    except Exception:
        pass
    return None


# ─── MPREMOTE ───────────────────────────
def mpremote(port, *args, check=True):
    cmd = [sys.executable, "-m", "mpremote", "connect", port] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        print("mpremote не смог:")
        print((r.stdout + r.stderr).strip())
        raise SystemExit(1)
    return r


def copy_files(port, files, force):
    total = 0
    for name in files:
        src = os.path.join(ROOT, name)
        if not os.path.isfile(src):
            print("  нет файла:", name)
            continue
        size = os.path.getsize(src)
        print("  %-16s %6d байт" % (name, size))
        mpremote(port, "fs", "cp", src, ":" + name)
        total += size
    return total


# ─── ПРОВЕРКА ПОСЛЕ ЗАЛИВКИ ─────────────
def check_boot(port):
    """Soft-reset и чтение вывода: ловим traceback, если main.py упал."""
    try:
        ser = serial.Serial(port, PY_PORT, timeout=0.2)
    except serial.SerialException as e:
        print("Не открыть порт для проверки:", e)
        return False

    with ser:
        ser.write(b"\x03")          # Ctrl-C — остановить текущую программу
        time.sleep(0.3)
        ser.reset_input_buffer()
        ser.write(b"\x04")          # Ctrl-D — soft reset
        time.sleep(0.8)
        data = ser.read(8192)

    text = data.decode("utf-8", "replace")
    bad = "Traceback" in text
    tail = [ln for ln in text.splitlines() if ln.strip()][-6:]
    for ln in tail:
        print("   ", ln)
    return not bad


# ─── ПРОШИВКА .UF2 ──────────────────────
def flash_firmware():
    drive = find_boot_drive()
    if not drive:
        print("Плата не в режиме загрузчика.")
        print("Зажми BOOT и подключи USB (или BOOT+RESET), затем повтори.")
        return 1

    uf2 = sorted(glob.glob(os.path.join(ROOT, "firmware", "*.uf2")))
    if not uf2:
        print("В firmware/ нет файла .uf2")
        return 1

    src = uf2[0]
    print("Копирую %s -> %s" % (os.path.basename(src), drive))
    dst = os.path.join(drive, os.path.basename(src))
    shutil.copyfile(src, dst)

    print("Жду перезагрузку платы", end="", flush=True)
    for _ in range(100):
        time.sleep(0.2)
        if not os.path.exists(drive):
            print(" — готово.")
            return 0
        print(".", end="", flush=True)
    print(" — диск всё ещё на месте, проверь плату.")
    return 1


def main():
    ap = argparse.ArgumentParser(description="Заливка угломера на плату")
    ap.add_argument("--port", help="COM-порт (по умолчанию ищется сам)")
    ap.add_argument("--all", action="store_true", help="залить все файлы")
    ap.add_argument("--only", nargs="+", help="только эти файлы")
    ap.add_argument("--fw", action="store_true", help="прошить MicroPython (.uf2)")
    ap.add_argument("--list", action="store_true", help="показать файлы на плате")
    ap.add_argument("--no-check", action="store_true", help="не проверять запуск")
    args = ap.parse_args()

    if args.fw:
        return flash_firmware()

    port = find_port(args.port)
    if not port:
        print("Плата не найдена: нет COM-порта с VID 2E8A.")
        if find_boot_drive():
            print("Зато есть диск RPI-RP2 — плата в режиме загрузчика.")
            print("Прошить прошивку:  python tools/flash.py --fw")
        else:
            print("Проверь кабель (нужен с данными, не «только зарядка») и порт.")
        return 1

    print("Плата:", port)

    if args.list:
        mpremote(port, "fs", "ls")
        return 0

    files = args.only or BOARD_FILES
    print("Заливаю %d файл(ов):" % len(files))
    copy_files(port, files, args.all)

    if not args.no_check:
        print("Проверяю запуск:")
        if not check_boot(port):
            print("Похоже, main.py упал — смотри traceback выше.")
            return 1

    print("Готово.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
