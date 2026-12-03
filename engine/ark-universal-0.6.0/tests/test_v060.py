import sys,unittest,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_deep_research import evidence_audit, dependency_plan, knowledge_search
from ark_deep_geometry import mesh_perception, mesh_repair, mass_properties, swept_aabb, gear_mesh, cylinder_assembly, anatomy_mesh
from ark_deep_reference import triangulate_tracks
import numpy as np, trimesh
class DeepCore(unittest.TestCase):
 def test_source_independence(self):
  s=[{'id':'a','origin':'same','source_type':'primary','locator':'https://a.example/a'},{'id':'b','origin':'same','source_type':'secondary','locator':'https://b.example/a'}]
  r=evidence_audit(s,[{'id':'c','text':'claim','required':True,'evidence':[{'source':'a','stance':'support','excerpt':'a'},{'source':'b','stance':'support','excerpt':'b'}]}],2)
  self.assertFalse(r['pass'])
 def test_contradiction(self):
  s=[{'id':'a','origin':'a','source_type':'primary','locator':'https://a.example/a'},{'id':'b','origin':'b','source_type':'primary','locator':'https://b.example/a'}]
  r=evidence_audit(s,[{'id':'c','text':'claim','required':True,'evidence':[{'source':'a','stance':'support','excerpt':'a'},{'source':'b','stance':'contradict','excerpt':'b'}]}],1)
  self.assertFalse(r['pass'])
 def test_plan(self):
  self.assertEqual(dependency_plan([{'id':'c','depends':['a','b']},{'id':'a','depends':[]},{'id':'b','depends':[]}])['waves'],[['a','b'],['c']])
  self.assertFalse(dependency_plan([{'id':'a','depends':['b']},{'id':'b','depends':['a']}])['pass'])
 def test_knowledge(self):
  self.assertEqual(knowledge_search([{'id':'a','text':'wheel geometry','tags':['truck']},{'id':'b','text':'skin material','tags':[]}],'wheel')[0]['id'],'a')
 def test_perception(self):
  r=mesh_perception(trimesh.creation.box(),rays=[[-2,0,0,1,0,0]],plane={'origin':[0,0,0],'normal':[0,0,1]})
  self.assertAlmostEqual(r['rays'][0]['distance'],1.5,places=5);self.assertAlmostEqual(r['section']['length'],4,places=5)
 def test_repair(self):
  m=trimesh.creation.box();m.faces=np.vstack([m.faces,m.faces[0], [0,0,0]])
  n,r=mesh_repair(m,1e-6);self.assertTrue(n.is_watertight);self.assertEqual(len(n.faces),12)
 def test_mass(self):
  r=mass_properties(trimesh.creation.box(extents=[2,3,4]),1000);self.assertAlmostEqual(r['mass_kg'],24000);self.assertAlmostEqual(r['inertia_kg_m2'][0][0],50000)
 def test_sweep(self):
  r=swept_aabb([-2,0,0],[-1,1,1],[4,0,0],[0,0,0],[1,1,1],[0,0,0]);self.assertTrue(r['hit']);self.assertAlmostEqual(r['entry'],.25)
  self.assertFalse(swept_aabb([-2,2,0],[-1,3,1],[4,0,0],[0,0,0],[1,1,1],[0,0,0])['hit'])
 def test_gear(self):
  m=gear_mesh(20,.005,.02,.012);self.assertTrue(m.is_watertight);self.assertGreater(m.volume,0)
 def test_cylinder(self):
  p=cylinder_assembly(.2,.04,.025,.1);self.assertEqual(set(p),{'barrel','rod','cap'});self.assertTrue(all(m.is_watertight for m in p.values()))
 def test_anatomy(self):
  m=anatomy_mesh([{'start':[0,0,0],'end':[0,0,.4],'radius':.1},{'start':[0,0,.4],'end':[.2,0,.65],'radius':.08}],.025);self.assertTrue(m.is_watertight)
 def test_triangulation(self):
  p1=[[100,0,0,0],[0,100,0,0],[0,0,1,0]];p2=[[100,0,0,-100],[0,100,0,0],[0,0,1,0]]
  r=triangulate_tracks([p1,p2],[[[20,10],[-30,10]]],1);self.assertTrue(r['pass']);np.testing.assert_allclose(r['points'][0],[.4,.2,2],atol=1e-7)
