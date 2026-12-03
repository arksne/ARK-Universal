import sys,json,unittest,tempfile,math
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import ark_complete21 as c,ark_v20 as a,ark_bake_quality21 as b,ark_visual as v
class CompletionTests(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.root=Path(self.d.name)
 def tearDown(self):self.d.cleanup()
 def test_static_inverse_dynamics(self):
  r=c.inverse_dynamics_planar([[0.]]*5,[1.],[2.],[.5],[.1],[[0,0]]*5,[[0,0]]*5)
  self.assertTrue(r['pass']);self.assertTrue(np.allclose(np.array(r['torques_Nm'])[:,0],9.81));self.assertTrue(np.allclose(np.array(r['root_reaction_N'])[:,1],19.62))
 def test_external_load_cancels_gravity(self):
  r=c.inverse_dynamics_planar([[0.]]*5,[1.],[2.],[.5],[.1],[[0,0]]*5,[[0,9.81]]*5)
  self.assertTrue(np.allclose(r['torques_Nm'],0))
 def test_loop_mesh_real_source(self):
  p=ROOT/'completion-v001';import shutil
  shutil.copyfile(p/'limb_high.obj',self.root/'hi.obj')
  s=[{'center':[0,0,z],'axis':[0,0,1]} for z in [.1,.3,.5,.7,.9]]
  r=c.anatomical_loops(self.root,'hi.obj',s,'lo.obj',segments=16,joint_loops={'elbow':2})
  self.assertTrue(r['pass']);self.assertEqual(r['quad_faces'],64);self.assertEqual(len(r['joint_loops']['elbow']),16)
  with self.assertRaises(ValueError):c.anatomical_loops(self.root,'hi.obj',s,'bad.obj',segments=16,joint_loops={'invalid':0})
 def test_repair_rejects_holdout(self):
  a0=np.zeros((64,64,4),np.uint8);a0[4:60,4:60]=[100,120,150,255]
  b0=a0.copy();b0[4:32,4:60,:3]=[60,70,100];b0[32:60,4:60,:3]=[200,240,250]
  cv2.imwrite(str(self.root/'r.png'),a0);cv2.imwrite(str(self.root/'c.png'),b0)
  r=c.bounded_repair(self.root,'r.png','c.png',[{'id':'train','rect':[5,5,52,25]},{'id':'held','rect':[5,33,52,25],'holdout':True}],'out.png')
  self.assertFalse(r['pass'])
 def test_required_adapters(self):
  x=a.caps();self.assertTrue(all(n in x['new_operations'] for n in ['anatomical_loops','sew_patterns','inverse_dynamics_planar','neural_depth_surface','opensim_inverse','bake_quality']))
  self.assertTrue(all(n in x['workers'] for n in ['limb_bake_rig','human_template','rigify_human','render_repair','cloth_pattern','bake_compare']))
 def test_actual_bake_hash_and_quality(self):
  r=b.bake_quality(ROOT/'completion-v001','limb_transfer.blend','bake_compare_internal.json')
  self.assertTrue(r['pass']);self.assertEqual(len(r['views']),2)
 def test_neural_pin(self):
  self.assertEqual(v.digest(ROOT/'models'/'depth-anything-v2-small-fp32.onnx'),'afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c')
 def test_actual_cloth_gap(self):
  r=json.loads((ROOT/'completion-v001'/'native_cloth_gap_internal.json').read_text());self.assertTrue(r['pass']);self.assertGreater(r['history'][0]['max_seam_gap_m'],.007);self.assertLess(r['max_final_seam_gap_m'],.001)
 def test_recorded_dynamics(self):
  p=ROOT/'completion-v001';r=json.loads((p/'opensim_gait_report_v2.json').read_text());self.assertTrue(r['pass']);self.assertEqual(r['rows'],73);self.assertEqual(r['coordinates'],23);self.assertEqual(v.digest(p/r['outputs']['file']),r['outputs']['sha256'])
if __name__=='__main__':unittest.main()
