"""Headless regression checks using the real application methods and mocked Quartz."""
import ast, importlib.util, json, pathlib, sys, tempfile, types, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
q=types.ModuleType('Quartz')
for i,n in enumerate(('Control','Shift','Alternate','Command')): setattr(q,'kCGEventFlagMask'+n,1<<(17+i))
sys.modules['Quartz']=q
spec=importlib.util.spec_from_file_location('mac_keyboard',ROOT/'mac_keyboard.py'); mac=importlib.util.module_from_spec(spec); spec.loader.exec_module(mac)
class Var:
    def __init__(self,v=''): self.v=v
    def set(self,v): self.v=v
    def get(self): return self.v
class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.cfg=pathlib.Path(self.tmp.name)/'settings.json'
        self.settings={'hotkey':'ctrl+space','model':'keep-me'}
        tree=ast.parse((ROOT/'gemini_voice.py').read_text()); cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ('handle_diag','commit_hotkey','use_detected')]
        ns={'MAC':True,'mac_keys':mac.parse,'settings':self.settings,'CFG':self.cfg,'json':json}
        exec(compile(ast.Module(body=[cls],type_ignores=[]),'<actual App methods>','exec'),ns)
        self.app=ns['App'](); a=self.app
        a.vars={'hotkey':Var('ctrl+space')}; a.hook=types.SimpleNamespace(code=49,mask=q.kCGEventFlagMaskControl,held=False,active=False)
        a.diag_mode='record'; a.diag_count=0; a.diag_letter_count=0; a.diag_candidate=None; a.diag_down=False; a.diag_matches=0; a.last_detected=None; a.diag_status=Var(); a.diag_detail=Var(); a.status=Var(); a.end_diag=lambda msg: a.diag_status.set(msg)
    def test_known_combo(self):
        a=self.app; a.handle_diag(('down',49,'ctrl+shift+space','ctrl+shift',True),local=True); self.assertEqual(a.vars['hotkey'].get(),'ctrl+shift+space'); self.assertEqual(a.hook.mask,q.kCGEventFlagMaskControl|q.kCGEventFlagMaskShift); self.assertEqual(json.loads(self.cfg.read_text())['model'],'keep-me')
        a.diag_mode='test'; a.diag_candidate=None; a.handle_diag(('down',49,'ctrl+shift+space','ctrl+shift',True)); a.handle_diag(('up',49,'space','',True)); self.assertEqual(a.diag_matches,1)
    def test_unmapped_and_single(self):
        a=self.app; a.handle_diag(('down',105,'keycode-105','',False),local=True); self.assertEqual(a.vars['hotkey'].get(),'keycode-105'); self.assertEqual(a.hook.code,105); self.assertEqual(a.hook.mask,0)
    def test_disk_error_does_not_block_ui(self):
        self.cfg.mkdir(); a=self.app; a.handle_diag(('down',40,'ctrl+k','ctrl',True),local=True); self.assertEqual(a.vars['hotkey'].get(),'ctrl+k'); self.assertIn('disk save failed',a.diag_status.get()); self.cfg.rmdir(); a.use_detected(); self.assertEqual(json.loads(self.cfg.read_text())['hotkey'],'ctrl+k')
    def test_zero_keycode_a_and_local_global_separation(self):
        a=self.app; flags=q.kCGEventFlagMaskControl|q.kCGEventFlagMaskShift
        combo,mods=mac.describe_key(0,flags)
        self.assertEqual(combo,'ctrl+shift+a')
        a.handle_diag(('down',0,combo,mods,True))
        self.assertEqual(a.vars['hotkey'].get(),'ctrl+space')
        a.handle_diag(('down',0,combo,mods,True),local=True)
        self.assertEqual(a.hook.code,0); self.assertEqual(a.vars['hotkey'].get(),combo)
        a.diag_mode='test'; a.diag_candidate=None
        a.handle_diag(('down',0,combo,mods,True)); a.handle_diag(('up',0,'a','',True))
        self.assertEqual(a.diag_matches,1)
    def test_missing_event_modifiers_recovered(self):
        from unittest.mock import patch
        with patch.object(q,'kCGEventSourceStateCombinedSessionState',0,create=True), patch.object(q,'kCGEventSourceStateHIDSystemState',1,create=True), patch.object(q,'CGEventSourceFlagsState',lambda source: 0,create=True), patch.object(q,'CGEventSourceKeyState',lambda source,k: k in (59,56),create=True):
            combo,mods=mac.describe_key(0,mac.effective_flags(0))
            self.assertEqual(combo,'ctrl+shift+a')
            self.app.handle_diag(('down',0,combo,mods,True),local=True)
            self.assertEqual(json.loads(self.cfg.read_text())['hotkey'],combo)
    def test_ctrl_v_from_session_flags(self):
        from unittest.mock import patch
        with patch.object(q,'kCGEventSourceStateCombinedSessionState',0,create=True), patch.object(q,'kCGEventSourceStateHIDSystemState',1,create=True), patch.object(q,'CGEventSourceFlagsState',lambda source: q.kCGEventFlagMaskControl if source==0 else 0,create=True), patch.object(q,'CGEventSourceKeyState',lambda source,k: False,create=True):
            self.assertEqual(mac.describe_key(9,mac.effective_flags(0)),('ctrl+v','ctrl'))
    def test_modifier_only_rejected(self):
        with self.assertRaises(ValueError): mac.parse('ctrl+shift')
if __name__=='__main__': unittest.main()
