import unittest
import queue
import sys
from unittest.mock import patch,Mock
import microphones as mic


class Microphones(unittest.TestCase):
    def setUp(self):
        self.sd=self.enterContext(patch.object(mic,'sd'))
        self.sd.PortAudioError=OSError
        self.sd.default.device=[9,1]
        self.sd.query_hostapis.return_value=[dict(name='Windows WASAPI')]
        self.device=dict(name='Buds',hostapi=0,index=8,default_samplerate=44100,max_input_channels=1)
        self.key='Buds [Windows WASAPI]'

    def test_reconnect(self):
        self.sd.query_devices.side_effect=[[],[self.device],[self.device]]
        stream,rate=mic.start(self.key,Mock())
        self.sd._terminate.assert_called_once()
        self.sd._initialize.assert_called_once()
        self.assertEqual(self.sd.RawInputStream.call_args.kwargs['device'],8)
        self.assertEqual(rate,16000)
        stream.start.assert_called_once()

    def test_missing_switches_to_windows_default(self):
        self.sd.query_devices.return_value=[dict(self.device,name='Other'),dict(self.device,name='Default',index=9)]
        mic.start(self.key,Mock())
        self.assertEqual(self.sd.RawInputStream.call_args.kwargs['device'],9)

    def test_default_preference_follows_windows(self):
        inputs={self.key:[self.device],'USB':[dict(self.device,index=9)]}
        self.assertEqual(mic.ordered(inputs,'')[0],'USB')
        self.sd.default.device=[8,1]
        self.assertEqual(mic.ordered(inputs,'')[0],self.key)

    @unittest.skipUnless(sys.platform=='win32','Windows')
    def test_hot_swap_and_reconnect_while_held(self):
        from input_manager import Manager
        m=Manager(queue.Queue())
        m.inputs={self.key:[self.device]}
        callback=Mock()
        capture,_=m.start(self.key,callback)
        m.handle(*m.commands.get_nowait())
        original=m.generation
        self.sd.query_devices.return_value=[dict(self.device,name='USB',index=9)]
        m.handle('refresh',None)
        self.assertEqual(m.active,'USB [Windows WASAPI]')
        self.assertEqual(m.preferred,self.key)
        m.deliver(original,b'old')
        callback.assert_not_called()
        m.deliver(m.generation,b'new')
        callback.assert_called_once_with(b'new')
        self.sd.query_devices.return_value.append(dict(self.device,index=14))
        m.handle('refresh',None)
        self.assertEqual(m.active,self.key)
        self.assertEqual(self.sd.RawInputStream.call_args.kwargs['device'],14)
        capture.stop()
        m.handle(*m.commands.get_nowait())
        m.handle('refresh',None)
        self.assertIsNone(m.stream)
        self.assertEqual(self.sd.RawInputStream.call_count,3)

    def test_failed_open_tries_another_input(self):
        self.sd.RawInputStream.side_effect=[OSError(),OSError(),Mock()]
        self.sd.query_devices.return_value=[self.device,dict(self.device,name='USB',index=9)]
        mic.start(self.key,Mock())
        self.assertEqual(self.sd.RawInputStream.call_args.kwargs['device'],9)

    def test_rate_fallback(self):
        self.sd.query_devices.return_value=[self.device]
        self.sd.RawInputStream.side_effect=[OSError(),Mock()]
        _,rate=mic.start(self.key,Mock())
        self.assertEqual(rate,44100)

    def test_output_only(self):
        self.sd.query_devices.return_value=[dict(self.device,max_input_channels=0)]
        self.assertEqual(mic.ordered(mic.devices(),""),[])

    @unittest.skipUnless(sys.platform=='win32','Windows')
    def test_disconnect_last_input_then_release(self):
        from input_manager import Manager
        m=Manager(queue.Queue())
        m.inputs={self.key:[self.device]}
        capture,_=m.start(self.key,Mock())
        m.handle(*m.commands.get_nowait())
        self.sd.query_devices.return_value=[]
        m.handle('refresh',None)
        self.assertIsNone(m.stream)
        capture.stop()
        self.sd.query_devices.return_value=[self.device]
        m.handle('refresh',None)
        self.assertIsNone(m.stream)
        self.assertEqual(self.sd.RawInputStream.call_count,1)
