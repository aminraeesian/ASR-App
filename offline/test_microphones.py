import unittest
from unittest.mock import patch,Mock
import microphones as mic


class Microphones(unittest.TestCase):
    def setUp(self):
        self.sd=self.enterContext(patch.object(mic,'sd'))
        self.sd.PortAudioError=OSError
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

    def test_missing_does_not_switch(self):
        self.sd.query_devices.return_value=[dict(self.device,name='Different')]
        with self.assertRaisesRegex(RuntimeError,'disconnected'):
            mic.start(self.key,Mock())
        self.sd.RawInputStream.assert_not_called()

    def test_rate_fallback(self):
        self.sd.query_devices.return_value=[self.device]
        self.sd.RawInputStream.side_effect=[OSError(),Mock()]
        _,rate=mic.start(self.key,Mock())
        self.assertEqual(rate,44100)

    def test_output_only(self):
        self.sd.query_devices.return_value=[dict(self.device,max_input_channels=0)]
        self.assertEqual(mic.available(),[])
