import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import tiny_voice as app


@unittest.skipIf(app.MAC, "Windows shortcuts")
class ShortcutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Path(tmp.name) / "settings.json"
        self.enterContext(patch.object(app, "CFG", self.cfg))
        self.enterContext(patch.object(app, "settings", app.DEFAULT.copy()))
        self.ui = ui = app.App.__new__(app.App)
        ui.root, ui.status, ui.diag_detail, ui.diag_status = [Mock() for _ in range(4)]
        ui.vars = {"hotkey": Mock()}
        ui.vars["hotkey"].get.side_effect = lambda: app.settings["hotkey"]
        ui.events = queue.Queue()
        ui.recording = ui.busy = ui.diag_mode = False
        ui.hook_ok = True
        ui.begin_diag("record")

    def send(self, *keys):
        for key in keys:
            name = key.lstrip("-")
            event = app.keyboard.KeyboardEvent("up" if key.startswith("-") else "down",
                                               {"ctrl":29,"alt":56,"a":30,"z":44,"ظ":44,"ش":30,"۱":2}[name], name)
            self.ui.on_key(event)
        for _ in keys:
            kind, data = self.ui.events.get_nowait()
            self.assertEqual(kind, "win_diag")
            self.ui.windows_diag(*data)

    def test_record_then_test(self):
        self.send("ctrl", "alt")
        self.assertFalse(self.cfg.exists())
        self.send("-ctrl", "-alt")
        self.assertEqual(json.loads(self.cfg.read_text())["hotkey"], "ctrl+alt")
        self.ui.vars["hotkey"].set.assert_called_with("ctrl+alt")
        self.ui.begin_diag("test")
        self.send("alt", "ctrl", "-alt", "-ctrl")
        self.assertEqual(self.ui.diag_matches, 1)
        self.assertIsNone(self.ui.diag_mode)

    def test_longer_shortcut(self):
        self.send("ctrl", "alt", "a", "-alt", "-ctrl", "-a")
        self.assertEqual(json.loads(self.cfg.read_text())["hotkey"], "ctrl+alt+a")

    def test_single_modifier(self):
        self.send("ctrl", "-ctrl")
        self.assertFalse(self.cfg.exists())

    def test_persian_record_english_test(self):
        self.send("ctrl","ظ","-ظ","-ctrl")
        self.assertEqual(json.loads(self.cfg.read_text())["hotkey"],"ctrl+z")
        self.ui.begin_diag("test")
        self.send("ctrl","z","-z","-ctrl")
        self.assertEqual(self.ui.diag_matches,1)

    def test_persian_number(self):
        self.send("ctrl","۱","-۱","-ctrl")
        self.assertEqual(json.loads(self.cfg.read_text())["hotkey"],"ctrl+1")

    def test_runtime_physical_key(self):
        self.send("ctrl","ش","-ش","-ctrl")
        self.ui.typing=False
        with patch.object(app.keyboard,"is_pressed",side_effect=[True,False]) as pressed, patch.object(app.live_windows,"target",return_value=(2,3)):
            for action in ("down","up"):
                self.ui.on_key(app.keyboard.KeyboardEvent(action,30,"ش"))
            self.assertEqual(pressed.call_args.args[0],("ctrl",30))
            self.assertEqual(self.ui.events.get_nowait(),("start",(2,3)))
            self.assertEqual(self.ui.events.get_nowait(),("stop",None))

    def test_requires_both_physical_keys(self):
        chord=app.windows_hotkey("ctrl+z")
        with patch.object(app.keyboard._listener,"start_if_necessary"), patch.object(app.keyboard,"_pressed_events",{29:True}) as held:
            self.assertFalse(app.keyboard.is_pressed(chord))
            held[44]=True
            self.assertTrue(app.keyboard.is_pressed(chord))
            del held[29]
            self.assertFalse(app.keyboard.is_pressed(chord))
