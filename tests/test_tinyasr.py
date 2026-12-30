import io, sys, wave, struct, tempfile, unittest, ast, pathlib
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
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
    def test_missing_offline_never_downloads(self):
        with tempfile.TemporaryDirectory() as p, patch.object(t,'urlopen') as net:
            with self.assertRaises(RuntimeError): t.transcribe(p,b'', 'Persian')
            net.assert_not_called()
    def test_local_route_not_cloud(self):
        text=(pathlib.Path(__file__).resolve().parents[1]/'gemini_voice.py').read_text()
        tree=ast.parse(text)
        tree=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        for name in ('stop','test'):
            fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
            routes=[n for n in ast.walk(fn) if isinstance(n,ast.IfExp) and ast.unparse(n.test)=='offline']
            self.assertTrue(any('tinyasr_engine.transcribe' in ast.unparse(n.body) and 'api(' in ast.unparse(n.orelse) for n in routes))
    def test_required_models(self):
        self.assertEqual(t.required('Persian'),[t.VAD,t.PACKS['fa']])
        self.assertIn(t.LID,t.required('Auto'))

class BundledTests(unittest.TestCase):
    def test_all_defaults_available(self):
        for name in t.DEFAULT_LANGUAGES:
            self.assertTrue(t.bundled(name),name)
    def test_mixed_pack_distinct(self):
        self.assertEqual(t.LANGUAGES['Persian + English (Mixed)'],('fa','en-fa.tzf'))
    def test_extraction_uses_no_network(self):
        with tempfile.TemporaryDirectory() as p, patch.object(t,'urlopen') as net:
            t.extract_model(t.VAD,pathlib.Path(p),lambda _:None,False)
            self.assertTrue((pathlib.Path(p)/t.VAD).stat().st_size>0)
            net.assert_not_called()
    def test_other_languages_explicit(self):
        self.assertEqual(t.required('French'),[t.VAD,'fr-de.tzf'])
        with tempfile.TemporaryDirectory() as p, patch.object(t,'urlopen') as net:
            with self.assertRaises(RuntimeError):
                t.extract_model('fr-de.tzf',pathlib.Path(p),lambda _:None,False)
            net.assert_not_called()
