import sys,tempfile,unittest,json,math
from pathlib import Path
import numpy as np,cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_character21 as c
import ark_v20 as a
class CharacterTests(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.root=Path(self.d.name)
 def tearDown(self):self.d.cleanup()
 def ref(self,view,i,kind='film_frame'):
  p=self.root/(view+'.png');im=np.zeros((192,192,3),np.uint8);cv2.circle(im,(30+i*28,90),25,(40+i*20,80,150),-1);cv2.imwrite(str(p),im);return {'id':view,'view':view,'file':p.name,'sha256':c.digest(p),'kind':kind,'provenance':'synthetic unit test dummy only'}
 def plan(self,mode='fixture'):
  refs=[self.ref(v,i,'synthetic_fixture') for i,v in enumerate(('front','three_quarter','side','rear'))]
  feats=[{'id':k,'method':'sculpt','detail_level':4,'shape_intent':'authored specific anatomical feature','reference_regions':{v:{'reference':v,'roi':[.1,.1,.9,.9]} for v in vs}} for k,vs in c.PROFILES['skeletal_biker'].items()]
  return refs,feats
 def test_missing_reference(self):
  self.assertFalse(c.reference_plan(self.root,'skeletal_biker',[],[])['pass'])
 def test_fixture_not_production(self):
  r,f=self.plan();self.assertTrue(c.reference_plan(self.root,'skeletal_biker',r,f,'fixture')['pass']);self.assertFalse(c.reference_plan(self.root,'skeletal_biker',r,f)['pass'])
 def test_ellipsoid_rejected(self):
  r,f=self.plan();f[0]['method']='ellipsoid_only';self.assertFalse(c.reference_plan(self.root,'skeletal_biker',r,f,'fixture')['pass'])
 def test_missing_tooth_class(self):
  r,f=self.plan();f=[x for x in f if x['id']!='canines'];self.assertFalse(c.reference_plan(self.root,'skeletal_biker',r,f,'fixture')['pass'])
 def test_tampered_reference(self):
  r,f=self.plan();(self.root/r[0]['file']).write_bytes(b'bad');self.assertFalse(c.reference_plan(self.root,'skeletal_biker',r,f,'fixture')['pass'])
 def test_tooth_profiles_differ(self):
  shapes=[]
  for k in ('incisor','lateral_incisor','canine','premolar','molar'):
   v,f=c.tooth_mesh(k,.008,.008,.01,.012)
   self.assertGreater(len(v),200);self.assertGreater(len(f),200)
   shapes.append(np.asarray(v).tobytes())
  self.assertEqual(len(set(shapes)),5)
 def test_folds_geometry(self):
  v,f,r=c.joint_fold_mesh(.3,.06,.05,[{'depth':.007,'width':.025,'position':.47,'angle':-1.6,'spread':1.1}],segments=48,rows=48,bend=.25)
  self.assertGreater(r['max_relief_m'],.004);self.assertGreater(len(v),2000)
 def test_orbit_is_recess(self):
  contour=[[.035*math.cos(a),-.01,.027*math.sin(a)] for a in np.linspace(0,2*math.pi,8,endpoint=False)]
  v,f=c.orbital_patch(contour,.025);self.assertGreater(np.ptp(np.asarray(v)[:,1]),.025)
 def test_advance_blocks_wrong_asset(self):
  p=self.root/'gate.json';p.write_text(json.dumps({'pass':False}));asset=self.root/'test.blend';asset.write_bytes(b'fixture')
  called=[]
  r=c.character_advance(self.root,{'file':p.name,'sha256':c.digest(p)},{'file':asset.name,'sha256':c.digest(asset)},'rig','rigify_human','job.json',lambda *a,**kw:called.append(1))
  self.assertFalse(r['pass']);self.assertFalse(called)
 def test_dispatch(self):
  r=a.run({'operation':'character_reference_plan','args':{'profile':'skeletal_biker','references':[],'features':[]},'output':'r.json'},self.root);self.assertFalse(r['pass']);self.assertTrue((self.root/'r.json').exists())
 def test_dental_arch_28(self):
  from collections import Counter
  rows=c.dental_arch()
  self.assertEqual(len(rows),28)
  self.assertEqual(Counter(x['tooth_class'] for x in rows),{'incisor':4,'lateral_incisor':4,'canine':4,'premolar':8,'molar':8})
 def test_marked_project_raw_blocked(self):
  j={'operation':'character_project_init','args':{'profile':'skeletal_biker'},'output':'init.json'};self.assertTrue(a.run(j,self.root)['pass'])
  j={'operation':'blender_worker','args':{'worker':'rigify_human','job':'missing.json'},'output':'blocked.json'};r=a.run(j,self.root);self.assertFalse(r['pass']);self.assertEqual(r['status'],'blocked')
 def test_marked_project_fixture_rejected(self):
  c.character_project_init(self.root,'skeletal_biker');refs,features=self.plan()
  j={'operation':'character_reference_plan','args':{'profile':'skeletal_biker','mode':'fixture','references':refs,'features':features},'output':'blocked.json'}
  self.assertFalse(a.run(j,self.root)['pass'])
if __name__=='__main__':unittest.main()
