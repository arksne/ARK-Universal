import unittest,sys,tempfile,json
from pathlib import Path
from unittest.mock import patch
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_look_gate21 as g
class LookTests(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.root=Path(self.d.name);self.b=g.baseline();self.asset=self.root/'candidate.blend';self.asset.write_bytes(b'unit test only');self.a={'file':self.asset.name,'sha256':g.digest(self.asset)}
  self.views=[];self.reviews=[]
  for i,(view,aspects) in enumerate(g.REQUIRED.items()):
   old=next(q for q in self.b['views'] if q['id']==view);p=self.root/(view+'.png');cv2.imwrite(str(p),np.full((640,640,3),30+i*20,np.uint8));row={'id':view,'file':p.name,'sha256':g.digest(p),'kind':old['kind'],'camera':old['camera']};self.views.append(row)
   for a in aspects:self.reviews.append({'view':view,'aspect':a,'status':'equal','observation':'synthetic unit-test logic only, not artistic acceptance','reviewer':'unit test','reference_sha256':old['sha256'],'candidate_sha256':row['sha256'],'asset_sha256':self.a['sha256']})
 def tearDown(self):self.d.cleanup()
 def report(self):
  p=self.root/'manifest.json';p.write_text(json.dumps({'pass':True,'renderer':'BLENDER_EEVEE','source_path':str(self.asset),'source_sha256':self.a['sha256'],'settings':self.b['settings'],'views':self.views}));return {'file':p.name,'sha256':g.digest(p)}
 def test_real_baseline_integrity(self):
  self.assertEqual(len(self.b['views']),5);self.assertEqual(len(self.b['volumes']),13)
 def test_missing_review(self):
  self.assertFalse(g.character_visual_gate(self.root,self.a,self.report(),[])['pass'])
 def test_worse_rejected(self):
  self.reviews[0]['status']='worse';self.assertFalse(g.character_visual_gate(self.root,self.a,self.report(),self.reviews)['pass'])
 def test_complete_contract_logic(self):
  self.assertTrue(g.character_visual_gate(self.root,self.a,self.report(),self.reviews)['pass'])
 def test_changed_render_rejected(self):
  p=self.root/self.views[0]['file'];p.write_bytes(b'bad');self.assertFalse(g.character_visual_gate(self.root,self.a,self.report(),self.reviews)['pass'])
if __name__=='__main__':unittest.main()
