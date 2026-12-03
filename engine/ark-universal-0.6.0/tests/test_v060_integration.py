import sys,unittest,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import numpy as np,trimesh
from PIL import Image
from ark_deep_reference import stereo_reconstruct,reference_scan,reference_coverage,crop_reference
from ark_deep_geometry import decimate,surface_reconstruct,suspension_response
from ark_deep_research import symbolic_check,code_inspect,impact_analysis
from ark_uv_quality import uv_quality
from ark_v6 import run
class DeepIntegration(unittest.TestCase):
 def test_uv_shared_edges(self):
  t=[[[0,0],[1,0],[0,1]],[[1,0],[1,1],[0,1]]]
  r=uv_quality(t,[.5,.5],1024);self.assertTrue(r['pass']);self.assertEqual(r['overlaps'],0);self.assertAlmostEqual(r['texel_density']['median_px_per_m'],1024)
 def test_uv_overlap(self):
  t=[[[0,0],[1,0],[0,1]],[[.1,.1],[.8,.1],[.1,.8]]];r=uv_quality(t);self.assertFalse(r['pass']);self.assertEqual(r['overlaps'],1)
 def test_uv_budget(self):
  t=[[[0,0],[1,0],[0,1]]]*3;self.assertFalse(uv_quality(t,max_pairs=1)['complete'])
 def test_decimation(self):
  m=trimesh.creation.icosphere(subdivisions=2);n,r=decimate(m,160,.04,400);self.assertTrue(r['pass'],r);self.assertLessEqual(len(n.faces),160)
 def test_dynamics(self):
  r=suspension_response(100,2000,500,.1,2);self.assertTrue(r['pass']);self.assertLess(r['final_energy_j'],r['initial_energy_j']*.1)
 def test_symbolic(self):
  self.assertTrue(symbolic_check('(x+1)**2-(x*x+2*x+1)',['x'])['pass'])
  with self.assertRaises(ValueError):symbolic_check('__import__("os")',['x'])
 def test_code(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'a.py').write_text('import os\ndef add(x,y):\n return x+y\n')
   self.assertEqual(code_inspect(p,['a.py'])['files'][0]['symbols'][0]['name'],'add')
 def test_impact(self):
  self.assertEqual(impact_analysis([['a','b'],['b','c']],['a'])['affected'],['a','b','c'])
 def test_stereo_images(self):
  import cv2
  rng=np.random.default_rng(1);g=rng.integers(0,256,(320,480),np.uint8);g=cv2.GaussianBlur(g,(3,3),0)
  # known plane 2m, f=200, baseline=.2m -> disparity 20 pixels
  h=np.zeros_like(g);h[:,:-20]=g[:,20:]
  P=[[200,0,240,0],[0,200,160,0],[0,0,1,0]];Q=[[200,0,240,-40],[0,200,160,0],[0,0,1,0]]
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);Image.fromarray(g).save(p/'left.png');Image.fromarray(h).save(p/'right.png')
   r=stereo_reconstruct(p,'left.png','right.png',P,Q,1,2500,20);self.assertTrue(r['pass'],r.get('reason'));self.assertAlmostEqual(float(np.median(np.array(r['points'])[:,2])),2,delta=.05)
   self.assertEqual(reference_scan(p,['left.png'])['images'][0]['width'],480)
   self.assertTrue(crop_reference(p,'left.png',[10,10,100,100],'crop.png')['pass'])
 def test_surface(self):
  m=trimesh.creation.icosphere(subdivisions=3);p=m.vertices;n=m.vertex_normals
  out,r=surface_reconstruct(p.tolist(),n.tolist(),5);self.assertTrue(r['pass'],r);self.assertGreater(len(out.faces),100)
 def test_coverage(self):
  r=reference_coverage(['wheel','engine'],[{'id':'front','observed_parts':['wheel']}]);self.assertFalse(r['pass']);self.assertIn('engine',r['gaps'])
 def test_cli_outputs(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);r=run({'operation':'gear_mesh','args':{'teeth':20,'module':.005,'width':.02,'bore_radius':.012,'mesh_output':'gear.obj'},'output':'result.json'},p);self.assertTrue(r['pass']);self.assertTrue((p/'gear.obj').exists())
   with self.assertRaises(ValueError):run({'operation':'gear_mesh','args':{},'output':'result.json'},p)
   r=run({'operation':'mesh_perception','args':{'mesh':'gear.obj'},'output':'scan.json'},p);self.assertTrue(r['watertight'])
