import json, pathlib, tempfile, unittest, sys
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import ark_pipeline as runner

class StrictGate(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=pathlib.Path(self.tmp.name)
    def setup_pipeline(self, report, gate=True, warnings=None):
        stage={"id":"qa","script":"qa.py","engine":"python","outputs":["qa.json"]}
        if gate: stage["qa_report"]="qa.json"
        if warnings is not None: stage["allow_warnings"]=warnings
        (self.root/"qa.py").write_text("from pathlib import Path\nPath('qa.json').write_text("+repr(report)+")\n",encoding="utf8")
        (self.root/"next.py").write_text("from pathlib import Path\nPath('next.out').write_text('ok')\n",encoding="utf8")
        (self.root/"pipeline.json").write_text(json.dumps({"stages":[stage,{"id":"next","script":"next.py","engine":"python","outputs":["next.out"]}]}))
    def assert_rejected(self, report, message):
        self.setup_pipeline(report)
        self.assertFalse(runner.run(self.root))
        self.assertFalse((self.root/"next.out").exists())
        self.assertIn(message,runner.status(self.root)["stages"]["qa"]["error"])
    def test_false_report_exit_zero(self):
        self.assert_rejected('{"ok":true,"pass":false,"errors":["missing material"],"warnings":[]}',"QA")
    def test_malformed_report(self):
        self.assert_rejected('not json',"QA")
    def test_non_boolean_pass(self):
        self.assert_rejected('{"ok":true,"pass":"true","errors":[],"warnings":[]}',"QA")
    def test_missing_fields(self):
        self.assert_rejected('{"pass":true}',"QA")
    def test_inconsistent_errors(self):
        self.assert_rejected('{"ok":true,"pass":true,"errors":["bad mesh"],"warnings":[]}',"QA")
    def test_unapproved_warning(self):
        self.assert_rejected('{"ok":true,"pass":true,"errors":[],"warnings":["ground"]}',"QA")
    def test_approved_warning(self):
        self.setup_pipeline('{"ok":true,"pass":true,"errors":[],"warnings":["ground"]}',warnings=["ground"])
        self.assertTrue(runner.run(self.root))
    def test_good_report_resume_and_repair(self):
        self.setup_pipeline('{"ok":true,"pass":true,"errors":[],"warnings":[]}')
        self.assertTrue(runner.run(self.root))
        before=runner.status(self.root)["stages"]["qa"]["finished"]
        self.assertTrue(runner.run(self.root))
        self.assertEqual(before,runner.status(self.root)["stages"]["qa"]["finished"])
        (self.root/"qa.json").write_text('{"pass":false}')
        self.assertTrue(runner.run(self.root))
        self.assertGreater(runner.status(self.root)["stages"]["qa"]["finished"],before)
    def test_gate_must_be_declared_output(self):
        self.setup_pipeline('{}')
        m=json.loads((self.root/"pipeline.json").read_text())
        m["stages"][0]["qa_report"]="untracked.json"
        (self.root/"pipeline.json").write_text(json.dumps(m))
        with self.assertRaises(ValueError): runner.run(self.root)
    def test_toolchain_change_invalidates_checkpoint(self):
        self.setup_pipeline('{"ok":true,"pass":true,"errors":[],"warnings":[]}')
        with patch.object(runner,"toolchain_fingerprint",create=True,return_value={"version":"v1"}):
            self.assertTrue(runner.run(self.root))
        before=runner.status(self.root)["stages"]["qa"]["signature"]
        with patch.object(runner,"toolchain_fingerprint",create=True,return_value={"version":"v2"}):
            self.assertTrue(runner.run(self.root))
        self.assertNotEqual(before,runner.status(self.root)["stages"]["qa"]["signature"])
    def test_blender_command_isolation(self):
        with patch.object(runner,"blender_exe",return_value="blender"):
            cmd=runner.stage_command("blender",pathlib.Path("qa.py"),pathlib.Path("asset.blend"))
        self.assertLess(cmd.index("--factory-startup"),cmd.index("asset.blend"))
        self.assertLess(cmd.index("--disable-autoexec"),cmd.index("asset.blend"))
        self.assertIn("--python-exit-code",cmd)
if __name__=="__main__": unittest.main()
