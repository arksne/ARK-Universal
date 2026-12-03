"""Regression tests for ARK-001..008. Synthetic fixtures only."""
import sys, tempfile, unittest, json
from pathlib import Path
import cv2, numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20
import ark_production21 as p, ark_fx_quality21 as fx, ark_character21 as ch, ark_gate as g, ark_visual as v, ark_appearance_manifest3 as lod
import vision
sys.path.append(str(ROOT.parent/'ark-universal-0.6.0'/'runtime'))
import ark_adaptive as ad

class Hardening(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory()
  self.addCleanup(self.t.cleanup)
  self.d=Path(self.t.name)
 def doc(self,n,d):
  f=self.d/n
  f.write_text(json.dumps(d),encoding='utf8')
  return {'file':n,'sha256':v.digest(f)}
 def test_001_unrelated_report_rejected(self):
  rep=self.doc('unrelated.json',{'pass':True})
  req=json.loads((ROOT/'REQUIREMENTS.json').read_text(encoding='utf8'))['requirements']
  evidence={q['id']:{'status':'verified','reports':[rep]} for q in req}
  result=p.release_gate(self.d,evidence,ROOT/'REQUIREMENTS.json')
  self.assertFalse(result['pass'])
  self.assertEqual(result['counts']['verified'],0)
 def test_002_no_frames_rejected(self):
  a=self.d/'asset';a.write_bytes(b'test')
  rep=self.doc('manifest.json',{'pass':True,'source_sha256':v.digest(a),'baseline':[],'shared':[]})
  with self.assertRaises(ValueError):fx.fx_gate(self.d,rep['file'],a.name,[],[])
 def test_003_duplicate_render_rejected(self):
  a=self.d/'asset';a.write_bytes(b'test');h=v.digest(a)
  im=self.d/'image.png';cv2.imwrite(str(im),np.zeros((32,32,3),np.uint8))
  row={'file':im.name,'sha256':v.digest(im),'asset_sha256':h}
  stage=self.doc('stage.json',{'pass':True,'source_sha256':h})
  out=g.gate(self.d,[{'id':'geom','report':stage['file'],'sha256':stage['sha256']}],['geom'],['front','rear'],a.name,h,[{**row,'id':'front'},{**row,'id':'rear'}],[{'view':'front','severity':'pass','note':'fixture'}],'test')
  self.assertFalse(out['pass'])
 def test_004_no_reference_rejected(self):
  rep=self.doc('plan.json',{'pass':True,'mode':'production','profile':'humanoid_character','features':[{'id':k} for k in ch.PROFILES['humanoid_character']],'references':[]})
  with self.assertRaises(ValueError):ch._checked_plan(self.d,rep)
 def test_005_side_effects_never_cached(self):
  calls=[]
  def run(*args):calls.append(args);return {'pass':True}
  out=p.cached_graph(self.d,[{'id':'x','operation':'roblox_install','args':{},'inputs':[],'artifacts':[]}],run,'fixture')
  self.assertFalse(out['pass']);self.assertEqual(calls,[])
 def test_006_empty_review_rejected(self):
  self.assertFalse(ad.assess_views(['front'],[{'view':'front','reviewed':True,'observations':[]}])['pass'])
 def test_007_insufficient_depth_rejected(self):
  out=vision.depth_compare([1.]*100,[1.]+[float('nan')]*99)
  self.assertFalse(out['pass']);self.assertEqual(out['valid_fraction'],.01)
 def test_008_empty_lod_rejected(self):
  a=self.d/'asset';a.write_bytes(b'test')
  self.doc('lod.json',{'pass':True,'source_sha256':v.digest(a),'views':[]})
  self.doc('profile.json',{'required_views':[]})
  with self.assertRaises(ValueError):lod.audit(self.d,a.name,'lod.json','profile.json')
if __name__=='__main__':unittest.main()
