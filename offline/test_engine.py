import io, wave, struct, tempfile, unittest, pathlib
import tinyasr_engine as t

class TinyASRTests(unittest.TestCase):
    def test_resample(self):
        f=io.BytesIO()
        with wave.open(f,'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
            w.writeframes(struct.pack('<hhh',-16384,-16384,-16384)*16000)
        out=t.pcm16k(f.getvalue())
        self.assertEqual(len(out),16000)
        self.assertAlmostEqual(out[0],-.5)
    def test_words(self):
        self.assertEqual(t.words_text([{'text':'سلام'},{'text':'،','join':True},{'text':'دنیا'}]),'سلام، دنیا')
    def test_missing_offline_files(self):
        with tempfile.TemporaryDirectory() as p:
            with self.assertRaises(RuntimeError): t.transcribe(p,b'', 'Persian')
    def test_required_models(self):
        self.assertEqual(t.required('Persian'),[t.VAD,t.PACKS['fa']])
        self.assertIn(t.LID,t.required('Auto'))

class BundledTests(unittest.TestCase):
    def test_all_defaults_available(self):
        for name in t.DEFAULT_LANGUAGES:
            for file in t.required(name):
                self.assertTrue((t.ASSETS/"models"/(file+".gz")).is_file(),file)
    def test_mixed_pack_distinct(self):
        self.assertEqual(t.LANGUAGES['Persian + English (Mixed)'],('fa','en-fa.tzf'))
    def test_local_extraction(self):
        with tempfile.TemporaryDirectory() as p:
            t.extract_model(t.VAD,pathlib.Path(p),lambda _:None)
            self.assertTrue((pathlib.Path(p)/t.VAD).stat().st_size>0)
