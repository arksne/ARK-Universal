import unittest,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_v10 import adv,ipc
class Advanced(unittest.TestCase):
 def test_point_triangle(self):
  t=[[-1,-1,0],[1,-1,0],[0,1,0]];r=ipc.point_triangle_ccd([0,0,1],t,[0,0,-1],t);self.assertTrue(r['collision']);self.assertLessEqual(r['time_fraction'],.5)
 def test_point_triangle_miss(self):
  t=[[-1,-1,0],[1,-1,0],[0,1,0]];self.assertFalse(ipc.point_triangle_ccd([3,0,1],t,[3,0,-1],t)['collision'])
 def test_edge(self):
  a=[[-1,0,1],[1,0,1]];b=[[0,-1,0],[0,1,0]];c=[[-1,0,-1],[1,0,-1]];self.assertTrue(ipc.edge_edge_ccd(a,b,c,b)['collision'])
 def test_usd(self):
  with tempfile.TemporaryDirectory() as d:self.assertTrue(adv.usd_mesh_roundtrip(Path(d),[[0,0,0],[1,0,0],[0,1,0]],[[0,1,2]],'mesh.usda')['pass'])
 def test_materialx(self):
  with tempfile.TemporaryDirectory() as d:self.assertTrue(adv.materialx_surface(Path(d),[.2,.1,.05],.4,.1,'m.mtlx')['pass'])
 def test_mujoco(self):
  r=adv.pendulum_sim(steps=500);self.assertTrue(r['pass']);self.assertLess(r['min_angle_rad'],0)
 def test_libigl(self):
  r=adv.harmonic_scalar([[0,0,0],[1,0,0],[1,1,0],[0,1,0],[.5,.5,0]],[[0,1,4],[1,2,4],[2,3,4],[3,0,4]],[0,1,2,3],[0,1,1,0]);self.assertTrue(r['pass']);self.assertAlmostEqual(r['values'][4],.5)
 def test_optuna(self):self.assertLess(adv.optimize_quadratic([[-1,1]],[.3],trials=30)['best_value'],.03)
 def test_trace(self):self.assertTrue(adv.trace_graph(['a','b'])['pass'])
