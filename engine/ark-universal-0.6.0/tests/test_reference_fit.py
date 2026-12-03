import pathlib,sys,tempfile,unittest,json
import numpy as np,cv2,trimesh
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"runtime"))
import ark_production as a
import ark_reference_fit as fit
class ReferenceFit(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=pathlib.Path(self.tmp.name)
  self.good={"kind":"loft","parameters":{"sections":[[-1,.3,.2],[0,.7,.45],[1,.3,.2]],"n":32,"rings":32}}
  self.bad={"kind":"loft","parameters":{"sections":[[-1,.2,.2],[0,.4,.25],[1,.2,.2]],"n":32,"rings":32}}
  self.mesh=a.generate(self.good["kind"],self.good["parameters"])
  self.views=[]
  for axis in range(3):
   z=np.eye(3)[axis];x=np.eye(3)[(axis+1)%3];y=np.cross(z,x)
   P=np.array([[90.,0,64.],[0,90.,64.],[0,0,1.]])@np.c_[np.vstack([x,y,z]),[0,0,4.]]
   m=fit.projection_mask(self.mesh,P,(128,128))
   file=f"mask{axis}.png";cv2.imwrite(str(self.p/file),m.astype(np.uint8)*255)
   self.views.append({"id":str(axis),"mask":file,"projection":P.tolist(),"holdout":axis==2})
 def job(self):
  return {"output":"report.json","mesh_output":"accepted.stl","views":self.views,"candidates":[self.bad,self.good]}
 def test_correct_candidate_passes_independent_view(self):
  r=fit.run(self.job(),self.p)
  self.assertTrue(r["pass"]);self.assertFalse(r["attempts"][0]["fit_pass"]);self.assertEqual(r["holdout"]["worst_iou"],1)
  self.assertFalse(r["final_accepted"])
 def test_wrong_holdout_blocks_delivery(self):
  path=self.p/self.views[2]["mask"];m=cv2.imread(str(path),0);cv2.imwrite(str(path),np.roll(m,30,axis=0))
  r=fit.run(self.job(),self.p)
  self.assertFalse(r["pass"]);self.assertFalse((self.p/"accepted.stl").exists())
 def test_calibration(self):
  world=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,0,1],[1,1,1],[-1,.2,.3],[.2,-1,.3],[.3,.5,-.8]])
  K=np.array([[600.,0,320],[0,600,240],[0,0,1]])
  uv,_=cv2.projectPoints(world,np.array([.1,.2,-.1]),np.array([0.,0.,5.]),K,np.zeros(5))
  self.assertLess(a.calibrate(world,uv.reshape(-1,2),K)["rms_px"],1e-5)
 def test_containment(self):
  self.assertTrue(a.collision(trimesh.creation.box([2,2,2]),trimesh.creation.box([.2,.2,.2]))["containment"])
 def test_spring(self):
  x=np.r_[np.zeros(6),np.ones(90)]
  result=a.spring(x,30,2,.9)
  self.assertTrue(np.isfinite(result).all());self.assertLess(abs(result[-1]-1),.01);self.assertLess(result[6],1)
 def test_uv(self):
  m=a.uv_atlas(self.mesh);self.assertEqual(len(m.visual.uv),len(m.vertices))
 def test_material(self):
  im=np.ones((10,10,3),dtype=np.uint8)*128
  r=a.material_sample(im,np.ones((10,10),bool))
  self.assertEqual(r["status"],"appearance_only");self.assertAlmostEqual(r["linear_rgb_median"][0],.21586,places=4)
 def test_budgets(self):
  with self.assertRaises(ValueError):a.grid([[0,0,0],[100,100,100]],.001)
 def test_continuity(self):
  self.assertFalse(a.continuity(trimesh.creation.box(),35)["pass"])
 def test_accept_visual_missing(self):
  self.assertFalse(a.accept({"topology":{"pass":True}},["topology"])["pass"])
if __name__=="__main__":unittest.main()
