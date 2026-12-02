"""Заливка прошивки и файлов на плату через USB.

    python tools/flash.py --wait          ждать плату, прошить .uf2 и залить файлы
    python tools/flash.py                залить файлы (плата уже в MicroPython)
    python tools/flash.py --fw           прошить .uf2 (плата в режиме BOOT)
    python tools/flash.py --list         что лежит на плате
    python tools/flash.py --only main.py только один файл
    python tools/flash.py --port COM5

Если плата работает и видна как COM-порт, режим загрузчика включается сам
(`mpremote bootloader`). Если порта нет — плату надо перевести в BOOT вручную:
зажать BOOT, подключить USB, отпустить.
"""

import argparse
import ctypes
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


# ─── ПОИСК ──────────────────────────────
def find_port(explicit=None):
    if explicit:
        return explicit
    ports = [p for p in list_ports.comports() if p.vid == RPI_VID]
    if not ports:
        return None
    ports.sort(key=lambda p: 0 if p.pid == 0x0005 else 1)
    return ports[0].device


def find_boot_drive():
    """Диск RPI-RP2 — плата в режиме загрузчика."""
    k32 = ctypes.windll.kernel32
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        root = letter + ":\\"
        if not os.path.exists(root):
            continue
        buf = ctypes.create_unicode_buffer(261)
        try:
            ok = k32.GetVolumeInformationW(ctypes.c_wchar_p(root), buf, 261,
                                           None, None, None, None, 0)
        except OSError:
            continue
        if ok and buf.value.upper() == "RPI-RP2":
            return root
    return None


def wait_for(kind, timeout, quiet=False):
    """Ждёт появления порта или диска. Возвращает значение или None."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        val = find_port() if kind == "port" else find_boot_drive()
        if val:
            return val
        if not quiet:
            print(".", end="", flush=True)
        time.sleep(0.4)
    return None


# ─── MPREMOTE ───────────────────────────
def mpremote(port, *args, check=True):
    cmd = [sys.executable, "-m", "mpremote", "connect", port] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if check and r.returncode != 0:
        print("mpremote не смог:")
        print((r.stdout + r.stderr).strip())
        raise SystemExit(1)
    return r


def copy_files(port, files):
    for name in files:
        src = os.path.join(ROOT, name)
        if not os.path.isfile(src):
            print("  нет файла:", name)
            continue
        print("  %-16s %6d байт" % (name, os.path.getsize(src)))
        mpremote(port, "fs", "cp", src, ":" + name)


def check_boot(port):
    """Soft-reset и чтение вывода: ловим traceback, если main.py упал."""
    try:
        ser = serial.Serial(port, PY_PORT, timeout=0.2)
    except serial.SerialException as e:
        print("Не открыть порт для проверки:", e)
        return True

    with ser:
        ser.write(b"\x03")          # Ctrl-C — остановить программу
        time.sleep(0.3)
        ser.reset_input_buffer()
        ser.write(b"\x04")          # Ctrl-D — soft reset
        time.sleep(1.0)
        data = ser.read(8192)

    text = data.decode("utf-8", "replace")
    bad = "Traceback" in text
    tail = [ln for ln in text.splitlines() if ln.strip()][-6:]
    for ln in tail:
        print("   ", ln)
    return not bad


# ─── ПРОШИВКА .UF2 ──────────────────────
def flash_uf2(drive):
    uf2 = sorted(glob.glob(os.path.join(ROOT, "firmware", "*.uf2")))
    if not uf2:
        print("В firmware/ нет файла .uf2")
        return 1

    src = uf2[0]
    print("Прошивка: %s -> %s" % (os.path.basename(src), drive))
    shutil.copyfile(src, os.path.join(drive, os.path.basename(src)))

    print("Жду перезагрузку", end="", flush=True)
    for _ in range(100):
        time.sleep(0.2)
        if not os.path.exists(drive):
            print(" — готово.")
            return 0
        print(".", end="", flush=True)
    print(" — диск всё ещё на месте.")
    return 1


def enter_bootloader(port):
    """Перевести работающую плату в режим загрузчика."""
    print("Перевожу плату в режим загрузчика...")
    mpremote(port, "bootloader", check=False)
    drive = wait_for("disk", 25)
    if drive:
        print(" диск RPI-RP2:", drive)
    else:
        print("\nДиск RPI-RP2 не появился.")
    return drive


def main():
    ap = argparse.ArgumentParser(description="Заливка угломера на плату")
    ap.add_argument("--port", help="COM-порт (по умолчанию ищется сам)")
    ap.add_argument("--all", action="store_true", help="не используется, оставлен для совместимости")
    ap.add_argument("--only", nargs="+", help="только эти файлы")
    ap.add_argument("--fw", action="store_true", help="прошить MicroPython (.uf2)")
    ap.add_argument("--list", action="store_true", help="показать файлы на плате")
    ap.add_argument("--wait", action="store_true", help="ждать подключения платы")
    ap.add_argument("--auto", action="store_true",
                    help="если плата в режиме BOOT — сначала прошить MicroPython, потом залить файлы")
    ap.add_argument("--timeout", type=int, default=120, help="сколько ждать, секунд")
    ap.add_argument("--no-check", action="store_true", help="не проверять запуск")
    args = ap.parse_args()

    port = find_port(args.port)
    drive = find_boot_drive()

    # ── ждём плату, если её нет ──
    if not port and not drive and args.wait:
        print("Жду плату: USB-порт или диск RPI-RP2 (режим BOOT)", end="", flush=True)
        t0 = time.time()
        while time.time() - t0 < args.timeout and not port and not drive:
            time.sleep(0.4)
            port = find_port(args.port)
            drive = find_boot_drive()
            print(".", end="", flush=True)
        print()

    if args.list:
        if not port:
            print("Плата не найдена (нет COM-порта).")
            return 1
        mpremote(port, "fs", "ls")
        return 0

    # ── прошивка ──
    if args.fw:
        if not drive:
            if not port:
                print("Плата не найдена.")
                print("Зажми BOOT, подключи USB, отпусти — появится диск RPI-RP2.")
                return 1
            drive = enter_bootloader(port)
            if not drive:
                print("Не вышло. Зажми BOOT и переподключи плату вручную.")
                return 1
        if flash_uf2(drive):
            return 1
        print("Жду MicroPython", end="", flush=True)
        port = wait_for("port", 30)
        print()
        if not port:
            print("Плата не появилась как COM-порт. Проверь её и запусти заливку файлов.")
            return 1

    if not port:
        if drive:
            if not args.auto:
                print("Плата в режиме загрузчика (диск RPI-RP2).")
                print("Прошить:  python tools/flash.py --fw")
                return 1
            # плата в BOOT: без MicroPython файлы залить некуда
            if flash_uf2(drive):
                return 1
            print("Жду MicroPython", end="", flush=True)
            port = wait_for("port", 30)
            print()
            if not port:
                print("Плата не появилась как COM-порт.")
                return 1
        else:
            print("Плата не найдена: нет COM-порта с VID 2E8A и нет диска RPI-RP2.")
            print("Проверь кабель (нужен с данными) или запусти с --wait.")
            return 1

    # ── файлы ──
    print("Плата:", port)
    files = args.only or BOARD_FILES
    print("Заливаю %d файл(ов):" % len(files))
    copy_files(port, files)

    if not args.no_check:
        print("Проверяю запуск:")
        if not check_boot(port):
            print("Похоже, main.py упал — смотри traceback выше.")
            return 1

    print("Готово.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
