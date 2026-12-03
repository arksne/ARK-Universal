import unittest, tempfile, pathlib, json, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from ark_pipeline import run, status
class Pipeline(unittest.TestCase):
 def test_resume_and_invalidated_artifact(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=pathlib.Path(tmp)
   (p/"a.py").write_text("from pathlib import Path\np=Path('count');p.write_text(str(int(p.read_text())+1) if p.exists() else '1');Path('a.out').write_text('ok')",encoding="utf8")
   (p/"b.py").write_text("from pathlib import Path\nassert Path('allow').exists();Path('b.out').write_text('ok')",encoding="utf8")
   (p/"pipeline.json").write_text(json.dumps({"stages":[{"id":"a","script":"a.py","outputs":["a.out"],"engine":"python"},{"id":"b","script":"b.py","outputs":["b.out"],"engine":"python"}]}))
   self.assertFalse(run(p))
   self.assertEqual(status(p)["stages"]["a"]["status"],"pass")
   (p/"allow").touch()
   self.assertTrue(run(p))
   self.assertEqual((p/"count").read_text(),"1")
   (p/"a.out").write_text("changed")
   self.assertTrue(run(p))
   self.assertEqual((p/"count").read_text(),"2")
 def test_path_escape(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=pathlib.Path(tmp);(p/"pipeline.json").write_text(json.dumps({"stages":[{"id":"x","script":"../evil.py","outputs":["x"],"engine":"python"}]}))
   with self.assertRaises(ValueError):run(p)
if __name__=="__main__":unittest.main()
