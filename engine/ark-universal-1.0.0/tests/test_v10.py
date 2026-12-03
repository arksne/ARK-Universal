import sys,unittest,tempfile,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_v10 as v
from ark_v10 import a,p,i
import numpy as np,cv2
from hypothesis import given,settings,strategies as st
class Animation(unittest.TestCase):
 def test_fabrik(self):
  r=a.fabrik([[0,0,0],[1,0,0],[2,0,0]],[1,1,0]);self.assertTrue(r['pass']);self.assertLess(r['target_error_m'],1e-4)
 def test_unreachable(self):
  r=a.fabrik([[0,0,0],[1,0,0],[2,0,0]],[3,0,0]);self.assertFalse(r['pass']);self.assertAlmostEqual(r['target_error_m'],1)
 def test_invalid_bone(self):
  with self.assertRaises(ValueError):a.fabrik([[0,0,0],[0,0,0]],[1,1,0])
 @settings(max_examples=30,deadline=None,database=None)
 @given(st.floats(min_value=.01,max_value=3,allow_nan=False,allow_infinity=False))
 def test_bone_length_property(self,x):
  r=a.fabrik([[0,0,0],[1,0,0],[2,0,0]],[x,.5,0]);self.assertLess(r['bone_error_m'],1e-8)
 def test_slerp(self):
  r=a.slerp([0,0,0,1],[0,0,1,0],[0,.5,1]);self.assertAlmostEqual(abs(r['quaternions'][1][2]),2**-.5)
 def test_retarget(self):
  r=a.retarget_rotations([[0,0,0,1]],[[0,0,0,1]],[[0,0,1,0]]);self.assertAlmostEqual(r['quaternions'][0][2],1)
 def test_contacts(self):
  self.assertFalse(a.contact_audit([[[.1,0,0]]],[[[0,0,0]]],[[True]])['pass'])
  self.assertTrue(a.contact_audit([[[.001,0,0]]],[[[0,0,0]]],[[True]])['pass'])
 def test_weights(self):
  self.assertFalse(a.weight_audit([[0,0]])['pass']);self.assertTrue(a.normalize_weights([[1,2,3,4,5]])['audit']['pass'])
 def test_no_weight_inference(self):
  with self.assertRaises(ValueError):a.normalize_weights([[0,0]])
 def test_matching(self):
  self.assertEqual(a.motion_match([[0,0],[1,1],[2,2]],[1,1],exclude=[1])['matches'][0]['index'],0)
 def test_loop(self):
  self.assertTrue(a.loop_audit([[[0,0,0]]]*4)['pass'])
  self.assertFalse(a.loop_audit([[[0,0,0]],[[1,0,0]],[[0,0,0]],[[0,0,0]]])['pass'])
 def test_smooth(self):
  r=a.smooth_motion([[x,0,0] for x in range(10)]);self.assertLess(r['max_displacement'],1e-9)
 def test_ccd_between_frames(self):
  r=a.moving_sphere_ccd([-2,0,0],[2,0,0],.2,[0,0,0],[0,0,0],.2);self.assertTrue(r['collision']);self.assertAlmostEqual(r['time_fraction'],.4)
 def test_ccd_miss(self):
  self.assertFalse(a.moving_sphere_ccd([-2,1,0],[2,1,0],.2,[0,0,0],[0,0,0],.2)['collision'])
 def test_balance(self):
  poly=[[-1,-1],[-1,1],[1,1],[1,-1]];self.assertTrue(a.balance([0,0,2],poly)['pass']);self.assertFalse(a.balance([2,0,2],poly)['pass'])
 def test_compress(self):
  self.assertEqual(a.compress_motion([[x,0,0] for x in range(20)])['frames'],[0,19])
 def test_compress_nontrivial(self):
  r=a.compress_motion([[x,np.sin(x),0] for x in range(20)],.02);self.assertTrue(r['pass']);self.assertLessEqual(r['max_error'],.02+1e-12)
class Vision(unittest.TestCase):
 def test_landmark(self):self.assertTrue(v.v.landmark_compare([[0,0]],[[.01,0]],1)['pass'])
 def test_depth(self):self.assertFalse(v.v.depth_compare([1,2],[1,3])['pass'])
 def test_silhouette(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);x=np.zeros((64,64),np.uint8);x[10:30,10:30]=255
   cv2.imwrite(str(root/'a.png'),x);cv2.imwrite(str(root/'b.png'),x);self.assertEqual(v.v.silhouette_compare(root,'a.png','b.png')['iou'],1)
 def test_optical(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);x=np.zeros((64,64),np.uint8);x[10:30,10:30]=255
   cv2.imwrite(str(root/'a.png'),x);cv2.imwrite(str(root/'b.png'),np.roll(x,3,axis=1));self.assertGreater(v.v.optical_flow(root,'a.png','b.png')['p95_px'],1)
class Production(unittest.TestCase):
 def test_graph(self):
  with tempfile.TemporaryDirectory() as d:
   tasks=[{'id':'a','operation':'weight_audit','args':{'weights':[[0,0]]}},{'id':'b','depends':['a'],'operation':'capabilities'}]
   r=v.dispatch('execute_graph',{'tasks':tasks},Path(d));self.assertFalse(r['pass']);self.assertEqual(r['results']['b']['status'],'blocked')
 def test_cycle(self):
  with self.assertRaises(ValueError):p.plan([{'id':'a','depends':['b']},{'id':'b','depends':['a']}])
 def test_hash(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'a').write_text('abc');h=p.digest(root/'a');self.assertTrue(p.artifact_verify(root,[{'file':'a','sha256':h}])['pass']);(root/'a').write_text('x');self.assertFalse(p.artifact_verify(root,[{'file':'a','sha256':h}])['pass'])
 def test_escape(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):p.safe(Path(d),'../x')
 def test_no_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);job={'operation':'capabilities','output':'out.json'};v.run(job,root)
   with self.assertRaises(FileExistsError):v.run(job,root)
 def test_candidate(self):
  self.assertEqual(p.candidate_select([{'id':'a','pass':True,'metrics':{'e':.1}},{'id':'b','pass':True,'metrics':{'e':.2}}],[{'key':'e','direction':'min','threshold':.15}])['ranked'][0]['id'],'a')
 def test_legacy(self):
  with tempfile.TemporaryDirectory() as d:
   r=v.run({'operation':'dependency_plan','args':{'tasks':[{'id':'a','depends':[]}]},'output':'legacy.json'},Path(d));self.assertTrue(r['pass'])
class External(unittest.TestCase):
 def test_duckdb(self):self.assertEqual(i.tabular_summary([{'x':1},{'x':3}],'x')['mean'],2)
 def test_z3_sat(self):
  self.assertTrue(i.linear_constraints(['x'],[{'terms':{'x':1},'op':'eq','rhs':2}])['pass'])
 def test_z3_unsat(self):
  self.assertFalse(i.linear_constraints(['x'],[{'terms':{'x':1},'op':'eq','rhs':2},{'terms':{'x':1},'op':'eq','rhs':3}])['pass'])
 def test_tree_sitter(self):
  self.assertEqual(i.python_structure('def f():\n  return 1\n')['symbols'][0]['name'],'f')
  self.assertFalse(i.python_structure('def :')['pass'])
