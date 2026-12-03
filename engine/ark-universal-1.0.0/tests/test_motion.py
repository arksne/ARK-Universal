import sys,unittest,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_v10 import m
class Motion(unittest.TestCase):
 def test_ccd(self):
  r=m.ccd_ik([[0,0,0],[1,0,0],[2,0,0]],[1,1,0]);self.assertTrue(r['pass']);self.assertLess(r['bone_error_m'],1e-8)
 def test_jacobian(self):
  self.assertTrue(m.jacobian_ik([1,1],[1,1])['pass'])
 def test_jacobian_unreachable(self):
  self.assertFalse(m.jacobian_ik([1,1],[3,0])['pass'])
 def test_decay(self):
  r=m.inertial_decay([1,0,0],[0,0,0],.2,1/24,200);self.assertLess(np.linalg.norm(r['offsets'][-1]),1e-6)
 def test_gait(self):
  f=m.gait_targets()['frames'];self.assertEqual(len(f),49)
  for a,b in zip(f,f[1:]):
   for j in range(2):
    if a['active'][j] and b['active'][j]:self.assertAlmostEqual(a['feet'][j][0],b['feet'][j][0])
 def test_weight_seed(self):
  r=m.segment_weights([[.01,0,0],[1.99,0,0]],[[[0,0,0],[1,0,0]],[[1,0,0],[2,0,0]]]);self.assertTrue(r['audit']['pass']);self.assertGreater(r['weights'][0][0],.99)
