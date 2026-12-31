import sys
import unittest
from unittest.mock import Mock,patch
import tinyasr_engine as engine


def words(text):
    return [dict(text=w) for w in text.split()]


class Streaming(unittest.TestCase):
    def test_first_update_does_not_wait_for_second_pass(self):
        chunks=[]
        live=engine.LiveText(chunks.append)
        live.update([dict(type='partial',open=[],tail=words('سلام به همه'))])
        self.assertEqual(chunks,['سلام'])
        live.update([dict(type='commit',words=words('سلام به همه.'))])
        self.assertEqual(''.join(chunks),'سلام به همه.')

    def test_block_ready_after_40_ms(self):
        source=Mock()
        source.get.side_effect=[bytes(1280), None]
        blocks=engine.audio_blocks(source,16000)
        self.assertEqual(len(next(blocks)),640)
        source.get.assert_called_once()

    def test_partial_then_commit(self):
        chunks=[]
        live=engine.LiveText(chunks.append)
        for text in ('سلام به', 'سلام به شما', 'سلام به شما'):
            live.update([dict(type='partial',open=[],tail=words(text))])
        self.assertEqual(''.join(chunks),'سلام به')
        live.update([dict(type='commit',words=words('سلام به شما.'))])
        live.update([dict(type='commit',words=words('Hello world!'))])
        self.assertEqual(''.join(chunks),'سلام به شما. Hello world!')

    def test_change_last_word(self):
        chunks=[]
        live=engine.LiveText(chunks.append)
        for text in ('This is one','This is two'):
            live.update([dict(type='partial',open=words(text),tail=[])])
        self.assertEqual(''.join(chunks),'This is')
        live.update([dict(type='commit',words=words('This is three.'))])
        self.assertEqual(''.join(chunks),'This is three.')

    @unittest.skipUnless(sys.platform=='win32','Windows')
    def test_changed_focus(self):
        import tiny_voice as app
        ui=app.App.__new__(app.App)
        ui.live_blocked=False
        ui.live_parts=[]
        ui.target=(1,2)
        ui.status=Mock()
        with patch.object(app.live_windows,'target',return_value=(1,3)) as target, patch.object(app.live_windows,'SendInput') as send:
            ui.type_live('first')
            target.return_value=(1,2)
            ui.type_live('later')
            send.assert_not_called()
            self.assertTrue(ui.live_blocked)
