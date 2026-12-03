import unittest,sys,tempfile,json,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_quality as q
import ark_geometry as g
import numpy as np

def node(id,parent=None,level=1,source='inferred'):
 return dict(id=id,parent=parent,level=level,kind='assembly',source=source,objects=[id])
class QualityTests(unittest.TestCase):
 def test_graph(self):
  r=q.graph([node('truck'),node('cab','truck',2)],['truck','cab'])
  self.assertTrue(r['pass']);self.assertEqual(r['inferred'],['truck','cab'])
 def test_missing(self):
  self.assertFalse(q.graph([node('truck'),node('cab','truck')],['truck'])['pass'])
 def test_cycle(self):
  with self.assertRaises(ValueError):q.graph([node('a','b'),node('b','a')],['a','b'])
 def test_duplicate(self):
  with self.assertRaises(ValueError):q.graph([node('a'),node('a')],['a'])
 def test_orphan(self):
  with self.assertRaises(ValueError):q.graph([node('a','b')],['a'])
 def test_evidence(self):
  with self.assertRaises(ValueError):q.graph([node('a',source='observed')],['a'])
 def test_attachment(self):
  a=node('a');b=node('b','a');b['attachment']={'parent_point':[0,0,0],'child_point':[.1,0,0],'tolerance_m':.01}
  self.assertFalse(q.graph([a,b],['a','b'])['pass'])
 def test_landmarks(self):
  r=q.landmarks([[0,0],[100,100]],[[0,0],[102,100]],[200,200],.01)
  self.assertTrue(r['pass']);self.assertAlmostEqual(r['max_normalized'],2/math.hypot(200,200))
 def test_landmark_invalid(self):
  with self.assertRaises(ValueError):q.landmarks([[0,0]],[[0,0],[1,1]],[100,100],.01)
 def test_profiles(self):
  self.assertLess(q.profile('game')['max_triangles'],q.profile('cinematic')['max_triangles'])
 def test_budget_gate(self):
  self.assertFalse(q.budget('game',1000001,1024,1)['pass'])
 def test_material(self):
  self.assertTrue(q.material('paint',.3,.4,.15,.0,0.0003)['pass'])
  with self.assertRaises(ValueError):q.material('paint',.3,1.4,.15,0,0)
 def test_kinematics(self):
  self.assertTrue(q.rolling([0,1,2],[0,2,4],.5,.01)['pass'])
  self.assertFalse(q.rolling([0,1,2],[0,0,0],.5,.01)['pass'])
 def test_actuator(self):
  self.assertFalse(q.actuator([[0,0,0]],[[0,0,2]],[[0,0,1]],.01)['pass'])
 def test_gate(self):
  self.assertFalse(q.compare({'fidelity':.8},{'fidelity':.9},{'topology':False},['topology'],['fidelity'])['pass'])
  self.assertFalse(q.compare({'fidelity':.8},{'fidelity':.79},{'topology':True},['topology'],['fidelity'])['pass'])
  self.assertTrue(q.compare({'fidelity':.8},{'fidelity':.9},{'topology':True},['topology'],['fidelity'])['pass'])
 def test_unverified(self):
  self.assertFalse(q.compare({'fidelity':.8},{'fidelity':.9},{},['topology'],['fidelity'])['pass'])
 def test_no_regression_other_metric(self):
  self.assertFalse(q.compare({'a':.8,'b':.8},{'a':.9,'b':.7},{'t':True},['t'],['a','b'])['pass'])
 def test_surface(self):
  rings=[[[0,0,z],[1,0,z],[1,1,z],[0,1,z]] for z in [0,1,2]]
  m=g.section_loft(rings,8,12);self.assertTrue(m.is_watertight);self.assertTrue(m.is_winding_consistent);self.assertGreater(m.volume,0)
 def test_lathe(self):
  m=g.lathe([[.3,-.2],[.5,-.1],[.5,.1],[.3,.2]],48)
  self.assertTrue(m.is_watertight);self.assertGreater(m.volume,0)
 def test_pipe(self):
  m=g.pipe([[0,0,0],[0,0,1],[.5,0,2]],.1,24);self.assertTrue(m.is_watertight);self.assertGreater(m.volume,0)
 def test_bad_pipe(self):
  with self.assertRaises(ValueError):g.pipe([[0,0,0],[0,0,0]],.1,24)
 def test_detail_budget(self):
  with self.assertRaises(ValueError):g.lathe([[.3,-.2],[.5,-.1],[.5,.1],[.3,.2]],50000)
 def test_hash_guard(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'a').write_text('a');receipt=q.receipt(p,['a']);self.assertTrue(q.verify(p,receipt)['pass']);(p/'a').write_text('b');self.assertFalse(q.verify(p,receipt)['pass'])
 def test_path_escape(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):q.receipt(Path(d),['../x'])
if __name__=='__main__':unittest.main()
