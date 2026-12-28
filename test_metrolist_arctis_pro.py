"""Tests against a mock Metrolist server and a mock base station. Run with: python -m unittest"""

import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import metrolist_arctis_pro as nm


class MockMetrolist(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server = self.server
        if self.headers["Authorization"] != "Bearer good":
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/api/v1/playback_control":
            server.actions.append(body["action"])
            if body["action"] == "toggle":
                server.playing = not server.playing
        answer = json.dumps(
            {
                "song": {"title": "Song", "artists": "Artist", "duration_seconds": 100},
                "is_playing": server.playing,
                "position_seconds": 10,
                "duration_seconds": 100,
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


def wait_until(condition, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class PlayerTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockMetrolist)
        self.server.actions, self.server.playing = [], True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def start(self, token):
        player = nm.Player(nm.Metrolist(f"http://127.0.0.1:{self.server.server_port}/", token))
        threading.Thread(target=player.run, daemon=True).start()
        return player

    def test_shows_state_and_sends_commands(self):
        player = self.start("good")
        self.assertTrue(wait_until(player.controllable))
        self.assertTrue(player.playing)
        self.assertGreaterEqual(player.elapsed(), 10)
        player.commands.put("toggle")
        self.assertTrue(wait_until(lambda: not player.playing))
        player.commands.put("next")
        self.assertTrue(wait_until(lambda: self.server.actions == ["toggle", "next"]))

    def test_wrong_token(self):
        player = self.start("bad")
        self.assertTrue(wait_until(lambda: player.problem and "token" in player.problem))
        self.assertFalse(player.controllable())


class ScreenTest(unittest.TestCase):
    def test_encode_puts_pixels_in_columns(self):
        image = nm.Image.new("1", (128, 64))
        image.putpixel((0, 0), 1)
        image.putpixel((1, 9), 1)
        image.putpixel((127, 63), 1)
        left, right = nm.encode(image)
        self.assertEqual((len(left), len(right)), (1024, 1024))
        self.assertEqual(list(left[:6]), [6, 0x93, 0, 0, 64, 64])
        self.assertEqual((right[2], left[6], left[6 + 8 + 1], right[6 + 511]), (64, 1, 2, 0x80))

    def test_same_picture_is_sent_once_and_release_restores(self):
        device = mock.Mock()
        device.send_feature_report.return_value = 1024
        with mock.patch.object(nm, "open_device", return_value=device):
            screen = nm.Screen()
            image = nm.render({"title": "x" * 80, "artists": "日本語"}, False, 5, 0)
            screen.show(image)
            screen.show(image)
            self.assertEqual(device.send_feature_report.call_count, 2)
            screen.release()
            screen.release()
            self.assertEqual(device.write.call_count, 1)


class TimeOfDayTest(unittest.TestCase):
    def check(self, height, render):
        """The first line must stay clear of the clock, however long it is."""

        def top(text, now, tick=0):
            with mock.patch.object(nm.time, "strftime", return_value=now) as strftime:
                image = render(text, tick)
            strftime.assert_called_once_with("%H:%M")
            return image.crop((0, 0, 128, height))

        for now in ("00:00", "11:11", "18:47"):
            left, _, right, _ = top(" ", now).getbbox()
            self.assertGreaterEqual(right, 124)
            for tick in (0, 40):
                scrolled = top("W" * 40, now, tick)
                self.assertIsNone(scrolled.crop((left - 5, 0, left, height)).getbbox())
                clock = (left, 0, 128, height)
                self.assertEqual(scrolled.crop(clock).tobytes(), top(" ", now).crop(clock).tobytes())

    def test_usb(self):
        self.check(22, lambda text, tick: nm.render({"title": text, "artists": "x"}, True, 50, 100, tick))

    def test_gg(self):
        self.check(18, lambda text, tick: nm.render_simple({"title": "x", "artists": text}, 50, 100, tick))


class MockGG(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body))
        self.send_response(500 if self.path == self.server.broken else 200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class GGFixture(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockGG)
        self.server.calls, self.server.broken = [], None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.address = Path(folder.name) / "coreProps.json"
        self.address.write_text(json.dumps({"address": f"127.0.0.1:{self.server.server_port}"}))
        for patch in (mock.patch.object(nm.GG, "ADDRESS", self.address), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def paths(self):
        return [path for path, _ in self.server.calls]


class GGTest(GGFixture):
    def test_demo_shows_pictures_then_gives_the_screen_back(self):
        nm.demo_gg(1, countdown=1, watch_seconds=0)
        paths = self.paths()
        self.assertEqual(paths[:2], ["/game_metadata", "/bind_game_event"])
        self.assertEqual(paths[-2:], ["/stop_game", "/remove_game"])
        self.assertEqual(set(paths[2:-2]), {"/game_event"})
        self.assertTrue(all(body["game"] == "METROLIST" for _, body in self.server.calls))
        frames = [body["data"]["frame"] for path, body in self.server.calls if path == "/game_event"]
        self.assertTrue(all({key: len(data) for key, data in f.items()} == {"image-data-128x52": 832} for f in frames))
        countdown = nm.render_simple({"artists": "Screen back in", "title": "1"}, 0, 0)
        self.assertEqual(frames[-1]["image-data-128x52"], list(countdown.tobytes()))

    def test_picture_has_the_bar_in_its_last_rows(self):
        image = nm.render_simple({"title": "gjpqy", "artists": "gjpqy"}, 50, 100)
        self.assertEqual([bool(image.getpixel((x, 51))) for x in (10, 120)], [True, False])
        self.assertEqual(image.crop((0, 47, 128, 49)).getbbox(), None)  # text stays clear of it

    def test_long_title_moves_one_pixel_at_a_time(self):
        def title(tick):
            return nm.render_simple({"title": "x" * 40}, 0, 0, tick).crop((0, 19, 128, 45))

        self.assertEqual(title(0).tobytes(), title(16).tobytes())  # rests first
        self.assertEqual(title(17).crop((0, 0, 127, 26)).tobytes(), title(16).crop((1, 0, 128, 26)).tobytes())

    def test_demo_is_removed_when_gg_fails(self):
        self.server.broken = "/game_event"
        with self.assertRaises(SystemExit):
            nm.demo_gg(1, countdown=0, watch_seconds=0)
        self.assertEqual(self.paths()[-1], "/remove_game")

    def test_gg_is_not_installed(self):
        self.address.unlink()
        with self.assertRaises(SystemExit):
            nm.demo_gg(1, countdown=0, watch_seconds=0)
        self.assertEqual(self.server.calls, [])


class RunTest(GGFixture):
    """Runs the whole bridge loop with a mock base station, a mock GG and a loaded song."""

    def setUp(self):
        super().setUp()
        self.device = mock.Mock()
        self.device.write.return_value = 64
        self.device.send_feature_report.return_value = 1024
        for name, value in {
            "open_device": mock.Mock(return_value=self.device),
            "read_reports": mock.Mock(),
            "swallow_keys": mock.Mock(),
            "GG_RETRY_SECONDS": 0.3,
        }.items():
            patch = mock.patch.object(nm, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.player = mock.Mock(song={"title": "Song", "artists": "Artist"}, playing=True, duration=100, active=0)
        self.player.elapsed.return_value = 10
        self.stop = threading.Event()

    def start(self, use_gg):
        thread = threading.Thread(target=nm.run, args=(self.player, True, use_gg, self.stop), daemon=True)
        thread.start()

        def finish():
            self.stop.set()
            thread.join(5)
            self.assertFalse(thread.is_alive())

        self.addCleanup(finish)
        return finish

    def commands(self):
        return [call.args[0][:3].hex() for call in self.device.write.call_args_list]

    def test_usb_does_not_touch_gg(self):
        finish = self.start(False)
        self.assertTrue(wait_until(lambda: self.device.send_feature_report.called))
        finish()
        self.assertEqual(self.server.calls, [])
        self.assertEqual(self.commands(), ["064901", "064564", "064900", "069500"])

    def test_gg_draws_and_the_wheel_stays_on_usb(self):
        finish = self.start(True)
        self.assertTrue(wait_until(lambda: "/game_event" in self.paths()))
        time.sleep(0.4)
        self.assertEqual(self.paths().count("/game_event"), 1)  # the same picture is not sent again
        finish()
        self.assertFalse(self.device.send_feature_report.called)
        self.assertEqual(self.paths()[-1], "/stop_game")  # stays in the list of apps in GG
        self.assertEqual(self.commands(), ["064901", "064564", "064900", "069500"])

    def test_falls_back_to_usb_and_returns_to_gg(self):
        self.server.broken = "/game_event"
        self.start(True)
        self.assertTrue(wait_until(lambda: self.device.send_feature_report.called))
        self.server.broken = None
        self.server.calls.clear()
        self.assertTrue(wait_until(lambda: "/game_event" in self.paths()))

    def test_nothing_playing_gives_the_screen_back(self):
        self.start(True)
        self.assertTrue(wait_until(lambda: "/game_event" in self.paths()))
        self.player.song = None
        self.assertTrue(wait_until(lambda: "069500" in self.commands()))
        self.assertEqual(self.paths()[-1], "/stop_game")


class SettingsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.object(nm, "CONFIG", self.folder / "c.toml"), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def setup_with(self, *answers, token=""):
        with (
            mock.patch("builtins.input", side_effect=answers),
            mock.patch.object(nm.getpass, "getpass", return_value=token),
            mock.patch.object(nm.Metrolist, "call"),
        ):
            nm.setup()
        return nm.read_config()

    def test_setup_saves_and_keeps_what_is_not_changed(self):
        first = self.setup_with("192.168.1.20", "n", "", token="Bearer abc")
        self.assertEqual(first, {"url": "http://192.168.1.20:8765", "token": "abc", "wheel": False, "screen": "usb", "update": False})
        self.assertEqual(self.setup_with("", "", "y"), {**first, "screen": "gg"})
        with mock.patch.object(nm.sys, "frozen", True, create=True):  # only the .exe asks about updates
            self.assertFalse(self.setup_with("", "", "", "")["update"])  # Enter keeps the saved choice
            self.assertTrue(self.setup_with("", "", "", "y")["update"])

    def test_settings_from_before_the_screen_choice_use_usb(self):
        nm.CONFIG.write_text('url = "http://a:1"\ntoken = "abc"\nwheel = true\n')
        with mock.patch.object(nm, "run") as run, mock.patch.multiple(nm, only_one_bridge=mock.DEFAULT, start_log=mock.DEFAULT):
            for arguments, expected in ([], False), (["--screen", "gg"], True):
                with mock.patch.object(nm.sys, "argv", ["x", *arguments]):
                    nm.main()
                self.assertEqual(run.call_args.args[1:], (True, expected))

    def test_wrong_screen_setting(self):
        nm.CONFIG.write_text('token = "abc"\nscreen = "tv"\n')
        with self.assertRaises(SystemExit):
            nm.read_config()

    @unittest.skipUnless(nm.sys.platform == "win32", "Windows only")
    def test_startup_shortcut_is_made_and_removed(self):
        with mock.patch.dict(nm.os.environ, {"APPDATA": str(self.folder)}):
            with self.assertRaises(SystemExit):  # not the .exe
                nm.startup(True)
            nm.startup_shortcut().parent.mkdir(parents=True)
            with mock.patch.object(nm.sys, "frozen", True, create=True):
                nm.startup(True)
            self.assertTrue(nm.startup_shortcut().exists())
            nm.startup(False)
            self.assertFalse(nm.startup_shortcut().exists())


class LogTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "bridge.log"
        hooks = nm.sys.excepthook, threading.excepthook

        def restore():
            nm.stop_log()
            nm.sys.excepthook, threading.excepthook = hooks

        self.addCleanup(restore)
        for patch in (mock.patch.object(nm, "LOG", self.log), mock.patch.object(nm.sys, "__excepthook__")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_messages_go_to_both(self):
        with mock.patch("builtins.print") as printed:
            nm.say("before the log")
            nm.start_log()
            nm.say("Grüße 日本")
        self.assertEqual([call.args[0] for call in printed.call_args_list], ["before the log", "Grüße 日本"])
        self.assertRegex(self.log.read_text(encoding="utf-8"), r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d Grüße 日本\n$")

    def test_crash_in_a_thread_is_logged(self):
        nm.start_log()
        thread = threading.Thread(target=lambda: 1 / 0)
        thread.start()
        thread.join()
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("Crashed", text)
        self.assertIn("ZeroDivisionError", text)

    def test_size_is_limited(self):
        with mock.patch.object(nm, "LOG_BYTES", 200), mock.patch("builtins.print"):
            nm.start_log()
            for number in range(50):
                nm.say(f"message {number}")
        self.assertEqual(sorted(path.name for path in self.log.parent.iterdir()), ["bridge.log", "bridge.log.1"])
        self.assertLessEqual(self.log.stat().st_size, 200)
        self.assertIn("message 49", self.log.read_text(encoding="utf-8"))

    def test_works_when_the_file_cannot_be_written(self):
        with mock.patch.object(nm, "LOG", self.log.parent), mock.patch("builtins.print") as printed:
            nm.start_log()
            nm.say("still running")
        self.assertEqual(printed.call_args.args[0], "still running")


class UpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.exe = Path(folder.name) / "renamed by the user.exe"
        self.exe.write_bytes(b"old")
        self.digest = "sha256:" + nm.hashlib.sha256(b"new").hexdigest()
        self.address = "https://github.com/PearSlice/metrolist_arctis-pro/releases/download/v0.10.0/x.exe"
        self.tag, self.returncode = "v0.10.0", 0
        run = mock.Mock(side_effect=lambda *a, **k: mock.Mock(returncode=self.returncode))
        for patch in (
            mock.patch.object(nm, "fetch", side_effect=self.fetch),
            mock.patch.object(nm.subprocess, "run", run),
            mock.patch("builtins.print"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def fetch(self, url):
        if url == self.address:
            return b"new"
        asset = {"name": "metrolist_arctis-pro.exe", "browser_download_url": self.address, "digest": self.digest}
        return json.dumps({"tag_name": self.tag, "assets": [{"name": "LICENSE"}, asset]}).encode()

    def files(self):
        return {path.name.removeprefix("renamed by the user"): path.read_bytes() for path in self.exe.parent.iterdir()}

    def test_newer_release_replaces_the_exe(self):
        self.assertTrue(nm.install_update(self.exe, "0.9.0 with unreleased changes"))
        self.assertEqual(self.files(), {".exe": b"new", ".old.exe": b"old"})
        nm.remove_old_version(self.exe)
        self.assertEqual(self.files(), {".exe": b"new"})

    def test_same_or_older_release_is_ignored(self):
        for current in ("0.10.0", "0.11.0", "1.0.0"):
            self.assertFalse(nm.install_update(self.exe, current))
        self.assertEqual(self.files(), {".exe": b"old"})

    def test_anything_wrong_keeps_the_current_version(self):
        for change in (
            {"digest": "sha256:0"},
            {"digest": None},
            {"address": "https://example.com/x.exe"},
            {"tag": "nightly"},
            {"returncode": 1},
        ):
            with self.subTest(change), mock.patch.multiple(self, **change):
                self.assertFalse(nm.install_update(self.exe, "0.9.0"))
                self.assertEqual(self.files(), {".exe": b"old"})
        with mock.patch.object(nm, "fetch", side_effect=OSError("offline")):
            self.assertFalse(nm.install_update(self.exe, "0.9.0"))

    def test_failed_swap_is_undone(self):
        rename = Path.rename

        def fail_for_new(path, target):
            if path.name.endswith(".new.exe"):
                raise PermissionError("locked")
            return rename(path, target)

        with mock.patch.object(Path, "rename", fail_for_new):
            self.assertFalse(nm.install_update(self.exe, "0.9.0"))
        self.assertEqual(self.files(), {".exe": b"old"})


class WheelTest(unittest.TestCase):
    def turn(self, wheel, *values, start=0.0):
        """Plays (seconds, game, chat) values and returns the commands."""
        commands = []
        for seconds, game, chat in values:
            with mock.patch.object(nm.time, "monotonic", return_value=start + seconds):
                commands.append(wheel.turn(game, chat))
        return [c for c in commands if c]

    def test_recorded_turns(self):
        # Recorded on a real base station: four notches right, then five left.
        right = [(14.29, 0x5B, 0x64), (14.63, 0x53, 0x64), (14.98, 0x4B, 0x64), (15.22, 0x42, 0x64)]
        left = [(16.67, 0x4B, 0x64), (16.88, 0x53, 0x64), (17.20, 0x5B, 0x64), (17.60, 0x64, 0x64), (18.08, 0x64, 0x5B)]
        self.assertEqual(self.turn(nm.Wheel(), *right, *left), ["next", "toggle"])

    def test_centers_after_the_turn(self):
        wheel = nm.Wheel()
        self.turn(wheel, (1, 0x5B, 0x64))
        for seconds, expected in ((1.3, False), (1.7, True)):
            with mock.patch.object(nm.time, "monotonic", return_value=seconds):
                self.assertEqual(wheel.needs_center(), expected)
        wheel.balance = 0
        self.assertEqual(self.turn(wheel, (3, 0x5B, 0x64)), ["next"])

    def test_chatmix_mode_is_switched_once_and_restored(self):
        device = mock.Mock()
        device.write.return_value = 64
        with mock.patch.object(nm, "open_device", return_value=device):
            screen = nm.Screen()
            for on in (False, True, True, False, False):
                screen.set_chatmix(on)
        sent = [call.args[0] for call in device.write.call_args_list]
        self.assertEqual([d[:4].hex() for d in sent], ["06490100", "06456464", "06490000"])
        self.assertTrue(all(len(d) == 64 for d in sent))


class PressesTest(unittest.TestCase):
    def test_only_headset_presses_are_taken_once(self):
        presses = nm.HeadsetPresses()
        self.assertFalse(presses.take("next", 0.01))  # a keyboard press
        presses.add("next")
        self.assertFalse(presses.take("toggle", 0.01))
        self.assertTrue(presses.take("next"))
        self.assertFalse(presses.take("next", 0.01))

    def test_report_that_arrives_after_the_key(self):
        presses = nm.HeadsetPresses()
        threading.Timer(0.02, presses.add, ["toggle"]).start()
        self.assertTrue(presses.take("toggle", 1))


if __name__ == "__main__":
    unittest.main()
