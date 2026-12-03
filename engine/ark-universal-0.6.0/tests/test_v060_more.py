import sys,unittest,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import numpy as np,cv2
from PIL import Image
from ark_deep_reference import dense_stereo
from ark_deep_knowledge import scene_diff
class More(unittest.TestCase):
 def test_dense(self):
  rng=np.random.default_rng(17);g=rng.integers(0,256,(240,400),np.uint8);g=cv2.GaussianBlur(g,(3,3),0);h=np.zeros_like(g);h[:,:-20]=g[:,20:]
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);Image.fromarray(g).save(p/'a.png');Image.fromarray(h).save(p/'b.png')
   r=dense_stereo(p,'a.png','b.png',200,.2,200,120,64,5,.1,100,4)
   self.assertTrue(r['pass'],r.get('count'));self.assertGreater(r['count'],500);self.assertAlmostEqual(r['median_depth_m'],2,delta=.05)
 def test_scene_diff(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);m=np.eye(4);n=m.copy();n[0,3]=.2
   for name,mat in [('a',m),('b',n)]:
    (p/(name+'.json')).write_text(json.dumps({'pass':True,'asset_sha256':name,'materials':{},'frames':[{'objects':[{'id':'box','type':'MESH','world_matrix':mat.tolist()}]}]}))
   r=scene_diff(p,'a.json','b.json');self.assertEqual(r['changed'][0]['fields'],['translation']);self.assertAlmostEqual(r['changed'][0]['translation_m'],.2)
