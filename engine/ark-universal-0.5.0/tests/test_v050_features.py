import json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import trimesh
from ark_features import bolt,rivet,washer
from ark_adaptive import layer_recipe
from ark_review import review
from ark_quality import sha
class Features(unittest.TestCase):
 def test_meshes(self):
  for fn,args in [(bolt,(.01,.03,.02,.009)),(rivet,(.01,.03,.02,.009)),(washer,(.01,.02,.003))]:
   v,f=fn(*args); faces=[]
   for p in f:
    faces.extend([(p[0],p[i],p[i+1]) for i in range(1,len(p)-1)])
   m=trimesh.Trimesh(vertices=v,faces=faces,process=True);m.fix_normals()
   self.assertTrue(m.is_watertight);self.assertTrue(m.is_winding_consistent);self.assertGreater(m.volume,0)
 def test_material_bounds(self):
  with self.assertRaises(ValueError):layer_recipe([.3,.4,.5],.4,0,wear={'color':[.5,.5,.5],'coverage':2,'scale':1,'roughness':.4})
 def test_hash_guard(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'a.blend').write_bytes(b'asset');(p/'r.png').write_bytes(b'x'*50)
   (p/'tech.json').write_text(json.dumps({'pass':True,'blend_sha256':sha(p/'a.blend')}))
   spec=dict(asset='a.blend',technical_report='tech.json',required_views=['front'],views=[dict(view='front',render='r.png',sha256=sha(p/'r.png'),reviewer='fixture',reviewed=True,observations=[dict(id="fixture",severity="info",area="shape",observation="synthetic hash test",action="none")])])
   self.assertTrue(review(p,spec)['pass']);(p/'r.png').write_bytes(b'y'*50)
   with self.assertRaises(ValueError):review(p,spec)
 def test_stale_technical(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'a.blend').write_bytes(b'asset');(p/'tech.json').write_text(json.dumps({'pass':True,'blend_sha256':'stale'}))
   with self.assertRaises(ValueError):review(p,dict(asset='a.blend',technical_report='tech.json'))
