import queue
import unittest
from unittest.mock import Mock, patch
import tiny_voice as app


class ClipboardTests(unittest.TestCase):
    def setUp(self):
        ui=self.ui=app.App.__new__(app.App)
        self.enterContext(patch.object(app,'settings',app.DEFAULT.copy()))
        self.clip=self.enterContext(patch.object(app,'pyperclip'))
        ui.tray,ui.status,ui.copy_button,ui.hide_overlay=Mock(),Mock(),Mock(),Mock()
        ui.last_transcript=None
        ui.recording=ui.live_blocked=False
        ui.live_parts=[]
        ui.events=queue.Queue()

    def test_default_does_not_read_or_write_any_format(self):
        self.ui.finish_live('سلام')
        self.assertEqual(self.clip.mock_calls,[])
        self.assertNotIn('سلام',str(app.settings))

    def test_focus_loss_recover_latest(self):
        self.ui.finish_live('old')
        self.ui.live_blocked=True
        self.ui.finish_live('متن کامل')
        self.assertEqual(self.clip.mock_calls,[])
        self.ui.events.put(('copy_last',None))
        self.ui.process_events()
        self.clip.copy.assert_called_once_with('متن کامل')

    def test_copy_enabled(self):
        app.settings['copy_transcript']=True
        self.ui.finish_live('نتیجه')
        self.clip.copy.assert_called_once_with('نتیجه')

    def test_busy_clipboard_can_retry(self):
        app.settings['copy_transcript']=True
        self.clip.copy.side_effect=[RuntimeError(),None]
        self.ui.finish_live('example')
        self.assertTrue(self.ui.copy_last())
        self.clip.copy.assert_called_with('example')

    def test_recover_partial_on_error(self):
        self.ui.live_parts=['سلام',' دنیا']
        self.ui.events.put(('live_error','device error'))
        self.ui.process_events()
        self.assertEqual(self.clip.mock_calls,[])
        self.ui.copy_last()
        self.clip.copy.assert_called_once_with('سلام دنیا')
        self.assertEqual(self.ui.live_parts,[])
