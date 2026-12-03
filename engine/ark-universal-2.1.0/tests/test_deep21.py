import sys,json,tempfile,unittest,math
from pathlib import Path
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import ark_v20 as a,ark_deep21 as d,ark_production21 as p
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def img(self,n,im):cv2.imwrite(str(self.root/n),im)
 def test_template(self):
  v=[[0,0,0],[1,0,0],[2,0,0],[3,0,0]]
  r=d.template_fit(v,[[0,1],[1,2],[2,3]],[{'vertex':0,'target':[0,.1,0]},{'vertex':3,'target':[3,0,0]}])
  self.assertTrue(r['pass']);self.assertEqual(r['anchor_error'],0);self.assertGreater(r['vertices'][1][1],0);self.assertLess(r['vertices'][1][1],.1)
 def test_sweep(self):
  r=d.sweep_mesh(self.root,[{'center':[0,0,0],'radii':[.2,.1]},{'center':[0,.1,.5],'radii':[.19,.11]},{'center':[.2,.1,1],'radii':[.15,.09]}],'sweep.ply')
  self.assertTrue(r['pass']);self.assertTrue(r['mesh']['watertight'])
 def test_visual_hull(self):
  n=128;y,x=np.ogrid[:n,:n];mask=((x-64)**2+(y-64)**2<27**2).astype(np.uint8)*255
  views=[]
  for i,(u,v) in enumerate([(0,1),(0,2),(1,2)]):
   name=f'v{i}.png';self.img(name,mask);M=np.zeros((3,4));M[0,u]=64;M[1,v]=64;M[0,3]=M[1,3]=64;M[2,3]=1
   views.append({'mask':name,'projection':M.tolist()})
  r=d.visual_hull(self.root,views,[[-.8]*3,[.8]*3],48,'hull.ply')
  self.assertTrue(r['pass']);self.assertTrue(r['mesh']['watertight'])
 def test_landmark(self):
  M=[[100,0,0,64],[0,100,0,64],[0,0,0,1]]
  v={'id':'held','holdout':True,'projection':M,'pixels':[[64,64],[74,64]]}
  self.assertTrue(d.landmark_projection([[0,0,0],[.1,0,0]],[v])['pass'])
  v['pixels'][1]=[100,64];self.assertFalse(d.landmark_projection([[0,0,0],[.1,0,0]],[v])['pass'])
 def test_regional_color(self):
  a=np.zeros((64,64,4),np.uint8);a[8:56,8:56]=[0,0,255,255];b=a.copy();b[12:30,12:30,:3]=[255,0,0]
  self.img('a.png',a);self.img('b.png',b)
  r=d.regional_compare(self.root,'a.png','b.png',[{'id':'face','rect':[12,12,18,18]},{'id':'unaffected','rect':[32,32,15,15]}],'heat.png')
  self.assertFalse(r['pass']);self.assertEqual([x['pass'] for x in r['regions']],[False,True])
 def test_limits(self):
  lim=[[[-30,30],[-15,15],[-20,20]]];self.assertTrue(d.joint_limits([[[0,0,0]],[[2,1,0]]],lim)['pass']);self.assertFalse(d.joint_limits([[[0,0,0]],[[45,0,0]]],lim)['pass'])
 def test_retarget(self):
  q=[[[0,0,0,1]],[[0,0,math.sin(.2),math.cos(.2)]]]
  r=d.retarget_local(q,[[0,0,0,1]],24,48)
  self.assertEqual(len(r['quaternions']),3);self.assertTrue(np.allclose(np.linalg.norm(np.array(r['quaternions']),axis=-1),1));self.assertTrue(np.allclose(r['quaternions'][-1],q[-1]))
 def test_balance(self):
  p=[[-.2,-.1],[.2,-.1],[.2,.1],[-.2,.1]];self.assertTrue(d.support_balance([[0,0,1]],p)['pass']);self.assertFalse(d.support_balance([[.5,0,1]],p)['pass'])
 def test_spring(self):
  target=[[0,0,0]]*10+[[1,0,0]]*100;r=d.spring_track(target)
  self.assertTrue(r['pass']);self.assertLess(r['positions'][10][0],1);self.assertAlmostEqual(r['positions'][-1][0],1,places=4)
 def test_budget(self):
  r=d.texture_budget([{'id':'hero','width':4096,'height':4096,'importance':10},{'id':'far','width':4096,'height':4096,'importance':1}],100)
  self.assertTrue(r['pass']);self.assertEqual(r['images'][0]['w'],4096);self.assertLess(r['images'][1]['w'],4096)
 def test_cache_invalidation_and_corruption(self):
  mask=np.zeros((32,32),np.uint8);mask[8:24,8:24]=255
  self.img('ref.png',mask);self.img('cand.png',mask)
  tasks=[{'id':'a','operation':'compare_view','args':{'reference':'ref.png','candidate':'cand.png','overlay':'a_@KEY@.png'},'inputs':['ref.png','cand.png'],'artifacts':['a_@KEY@.png']},{'id':'b','operation':'support_balance','args':{'com':[[0,0,1]],'support':[[-1,-1],[1,-1],[1,1],[-1,1]]},'depends':['a']},{'id':'independent','operation':'spring_track','args':{'targets':[[0],[1]]}}]
  run=lambda:p.cached_graph(self.root,tasks,a.run,'test-code')
  x=run();self.assertTrue(x['pass']);self.assertEqual(x['executed'],3)
  self.assertEqual(run()['cache_hits'],3)
  mask[8,8]=0;self.img('cand.png',mask);y=run();self.assertTrue(y['pass']);self.assertEqual(y['executed'],2);self.assertEqual(y['cache_hits'],1)
  # Tampering blocks reuse, no silent acceptance.
  key=y['tasks']['a']['key'];(self.root/f'a_{key}.png').write_bytes(b'corrupt');z=run();self.assertFalse(z['pass']);self.assertEqual(z['tasks']['b']['status'],'blocked')
 def test_cancel(self):
  (self.root/'cancel').touch();r=p.cached_graph(self.root,[{'id':'a','operation':'spring_track','args':{'targets':[[0],[1]]}}],a.run,'x','cancel');self.assertFalse(r['pass']);self.assertEqual(r['tasks']['a']['status'],'cancelled')
 def test_gate_missing(self):
  r=p.release_gate(self.root,{},Path(__file__).resolve().parents[1]/'REQUIREMENTS.json');self.assertFalse(r['pass']);self.assertEqual(len(r['requirements']),34)
if __name__=='__main__':unittest.main()
