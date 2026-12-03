import sys,tempfile,unittest,json
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_roblox21 as r
import ark_v20 as d
class RobloxTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def tooth(self,name='T'):
  return {'name':name,'kind':'tooth','parameters':{'kind':'canine','width':.009,'depth':.008,'height':.011,'root_length':.012,'segments':16}}
 def test_lua_delimiters(self):
  for s in ['abc]','abc]=','[[]]','x]===]z','abc','',']===']:
   lit=r.literal(s);n=lit.index('[',1)-1;end=']'+'='*n+']';self.assertEqual(lit.find(end),len(lit)-len(end))
 def test_real_mesh_and_hash(self):
  report=r.mesh_package(self.root,[self.tooth()],'mesh.json')
  self.assertTrue(report['pass']);self.assertEqual(report['package']['sha256'],r.digest(self.root/'mesh.json'))
  m=json.loads((self.root/'mesh.json').read_text())['meshes'][0];self.assertTrue(m['meta']['closed']);self.assertTrue(all(len(t)==3 and min(t)>0 for t in m['triangles']))
  with self.assertRaises(FileExistsError):r.mesh_package(self.root,[self.tooth()],'mesh.json')
 def test_duplicate_rejected(self):
  with self.assertRaises(ValueError):r.mesh_package(self.root,[self.tooth(),self.tooth()],'mesh.json')
 def test_budget_rejected(self):
  with self.assertRaises(ValueError):r.mesh_package(self.root,[self.tooth()],'mesh.json',budget={'per_mesh_triangles':10})
 def test_stale_package_rejected(self):
  (self.root/'mesh.json').write_text('{}')
  with self.assertRaises(ValueError):r._package(self.root,{'file':'mesh.json','sha256':'bad'})
 def test_topology_reject_degenerate(self):
  with self.assertRaises(ValueError):r.triangles(np.array([[0.,0,0],[1.,0,0],[2.,0,0]]),[(0,1,2)])
 def test_dispatch(self):
  a=d.run({'operation':'roblox_mesh_package','args':{'features':[self.tooth()],'package':'mesh.json'},'output':'report.json'},self.root);self.assertTrue(a['pass']);self.assertTrue((self.root/'report.json').exists())
if __name__=='__main__':unittest.main()
