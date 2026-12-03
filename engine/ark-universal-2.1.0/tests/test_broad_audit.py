import sys,unittest,tempfile,math,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a,ark_deep21 as d,ark_roblox21 as rb
class BroadAudit(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def test_registry_rejects_extra_parameters_all_routes(self):
  for name in a.operation_registry():
   with self.subTest(op=name):
    with self.assertRaises(ValueError):a.validate({'operation':name,'args':{'__unknown_fixture_parameter__':True},'output':'report.json'},self.root)
  self.assertFalse((self.root/'report.json').exists())
 def test_registry_required_arguments(self):
  import inspect
  count=0
  for name,e in a.operation_registry().items():
   if any(p.default is inspect.Parameter.empty for p in e['signature'].parameters.values()):
    with self.subTest(op=name):
     with self.assertRaises(ValueError):a.validate({'operation':name,'output':'report.json'},self.root)
    count+=1
  self.assertGreater(count,100)
 def test_fractional_graph_index_rejected(self):
  with self.assertRaises(ValueError):d.template_fit([[0,0,0],[1,0,0],[2,0,0]],[[0.2,1],[1,2]],[{'vertex':0,'target':[0,0,0]}])
 def test_nonfinite_and_empty_motion_parameters(self):
  with self.assertRaises(ValueError):d.joint_limits([[[0,0,0]],[[0,0,0]]],[[[-1,1]]*3],fps=float('nan'))
  with self.assertRaises(ValueError):d.spring_track([[],[]])
 def test_retarget_budget_and_short_clip_endpoints(self):
  q=[[[0,0,0,1]],[[0,0,1,0]]];b=[[0,0,0,1]]
  with self.assertRaises(ValueError):d.retarget_local(q,b,.001,24)
  r=d.retarget_local(q,b,240,1)
  self.assertEqual(len(r['times_s']),2)
  self.assertAlmostEqual(r['times_s'][-1],1/240)
  self.assertAlmostEqual(abs(r['quaternions'][-1][0][2]),1)
 def test_texture_dimensions_and_ids(self):
  with self.assertRaises(ValueError):d.texture_budget([{'id':'a','width':8,'height':8,'min_side':0}],.000001)
  with self.assertRaises(ValueError):d.texture_budget([{'id':'a','width':8,'height':8}]*2,1)
 def test_sweep_duplicate_centers_no_output(self):
  with self.assertRaises(ValueError):d.sweep_mesh(self.root,[{'center':[0,0,z],'radii':[.1,.1]} for z in [0,1,1,2]],'bad.ply')
  self.assertFalse((self.root/'bad.ply').exists())
 def test_roblox_fractional_face_indices_rejected(self):
  import numpy as np
  with self.assertRaises(ValueError):rb.triangles(np.array([[0,0,0],[1,0,0],[0,1,0]],float),[[0.2,1,2]])
if __name__=='__main__':unittest.main()
