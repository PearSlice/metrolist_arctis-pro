# /// script
# requires-python = ">=3.11"
# dependencies = ["hidapi>=0.14", "pillow>=10"]
# ///
"""Shows what Metrolist plays on the Arctis Nova Pro base station, and controls Metrolist with its wheel.

  setup         save the Metrolist address and token, and choose how to draw
  run           run the bridge (default)
  demo          draw a sample song, without Metrolist
  buttons       print what the base station and headset send
  startup-on    start the .exe with Windows
  startup-off   stop starting it with Windows

Start it with "uv run metrolist_arctis_pro.py <command>", or "metrolist_arctis-pro.exe <command>".
"""

import argparse
import getpass
import hashlib
import http.client
import json
import logging
import logging.handlers
import os
import queue
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import hid
from PIL import Image, ImageDraw, ImageFont

CONFIG = Path.home() / ".metrolist_arctis-pro.toml"
LOG = Path.home() / ".metrolist_arctis-pro.log"
LOG_BYTES = 500_000  # then it becomes .log.1, and a new one starts
DEFAULT_URL = "http://127.0.0.1:8765"
REPOSITORY = "PearSlice/metrolist_arctis-pro"

VENDOR = 0x1038
# Nova Pro Wired, Wired Xbox, Wireless, Wireless Xbox, Wireless Xbox White. Only 0x12E0 has been tested.
PRODUCTS = {0x12CB, 0x12CD, 0x12E0, 0x12E5, 0x225D}
SCREEN, INFO, MEDIA = 0xFFC0, 0xFF00, 0x000C  # HID usage pages
WIDTH, HEIGHT = 128, 64
GG_HEIGHT = 52  # GG accepts 64 as well, but then shows nothing on the Nova Pro Wireless

# Bits of the media button report, and the matching Windows virtual keys.
BUTTONS = {0x01: "toggle", 0x08: "next", 0x10: "previous"}
VIRTUAL_KEYS = {0xB3: "toggle", 0xB0: "next", 0xB1: "previous"}

POLL_SECONDS = 1.0
FRAME_SECONDS = 0.12
GG_FRAME_SECONDS = 0.11  # GG needs about 0.1 seconds for each picture
GG_REPEAT_SECONDS = 5  # GG drops an app that sends nothing for 15 seconds
GG_RETRY_SECONDS = 10
PAUSED_SCREEN_SECONDS = 60  # then the normal screen comes back, which also limits OLED burn-in
BASE_STATION_IN_USE_SECONDS = 3  # leave the screen alone after the volume is changed
WHEEL_QUIET_SECONDS = 0.6  # notches closer together than this are one turn


# --- Messages ----------------------------------------------------------------

logger = logging.getLogger("metrolist_arctis-pro")
logger.setLevel(logging.INFO)
logger.propagate = False
logger.addHandler(logging.NullHandler())


def say(message):
    """Prints a message, and writes it to the log file if there is one."""
    print(message, flush=True)
    logger.info(message)


def start_log():
    """Also writes messages and crashes to a file. The program works without it."""
    try:
        handler = logging.handlers.RotatingFileHandler(LOG, maxBytes=LOG_BYTES, backupCount=1, encoding="utf-8")
    except OSError as error:
        print(f"Cannot write the log file: {error}", flush=True)
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)

    def on_crash(kind, error, trace):
        logger.error("Crashed", exc_info=(kind, error, trace))
        sys.__excepthook__(kind, error, trace)

    sys.excepthook = on_crash
    threading.excepthook = lambda crash: on_crash(crash.exc_type, crash.exc_value, crash.exc_traceback)


def stop_log():
    for handler in logger.handlers[:]:
        if isinstance(handler, logging.FileHandler):
            logger.removeHandler(handler)
            handler.close()


# --- Metrolist ---------------------------------------------------------------


class Metrolist:
    def __init__(self, url, token):
        self.base = url.rstrip("/") + "/api/v1/"
        self.token = token

    def call(self, operation, **arguments):
        request = urllib.request.Request(
            self.base + operation,
            data=json.dumps(arguments).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=4) as response:
            return json.loads(response.read() or b"{}")


class Player:
    """The last known state of Metrolist, shared between threads."""

    def __init__(self, api):
        self.api = api
        self.commands = queue.Queue()
        self.song = None
        self.playing = False
        self.position = 0.0
        self.duration = 0
        self.updated = time.monotonic()
        self.active = time.monotonic()  # last time something played or changed
        self.problem = None

    def controllable(self):
        return self.song is not None

    def elapsed(self):
        extra = time.monotonic() - self.updated if self.playing else 0
        position = self.position + extra
        return min(position, self.duration) if self.duration else position

    def apply(self, state):
        song = state.get("song")
        playing = bool(state.get("is_playing"))
        if playing or song != self.song or playing != self.playing:
            self.active = time.monotonic()
        self.position = state.get("position_seconds") or 0
        self.duration = state.get("duration_seconds") or (song or {}).get("duration_seconds") or 0
        self.updated = time.monotonic()
        self.playing = playing
        self.song = song

    def report(self, problem):
        if problem != self.problem:
            say(problem or "Connected to Metrolist.")
            self.problem = problem

    def run(self):
        self.problem = ""  # so that the first success is printed
        while True:
            try:
                command = self.commands.get(timeout=POLL_SECONDS)
            except queue.Empty:
                command = None
            try:
                if command:
                    self.api.call("playback_control", action=command)
                    self.active = time.monotonic()
                    time.sleep(0.25)
                self.apply(self.api.call("now_playing"))
                self.report(None)
            except urllib.error.HTTPError as error:
                self.song = None
                self.report(
                    "Metrolist rejected the token. Run setup again."
                    if error.code == 401
                    else f"Metrolist answered with error {error.code}."
                )
                time.sleep(4)
            except (OSError, ValueError) as error:
                self.song = None
                self.report(f"Cannot reach Metrolist: {error}")
                time.sleep(4)


# --- Drawing -----------------------------------------------------------------


def load_font(names, size):
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


LATIN = ["segoeui.ttf", "DejaVuSans.ttf"]
CJK = ["YuGothM.ttc", "msyh.ttc", "malgun.ttf", *LATIN]
FONTS = {}


def font_for(text, size):
    cjk = any(ord(c) >= 0x2E80 for c in text)
    if (cjk, size) not in FONTS:
        FONTS[cjk, size] = load_font(CJK if cjk else LATIN, size)
    return FONTS[cjk, size]


def draw_line(image, y, height, text, size, tick, step=2, room=WIDTH):
    """Draws one line of text, scrolling it when it is too wide."""
    font = font_for(text, size)
    width = int(font.getlength(text))
    strip = Image.new("1", (room, height))
    draw = ImageDraw.Draw(strip)
    if width <= room:
        draw.text((0, 0), text, font=font, fill=1)
    else:
        loop = width + 24
        offset = max(0, tick % (loop // step + 16) - 16) * step  # rest at the start of each round
        draw.text((-offset, 0), text, font=font, fill=1)
        draw.text((loop - offset, 0), text, font=font, fill=1)
    image.paste(strip, (0, y))


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def draw_time_of_day(image, y):
    """Draws the clock at the right, and returns the room that is left for the text before it."""
    now = time.strftime("%H:%M")
    font = font_for(now, 13)
    left = WIDTH - 1 - int(font.getlength(now))
    ImageDraw.Draw(image).text((left, y), now, font=font, fill=1)
    return left - 6


def render(song, playing, elapsed, duration, tick=0):
    image = Image.new("1", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    room = draw_time_of_day(image, 2)  # on the baseline of the larger title
    draw_line(image, 0, 22, song.get("title") or "Unknown title", 15, tick, room=room)
    draw_line(image, 22, 17, song.get("artists") or "", 12, tick)
    if playing:
        draw.polygon([(1, 46), (1, 54), (8, 50)], fill=1)
    else:
        draw.rectangle((1, 46, 3, 54), fill=1)
        draw.rectangle((6, 46, 8, 54), fill=1)
    times = clock(elapsed) + (f" / {clock(duration)}" if duration else "")
    font = font_for(times, 11)
    draw.text((WIDTH - 3 - font.getlength(times), 42), times, font=font, fill=1)
    if duration:
        draw.rectangle((0, 59, WIDTH - 1, 63), outline=1)
        draw.rectangle((0, 59, int((WIDTH - 1) * min(elapsed / duration, 1)), 63), fill=1)
    return image


def render_simple(song, elapsed, duration, tick=0):
    """Artist, time of day, title and a thin progress bar, for SteelSeries GG."""
    image = Image.new("1", (WIDTH, GG_HEIGHT))
    room = draw_time_of_day(image, 0)
    draw_line(image, 0, 18, song.get("artists") or "", 13, tick, step=1, room=room)
    draw_line(image, 19, 26, song.get("title") or "Unknown title", 18, tick, step=1)
    if duration:
        draw = ImageDraw.Draw(image)
        draw.line((0, GG_HEIGHT - 2, WIDTH - 1, GG_HEIGHT - 2), fill=1)
        draw.rectangle((0, GG_HEIGHT - 3, int((WIDTH - 1) * min(elapsed / duration, 1)), GG_HEIGHT - 1), fill=1)
    return image


# --- Base station ------------------------------------------------------------


def open_device(usage_page):
    for info in hid.enumerate(VENDOR):
        if info["product_id"] in PRODUCTS and info["usage_page"] == usage_page:
            device = hid.device()
            device.open_path(info["path"])
            return device
    raise OSError("Base station not found")


def encode(image):
    """Turns a 128x64 image into two feature reports of 64 columns each."""
    pixels = image.load()
    reports = []
    for left in (0, 64):
        report = bytearray(1024)
        report[:6] = bytes([0x06, 0x93, left, 0, 64, HEIGHT])
        for x in range(64):
            for y in range(HEIGHT):
                if pixels[left + x, y]:
                    bit = x * HEIGHT + y
                    report[6 + bit // 8] |= 1 << (bit % 8)
        reports.append(bytes(report))
    return reports


class Wheel:
    """Turns ChatMix movements into commands. Pressing the wheel switches it between volume and ChatMix."""

    CENTER = 100

    def __init__(self):
        self.balance = 0
        self.last_notch = float("-inf")

    def turn(self, game, chat):
        """Returns a command for the first notch of a turn, otherwise None."""
        now = time.monotonic()
        balance = chat - game
        step = balance - self.balance
        self.balance = balance
        if not step:
            return None
        first = now - self.last_notch > WHEEL_QUIET_SECONDS
        self.last_notch = now
        if not first:
            return None
        return "next" if step > 0 else "toggle"  # right or left

    def needs_center(self):
        """True after a turn has ended away from the center, so that it never reaches the end of the scale."""
        return self.balance != 0 and time.monotonic() - self.last_notch > WHEEL_QUIET_SECONDS


class Screen:
    def __init__(self):
        self.chatmix = False
        self.device = None
        self.last = None

    def show(self, image):
        data = image.tobytes()
        if data == self.last:
            return
        if self.device is None:
            self.device = open_device(SCREEN)
        for report in encode(image):
            if self.device.send_feature_report(report) < 0:
                raise OSError("The base station did not accept the picture")
        self.last = data

    def command(self, *data):
        if self.device is None:
            self.device = open_device(SCREEN)
        if self.device.write(bytes([0x06, *data]).ljust(64, b"\0")) < 0:
            raise OSError("The base station did not accept a command")

    def center(self):
        self.command(0x45, Wheel.CENTER, Wheel.CENTER)

    def set_chatmix(self, on):
        """ChatMix mode makes the wheel report its turns. The balance is centered before it is turned off."""
        if on == self.chatmix:
            return
        if on:
            self.command(0x49, 1)
        else:
            self.center()
            self.command(0x49, 0)
        self.chatmix = on

    def release(self):
        """Gives the screen back to the base station."""
        if self.last is not None and self.device is not None:
            self.device.write(bytes([0x06, 0x95]) + bytes(62))
        self.last = None

    def restore(self):
        """Asks for the normal screen, whoever drew on it."""
        self.command(0x95)
        self.last = None

    def reset(self):
        if self.device is not None:
            self.device.close()
        self.device = self.last = None
        self.chatmix = False


class GG:
    """Draws through SteelSeries GG, which accepts everything and does not report whether it is shown."""

    GAME, EVENT = "METROLIST", "SONG"
    ADDRESS = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "SteelSeries/SteelSeries Engine 3/coreProps.json"

    def __init__(self):
        self.base = None
        self.count = 0
        self.last = None
        self.sent = self.tried = float("-inf")
        self.drawing = False
        self.connected = None

    def call(self, operation, **arguments):
        request = urllib.request.Request(
            self.base + operation,
            data=json.dumps({"game": self.GAME, **arguments}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=4) as response:
            response.read()

    def connect(self):
        """Finds GG, whose address changes each time it starts, and adds Metrolist to its apps."""
        self.base = f"http://{json.loads(self.ADDRESS.read_text(encoding='utf-8'))['address']}/"
        self.call("game_metadata", game_display_name="Metrolist", developer="PearSlice")
        blank = {"has-text": False, "image-data": [0] * (WIDTH * GG_HEIGHT // 8)}
        handler = {"device-type": f"screened-{WIDTH}x{GG_HEIGHT}", "zone": "one", "mode": "screen", "datas": [blank]}
        self.call("bind_game_event", event=self.EVENT, value_optional=True, handlers=[handler])

    def send(self, image):
        self.count = (self.count + 1) % 100  # a new value each time, so that GG does not skip it
        frame = {f"image-data-{WIDTH}x{GG_HEIGHT}": list(image.tobytes())}
        self.call("game_event", event=self.EVENT, data={"value": self.count, "frame": frame})

    def report(self, connected):
        if connected != self.connected:
            say(
                "Drawing through SteelSeries GG."
                if connected
                else f"SteelSeries GG is not answering, so drawing over USB. Trying GG every {GG_RETRY_SECONDS} seconds."
            )
        self.connected = connected

    def show(self, image):
        """Returns False when GG cannot be reached, so that the picture can be drawn over USB instead."""
        now = time.monotonic()
        if not self.connected and now - self.tried < GG_RETRY_SECONDS:
            return False
        data = image.tobytes()
        if self.connected and data == self.last and now - self.sent < GG_REPEAT_SECONDS:
            return True
        try:
            if not self.connected:
                self.tried = now
                self.connect()
            self.send(image)
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            self.report(False)
            self.drawing = False
            self.tried = time.monotonic()
            return False
        self.report(True)
        self.last, self.sent, self.drawing = data, now, True
        return True

    def stop(self):
        self.call("stop_game")

    def release(self):
        """Stops drawing. Returns True if GG was drawing until now."""
        was_drawing, self.drawing, self.last = self.drawing, False, None
        if was_drawing:
            try:
                self.stop()
            except (OSError, http.client.HTTPException):
                pass
        return was_drawing

    def remove(self):
        """Takes Metrolist out of the list of apps in GG."""
        self.call("remove_game")


def read_reports(usage_page, handle):
    """Passes every report to handle, and reconnects when the base station is unplugged."""
    while True:
        device = None
        try:
            device = open_device(usage_page)
            while True:
                report = device.read(64, 1000)
                if report:
                    handle(report)
        except OSError:
            time.sleep(2)
        finally:
            if device is not None:
                device.close()


class HeadsetPresses:
    """Remembers button presses, so that Windows does not act on the same press as well."""

    def __init__(self):
        self.changed = threading.Condition()
        self.times = {}

    def add(self, action):
        with self.changed:
            self.times[action] = time.monotonic()
            self.changed.notify_all()

    def take(self, action, wait=0.05):
        """True if the headset sent this action just now. The key can arrive slightly before the report."""

        def recent():
            return time.monotonic() - self.times.get(action, -1) < 0.3

        with self.changed:
            found = self.changed.wait_for(recent, wait)
            if found:
                del self.times[action]
            return found


def swallow_keys(presses, player):
    """Hides the headset's media keys from Windows while Metrolist handles them. Keyboards keep working."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    result = ctypes.c_ssize_t
    procedure = ctypes.WINFUNCTYPE(result, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, procedure, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = result
    hidden = set()

    @procedure
    def on_key(code, message, details):
        if code == 0:
            key = ctypes.cast(details, ctypes.POINTER(wintypes.DWORD))[0]
            action = VIRTUAL_KEYS.get(key)
            if action:
                if message in (0x0101, 0x0105):  # key up
                    if key in hidden:
                        hidden.discard(key)
                        return 1
                elif player.controllable() and presses.take(action):
                    hidden.add(key)
                    return 1
        return user32.CallNextHookEx(None, code, message, details)

    if not user32.SetWindowsHookExW(13, on_key, None, 0):
        say(f"Windows will also react to the media buttons: {ctypes.WinError(ctypes.get_last_error())}")
        return
    message = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        pass


# --- Commands ----------------------------------------------------------------


def stop_on_close(stop, stopped):
    """Lets the bridge give the screen back when its window is closed, not only on Ctrl+C."""
    import ctypes

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
    def on_event(event):
        if event == 0:
            return 0  # Ctrl+C, which Python handles
        stop.set()
        stopped.wait(4)  # Windows ends the program when this returns, or after 5 seconds
        return 1

    ctypes.windll.kernel32.SetConsoleCtrlHandler(on_event, 1)
    stop_on_close.handler = on_event  # must be kept, or Windows calls freed memory


def only_one_bridge():
    """Two bridges would fight over the screen. Returns a function that lets another one start."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateMutexW(None, 0, "metrolist_arctis-pro")
    if ctypes.get_last_error() == 183:  # already exists
        sys.exit("The bridge is already running.")
    return lambda: kernel32.CloseHandle(handle)


def version_numbers(text):
    return tuple(int(part) for part in text.split()[0].removeprefix("v").split("."))


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "metrolist_arctis-pro"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read()


def new_process_environment():
    """Without this, a .exe started by a .exe would use the unpacked files of the first one."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def install_update(exe, current):
    """Replaces the .exe if GitHub has a newer release. Returns True if it did.

    Windows allows a running .exe to be renamed, but not to be overwritten or deleted.
    """
    new, old = exe.with_name(f"{exe.stem}.new.exe"), exe.with_name(f"{exe.stem}.old.exe")
    try:
        release = json.loads(fetch(f"https://api.github.com/repos/{REPOSITORY}/releases/latest"))
        tag = release["tag_name"]
        if version_numbers(tag) <= version_numbers(current):
            return False
        say(f"Updating from {current} to {tag}.")
        asset = next(asset for asset in release["assets"] if asset["name"] == "metrolist_arctis-pro.exe")
        if not asset["browser_download_url"].startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
            raise ValueError("unexpected download address")
        data = fetch(asset["browser_download_url"])
        if asset["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
            raise ValueError("the download does not match its checksum")
        new.write_bytes(data)
        check = subprocess.run([new, "--help"], env=new_process_environment(), capture_output=True, timeout=60)
        if check.returncode:
            raise ValueError("the new version does not start")
        old.unlink(missing_ok=True)
        exe.rename(old)
        try:
            new.rename(exe)
        except OSError:
            old.rename(exe)
            raise
        return True
    except Exception as error:  # whatever goes wrong, the current version must still run
        say(f"Could not check for updates or install one: {error}")
        try:
            new.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def remove_old_version(exe):
    try:
        exe.with_name(f"{exe.stem}.old.exe").unlink(missing_ok=True)
    except OSError:
        pass  # still running, so the next start removes it


def restart(exe):
    """Runs the new version in this window, and ends together with it."""
    stop_log()  # the new version writes to the same file
    process = subprocess.Popen([exe, *sys.argv[1:]], env=new_process_environment())
    while True:
        try:
            sys.exit(process.wait())
        except KeyboardInterrupt:
            pass  # the new version also gets Ctrl+C, and gives the screen back first


def startup_shortcut():
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/metrolist_arctis-pro.lnk"


def startup(on):
    if sys.platform != "win32":
        sys.exit("This only works on Windows.")
    link = startup_shortcut()
    if not on:
        link.unlink(missing_ok=True)
        print("The bridge no longer starts with Windows.")
        return
    if not getattr(sys, "frozen", False):
        sys.exit("Only the .exe can start with Windows. Build it with build.ps1, then run: metrolist_arctis-pro.exe startup-on")
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:NM_LINK); $s.TargetPath = $env:NM_EXE; "
        "$s.Arguments = 'run'; $s.WorkingDirectory = Split-Path $env:NM_EXE; $s.WindowStyle = 7; $s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        env={**os.environ, "NM_LINK": str(link), "NM_EXE": sys.executable},
        capture_output=True,
    )
    if not link.exists():
        sys.exit("Windows did not create the startup shortcut.")
    print(f"The bridge now starts minimized with Windows, from {sys.executable}")
    print("Run startup-on again if you move that file.")


def load_config():
    """Returns the saved settings, or an empty dictionary."""
    try:
        return tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def read_config():
    config = load_config()
    if "token" not in config:
        sys.exit("No valid settings found. Run setup first.")
    if config.get("screen", "usb") not in ("usb", "gg"):
        sys.exit(f'The screen setting in {CONFIG} must be "usb" or "gg".')
    return config


def setup():
    saved = load_config()
    print("In Metrolist, open Integrations > Remote API, turn it on and choose Add client.")
    print("If Metrolist runs on another device, also turn on Allow other devices.\n")
    default = saved.get("url", DEFAULT_URL)
    url = input(f"Metrolist address [{default}]: ").strip() or default
    if "://" not in url:
        url = "http://" + url
    if url.count(":") == 1:
        url = url.rstrip("/") + ":8765"
    hint = "Enter keeps the saved one" if "token" in saved else "hidden while you paste it"
    token = getpass.getpass(f"Client token ({hint}): ").strip().removeprefix("Bearer ") or saved.get("token", "")
    try:
        Metrolist(url, token).call("now_playing")
    except urllib.error.HTTPError as error:
        sys.exit(f"Metrolist answered with error {error.code}. Nothing was saved.")
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot reach Metrolist: {error}. Nothing was saved.")
    print("\nThe wheel can control Metrolist: press it, then turn right for next or left for play/pause.")
    wheel = ask_yes("This replaces its game/chat balance. Use it?", saved.get("wheel", True))
    print("\nThe song can be drawn over USB, which scrolls more smoothly, or through the SteelSeries GG app.")
    screen = "gg" if ask_yes("Use SteelSeries GG?", saved.get("screen") == "gg") else "usb"
    update = saved.get("update", False)
    if getattr(sys, "frozen", False):
        print("\nAt each start, the program can ask GitHub for a newer version and install it.")
        update = ask_yes("Update automatically?", saved.get("update", True))
    settings = {"url": url, "token": token, "wheel": wheel, "screen": screen, "update": update}
    CONFIG.write_text("".join(f"{key} = {json.dumps(value)}\n" for key, value in settings.items()), encoding="utf-8")
    CONFIG.chmod(0o600)
    print(f"It works. Saved to {CONFIG}")


def ask_yes(question, default):
    answer = input(f"{question} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
    return answer.startswith("y") if answer else default


def run(player, use_wheel=True, use_gg=False, stop=None):
    presses = HeadsetPresses()
    last_volume = [float("-inf")]
    wheel = Wheel()
    held = [0]

    def on_media(report):
        bits = report[1] if len(report) > 1 else 0
        pressed = bits & ~held[0]
        held[0] = bits
        for bit, action in BUTTONS.items():
            if pressed & bit and player.controllable():
                presses.add(action)
                player.commands.put(action)

    def on_info(report):
        if report[:2] == [0x07, 0x25]:
            last_volume[0] = time.monotonic()
        elif report[:2] == [0x07, 0x45] and use_wheel:
            command = wheel.turn(report[2], report[3])
            if command and player.controllable():
                player.commands.put(command)

    jobs = [(player.run, ()), (read_reports, (MEDIA, on_media)), (read_reports, (INFO, on_info))]
    if sys.platform == "win32":
        jobs.append((swallow_keys, (presses, player)))
    for target, arguments in jobs:
        threading.Thread(target=target, args=arguments, daemon=True).start()

    stop, stopped = stop or threading.Event(), threading.Event()
    if sys.platform == "win32":
        stop_on_close(stop, stopped)
    screen, gg = Screen(), GG() if use_gg else None
    tick, song = 0, None
    say("Running. Press Ctrl+C to stop.")
    try:
        while not stop.is_set():
            now = time.monotonic()
            current = player.song
            if current != song:
                song, tick = current, 0
            visible = song and (player.playing or now - player.active < PAUSED_SCREEN_SECONDS)
            pause = FRAME_SECONDS
            try:
                screen.set_chatmix(use_wheel and player.controllable())
                if wheel.needs_center():
                    screen.center()
                    wheel.balance = 0
                in_use = now - last_volume[0] < BASE_STATION_IN_USE_SECONDS
                if in_use or now - wheel.last_notch < 1:
                    screen.last = None  # the base station has drawn its volume or balance over the picture
                    if gg:
                        gg.last = None
                if in_use:
                    pass
                elif not visible:
                    if gg and gg.release():
                        screen.restore()
                    screen.release()
                elif gg and gg.show(render_simple(song, player.elapsed(), player.duration, tick)):
                    pause = max(0, now + GG_FRAME_SECONDS - time.monotonic())
                else:
                    screen.show(render(song, player.playing, player.elapsed(), player.duration, tick))
            except OSError:
                screen.reset()
                stop.wait(2)
            tick += 1
            stop.wait(pause)
    except KeyboardInterrupt:
        pass
    finally:
        used_gg = gg and gg.release()
        for restore in (lambda: screen.set_chatmix(False), screen.restore if used_gg else screen.release):
            try:
                restore()
            except OSError:
                pass
        say("Stopped.")
        stopped.set()


def demo(seconds):
    screen = Screen()
    song = {"title": "A sample song with a long title", "artists": "Metrolist"}
    start = time.monotonic()
    try:
        while (elapsed := time.monotonic() - start) < seconds:
            screen.show(render(song, True, 60 + elapsed, 215, int(elapsed / FRAME_SECONDS)))
            time.sleep(FRAME_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        screen.release()


def demo_gg(seconds, countdown=10, watch_seconds=10):
    """Shows a song, counts down on the screen, then gives the screen back."""

    def say(text):
        print(time.strftime("%H:%M:%S"), text, flush=True)

    song = {"title": "A sample song with a long title", "artists": "Metrolist"}
    try:
        gg = GG()
        gg.connect()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Cannot reach SteelSeries GG: {error}")
    try:
        say("Sample song.")
        start, tick = time.monotonic(), 0
        while (elapsed := time.monotonic() - start) < seconds:
            gg.send(render_simple(song, elapsed, seconds, tick))
            tick += 1
            time.sleep(max(0, elapsed + GG_FRAME_SECONDS - (time.monotonic() - start)))
        say("Countdown.")
        for left in range(countdown, 0, -1):
            gg.send(render_simple({"artists": "Screen back in", "title": str(left)}, 0, 0))
            time.sleep(1)
        gg.stop()
        say("Screen given back: the normal screen should return now.")
        time.sleep(watch_seconds)
    except KeyboardInterrupt:
        pass
    except OSError as error:
        sys.exit(f"SteelSeries GG stopped answering: {error}")
    finally:
        try:
            gg.remove()
            say("Metrolist removed from GG.")
        except OSError as error:
            say(f"Could not remove Metrolist from GG: {error}")


def buttons(seconds):
    names = {MEDIA: "media", INFO: "info"}
    for page, name in names.items():

        def show(report, name=name):
            print(f"{time.strftime('%H:%M:%S')} {name:5} {bytes(report[:12]).hex(' ')}", flush=True)

        threading.Thread(target=read_reports, args=(page, show), daemon=True).start()
    print(f"Listening for {seconds} seconds. Press the buttons and turn the wheel.", flush=True)
    try:
        time.sleep(seconds)
    except KeyboardInterrupt:
        pass


def main():
    commands = ["run", "setup", "demo", "buttons", "startup-on", "startup-off"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="run", choices=commands)
    parser.add_argument("--seconds", type=int, default=60, help="length of demo and buttons")
    parser.add_argument("--screen", choices=["usb", "gg"], help="how run and demo draw, instead of the saved choice")
    options = parser.parse_args()
    if options.command == "setup":
        setup()
    elif options.command == "demo":
        (demo_gg if options.screen == "gg" else demo)(options.seconds)
    elif options.command == "buttons":
        buttons(options.seconds)
    elif options.command.startswith("startup"):
        startup(options.command == "startup-on")
    else:
        let_another_start = only_one_bridge() if sys.platform == "win32" else None
        start_log()
        if not load_config() and sys.stdin and sys.stdin.isatty():
            setup()
        config = read_config()
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            exe = Path(sys.executable)
            remove_old_version(exe)
            version = (Path(sys._MEIPASS) / "version.txt").read_text(encoding="utf-8")
            say(f"Version {version}")
            if config.get("update", False) and install_update(exe, version):
                let_another_start()
                restart(exe)
        player = Player(Metrolist(config.get("url", DEFAULT_URL), config["token"]))
        run(player, config.get("wheel", True), (options.screen or config.get("screen", "usb")) == "gg")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as error:
        if isinstance(error.code, str):
            logger.error(error.code)
        # Opened by double-click: keep the window open long enough to read the message.
        double_clicked = getattr(sys, "frozen", False) and len(sys.argv) == 1 and sys.stdin and sys.stdin.isatty()
        if isinstance(error.code, str) and double_clicked:
            print(error.code)
            input("Press Enter to close.")
            sys.exit(1)
        raise
