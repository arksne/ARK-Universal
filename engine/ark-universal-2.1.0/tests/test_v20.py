import unittest,sys,tempfile,json,hashlib
from pathlib import Path
import numpy as np,cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_v20 as a
import ark_visual as v,ark_surface as s,ark_motion2 as m,ark_gate as g
class Tests(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.root=Path(self.d.name)
 def tearDown(self):self.d.cleanup()
 def file(self,n,b):
  p=self.root/n;p.write_bytes(b);return p
 def mask(self,n,x):cv2.imwrite(str(self.root/n),x.astype(np.uint8)*255)
 def test_mask_identity(self):
  x=np.zeros((60,60),bool);x[15:40,20:35]=1;self.mask('a.png',x);self.mask('b.png',x)
  r=v.compare_view(self.root,'a.png','b.png',overlay='diff.png');self.assertTrue(r['pass']);self.assertEqual(r['iou'],1)
 def test_mask_shift_fails(self):
  x=np.zeros((60,60),bool);x[10:30,10:30]=1;self.mask('a.png',x);self.mask('b.png',np.roll(x,14,0));self.assertFalse(v.compare_view(self.root,'a.png','b.png')['pass'])
 def test_missing_view(self):
  self.assertFalse(v.compare_multiview(self.root,[],['front'])['pass'])
 def test_sdf_closed(self):
  r=s.sdf_mesh(self.root,[{'type':'ellipsoid','radii':[.4,.3,.25]},{'type':'ellipsoid','center':[.3,0,0],'radii':[.18,.18,.18],'operation':'subtract'}],[[-.6]*3,[.6]*3],40,'a.ply');self.assertTrue(r['pass']);self.assertTrue(r['mesh']['watertight'])
 def test_sdf_clipping(self):
  with self.assertRaises(ValueError):s.sdf_mesh(self.root,[{'type':'ellipsoid','radii':[1,1,1]}],[[-.4]*3,[.4]*3],40,'a.ply')
 def test_sdf_overwrite(self):
  self.file('a.ply',b'x')
  with self.assertRaises(ValueError):s.sdf_mesh(self.root,[{'type':'ellipsoid','radii':[.3]*3}],[[-.5]*3,[.5]*3],32,'a.ply')
 def test_garment(self):
  r=s.garment_shell(self.root,[[0,0,0,.2,.12],[.4,0,0,.23,.14],[.8,0,0,.21,.13]],'cloth.ply');self.assertTrue(r['pass'])
 def test_multi_ik_reachable(self):
  r=m.multi_effector_ik([[0,0,0],[1,0,0],[-1,0,0]],[-1,0,0],[{'joint':1,'position':[.6,.8,0]},{'joint':2,'position':[-.8,.6,0]}]);self.assertTrue(r['pass'])
 def test_multi_ik_unreachable(self):
  r=m.multi_effector_ik([[0,0,0],[1,0,0]],[-1,0],[{'joint':1,'position':[4,0,0]}]);self.assertFalse(r['pass'])
 def test_deform_fail(self):
  self.assertFalse(m.deformation_audit([[0,0,0],[1,0,0]],[[0,0,0],[2,0,0]],[[0,1]])['pass'])
 def test_gate_accept_reject(self):
  asset=self.file('asset.blend',b'fixture');h=v.digest(asset);rp=self.file('report.json',json.dumps({'pass':True,'source_sha256':h}).encode());self.mask('view.png',np.eye(16,dtype=bool));im=self.root/'view.png'
  kw=dict(stages=[{'id':'topology','report':'report.json','sha256':v.digest(rp)}],required_stages=['topology'],required_views=['front'],asset='asset.blend',asset_sha256=h,views=[{'id':'front','file':'view.png','sha256':v.digest(im),'asset_sha256':h}],observations=[{'view':'front','severity':'pass','note':'fixture'}],reviewer='unit test')
  self.assertTrue(g.gate(self.root,**kw)['pass'])
  kw['observations'][0]['severity']='major';self.assertFalse(g.gate(self.root,**kw)['pass'])
  kw['observations']=[];self.assertFalse(g.gate(self.root,**kw)['pass'])
  kw['observations']=[{'view':'front','severity':'pass','note':'fixture'}];im.write_bytes(b'changed');kw['observations']=[]
  self.assertFalse(g.gate(self.root,**kw)['pass'])
 def test_gate_unbound_report(self):
  asset=self.file('a',b'a');h=v.digest(asset);p=self.file('r',b'{"pass":true,"source_sha256":"wrong"}')
  r=g.gate(self.root,[{'id':'s','report':'r','sha256':v.digest(p)}],['s'],['front'],'a',h,[],[],'test');self.assertFalse(r['pass'])
 def test_pipeline_dependencies_block(self):
  tasks=[{'id':'bad','operation':'multi_effector_ik','args':{'joints':[[0,0,0],[1,0,0]],'parents':[-1,0],'targets':[{'joint':1,'position':[4,0,0]}]},'output':'bad.json'},{'id':'next','operation':'capabilities','args':{},'depends':['bad'],'output':'next.json'}]
  r=a.run({'operation':'execute_pipeline','args':{'tasks':tasks},'output':'pipeline.json'},self.root);self.assertFalse(r['pass']);self.assertEqual(r['tasks']['next']['status'],'blocked');self.assertFalse((self.root/'next.json').exists())
 def test_previous_runtime(self):
  r=a.run({'operation':'fabrik','args':{'joints':[[0,0,0],[1,0,0]],'target':[0,1,0]},'output':'old.json'},self.root);self.assertTrue(r['pass'])
 def test_path_escape(self):
  with self.assertRaises(ValueError):v.safe(self.root,'../evil')
 def test_report_no_overwrite(self):
  j={'operation':'capabilities','output':'cap.json'};a.run(j,self.root)
  with self.assertRaises(FileExistsError):a.run(j,self.root)
if __name__=='__main__':unittest.main()
