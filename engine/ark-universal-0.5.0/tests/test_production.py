import sys, pathlib, unittest, tempfile, numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"runtime"))
import ark_production as a

class Geometry(unittest.TestCase):
 def test_loft_curved(self):
  m=a.loft([[-1,.3,.2],[0,.7,.45],[1,.3,.2]],48,40)
  self.assertTrue(m.is_watertight)
  self.assertGreater(len(m.vertices),1000)
 def test_organic_union(self):
  m=a.organic([{"a":[0,0,0],"b":[0,0,1],"radius":.35},{"a":[0,0,.7],"b":[.65,0,1.2],"radius":.25}],.065)
  self.assertTrue(m.is_watertight)
  self.assertEqual(len(m.split()),1)
 def test_detail(self):
  m=a.loft([[-1,.3,.2],[0,.7,.45],[1,.3,.2]],32,32)
  d=a.detail(m,.005,12)
  self.assertGreater(float(np.max(np.linalg.norm(d.vertices-m.vertices,axis=1))),.001)
  self.assertEqual(len(d.faces),len(m.faces))
 def test_bad_geometry(self):
  import trimesh
  m=trimesh.creation.box();m.update_faces(np.arange(len(m.faces)-1))
  self.assertFalse(a.topology(m)["pass"])
 def test_collision(self):
  import trimesh
  x=trimesh.creation.box();y=x.copy();y.apply_translation([.4,0,0])
  self.assertTrue(a.collision(x,y)["collision"])
  y.apply_translation([2,0,0]);self.assertFalse(a.collision(x,y)["collision"])
 def test_reference(self):
  x=np.zeros((20,20),bool);x[4:15,4:15]=1;y=np.roll(x,4,axis=0)
  self.assertEqual(a.fidelity(x,x)["iou"],1)
  self.assertLess(a.fidelity(x,y)["iou"],.95)
 def test_unknown_reference_blocks(self):
  r=a.accept({"topology":{"pass":True}},["topology","reference"],False)
  self.assertFalse(r["pass"]);self.assertIn("reference",r["missing"])
 def test_optimizer(self):
  x=np.zeros((64,64),bool);x[10:50,15:45]=1;y=np.roll(x,7,axis=1)
  r=a.optimize_mask(x,y,12);self.assertEqual(r["shift_xy"],[-7,0]);self.assertEqual(r["iou"],1)
 def test_completeness(self):
  self.assertFalse(a.completeness(["head","tail"],["head"])["pass"])
 def test_motion(self):
  pts=np.array([[0.,0.,0.],[.2,.1,1.],[.3,-.1,1.5]])
  p1=np.array([[100.,0,0,0],[0,100.,0,0],[0,0,1,4.]])
  p2=p1.copy();p2[0,3]=-100
  proj=lambda p: (np.c_[pts,np.ones(len(pts))]@p.T)
  obs=[(q[:,:2]/q[:,2:]) for q in (proj(p1),proj(p2))]
  np.testing.assert_allclose(a.triangulate([p1,p2],obs),pts,atol=1e-5)
 def test_anim(self):
  x=np.zeros((10,2,3));x[:,0,0]=np.arange(10)*.1
  r=a.animation_qa(x,30,contact=[{"joint":0,"start":0,"end":9}],contact_tol=.02,loop=True)
  self.assertFalse(r["pass"])
 def test_autonomy(self):
  r=a.refine([{"x":0},{"x":1},{"x":2}],lambda c:{"pass":c["x"]==2,"score":c["x"]},3)
  self.assertTrue(r["pass"]);self.assertEqual(len(r["attempts"]),3)
  self.assertFalse(a.refine([{"x":0}],lambda c:{"pass":False,"score":0},1)["pass"])
if __name__=="__main__": unittest.main()
