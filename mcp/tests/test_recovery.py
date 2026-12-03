import json, pathlib, subprocess, sys, tempfile, time, unittest, os

RUNNER=pathlib.Path(__file__).resolve().parents[1]/"scripts"/"ark_pipeline.py"
def wait_file(p, seconds=12):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if p.exists(): return
        time.sleep(.03)
    raise AssertionError("Timed out waiting for "+str(p))
def create(p):
    p.mkdir()
    (p/"a.py").write_text("from pathlib import Path\nPath('a.out').write_text('ok')\n",encoding="utf8")
    (p/"b.py").write_text("""from pathlib import Path
import subprocess, sys, time
if not Path('allow').exists():
    subprocess.Popen([sys.executable,'-c',"from pathlib import Path; import time; time.sleep(2); Path('late').write_text('orphan')"])
    Path('started').touch()
    time.sleep(2.5)
Path('b.out').write_text('ok')
""",encoding="utf8")
    (p/"pipeline.json").write_text(json.dumps({"stages":[{"id":"a","script":"a.py","engine":"python","outputs":["a.out"]},{"id":"b","script":"b.py","engine":"python","outputs":["b.out"]}]}))
def launch(p):
    return subprocess.Popen([sys.executable,str(RUNNER),"run",str(p)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
def finish(proc):
    out,_=proc.communicate(timeout=20)
    return proc.returncode,out
class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p=pathlib.Path(self.tmp.name)/"one"
        create(self.p)
    def test_same_project_exclusion(self):
        first=launch(self.p)
        try:
            wait_file(self.p/"started")
            code,out=finish(launch(self.p))
            self.assertNotEqual(code,0)
            self.assertIn("Pipeline already running",out)
        finally:
            code,out=finish(first)
            self.assertEqual(code,0,out)
    def test_distinct_projects_overlap(self):
        other=self.p.parent/"two"
        create(other)
        a=launch(self.p); b=launch(other)
        try:
            wait_file(self.p/"started")
            wait_file(other/"started")
            self.assertIsNone(a.poll())
            self.assertIsNone(b.poll())
        finally:
            for proc in (a,b):
                code,out=finish(proc)
                self.assertEqual(code,0,out)
    @unittest.skipUnless(os.name=="nt","Windows crash containment")
    def test_parent_crash_kills_stage_tree_and_resumes(self):
        proc=launch(self.p)
        try:
            wait_file(self.p/"started")
            prior=json.loads((self.p/".ark/state.json").read_text())
            self.assertEqual(prior["stages"]["a"]["status"],"pass")
            proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()
            (self.p/"allow").touch()
            code,out=finish(launch(self.p))
            self.assertEqual(code,0,out)
            self.assertIn("SKIP a",out)
            self.assertIn("PASS b",out)
            time.sleep(2.8)
            self.assertFalse((self.p/"late").exists(),"Orphan descendant wrote after parent crash")
            current=json.loads((self.p/".ark/state.json").read_text())
            self.assertEqual(current["status"],"completed")
            self.assertEqual(current["stages"]["a"]["finished"],prior["stages"]["a"]["finished"])
        finally:
            if proc.poll() is None: proc.kill(); proc.wait()
            if not proc.stdout.closed: proc.stdout.close()
if __name__=="__main__":unittest.main()
