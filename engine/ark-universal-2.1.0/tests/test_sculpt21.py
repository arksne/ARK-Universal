import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_sculpt21 import sculpt
class SculptTests(unittest.TestCase):
 def setUp(self):
  self.v=np.array([[i*.01,j*.01,.002*np.cos(i+j)] for i in range(-5,6) for j in range(-5,6)])
  self.n=np.tile([0,0,1.],(121,1));self.e=np.array([(i,i+1) for i in range(121) if i%11!=10]+[(i,i+11) for i in range(110)])
 def test_all_brushes(self):
  for name in ['clay','grab','crease','inflate','smooth','pinch','flatten','detail']:
   s={'brush':name,'path':[[0,0,.001],[.018,.008,.001]],'radius':.035,'strength':.001,'normal':[0,0,1],'direction':[.2,0,1],'frequency':120}
   a,r=sculpt(self.v,self.n,self.e,[s]);self.assertTrue(r['pass'],name);self.assertGreater(r['changed_vertices'],0,name);self.assertTrue(np.array_equal(a[0],self.v[0]))
 def test_mask_and_budget(self):
  mask=np.zeros(121);mask[60]=1
  a,r=sculpt(self.v,self.n,self.e,[{'brush':'clay','path':[[0,0,0]],'radius':.04,'strength':.001}],mask)
  self.assertEqual(r['changed_vertices'],1);self.assertTrue(np.array_equal(a[:60],self.v[:60]))
  with self.assertRaises(ValueError):sculpt(self.v,self.n,self.e,[{'brush':'grab','path':[[0,0,0]],'radius':.1,'strength':.03,'direction':[0,0,1]}],max_displacement=.01)
if __name__=='__main__':unittest.main()
