import queue
import unittest
from unittest.mock import Mock
import tiny_voice as app


class TrayTests(unittest.TestCase):
    def setUp(self):
        ui=self.ui=app.App.__new__(app.App)
        ui.root,ui.status,ui.tray,ui.hide_overlay=Mock(),Mock(),Mock(),Mock()
        ui.events=queue.Queue()
        ui.recording=False

    def test_tray_after_failed_test(self):
        ui=self.ui
        ui.busy=True
        ui.events.put(('test_error','No microphone data.'))
        ui.events.put(('show',None))
        ui.events.put(('quit',None))
        ui.poll()
        self.assertFalse(ui.busy)
        ui.root.deiconify.assert_called_once()
        ui.tray.stop.assert_called_once()
        ui.root.destroy.assert_called_once()
        ui.root.after.assert_not_called()

    def test_callback_survives_exception(self):
        ui=self.ui
        ui.process_events=Mock(side_effect=RuntimeError('Audio failure'))
        with self.assertRaises(RuntimeError):
            ui.poll()
        ui.root.after.assert_called_once_with(80,ui.poll)
