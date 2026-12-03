import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_adaptive import allocate, broadphase, audit_uv, rank_repairs, assess_views
class Adaptive(unittest.TestCase):
 def test_budget_priority(self):
  p=[dict(id='hidden',required=False,pixels=1,importance=.2,base=10,levels=[20,100]),dict(id='hero',required=True,pixels=100,importance=1,base=20,levels=[40,120])]
  r=allocate(p,100); self.assertTrue(r['pass']); self.assertLessEqual(r['used'],100); self.assertEqual(r['parts']['hero']['triangles'],60);self.assertEqual(r['parts']['hidden']['triangles'],10)
 def test_base_overflow(self):
  self.assertFalse(allocate([dict(id='x',required=True,pixels=10,importance=1,base=50,levels=[])],49)['pass'])
 def test_duplicate(self):
  p=dict(id='x',required=True,pixels=10,importance=1,base=1,levels=[])
  with self.assertRaises(ValueError):allocate([p,p],10)
 def test_discovery(self):
  a=[dict(id='a',lo=[0,0,0],hi=[2,2,2]),dict(id='b',lo=[1,1,1],hi=[3,3,3]),dict(id='c',lo=[5,5,5],hi=[6,6,6])]
  self.assertEqual(broadphase(a)['pairs'],[['a','b']])
 def test_pair_budget(self):
  a=[dict(id=str(i),lo=[0,0,0],hi=[1,1,1]) for i in range(4)]
  self.assertFalse(broadphase(a,max_pairs=2)['complete'])
 def test_uv(self):
  r=audit_uv([[[0,0],[.5,0],[0,.5]],[[0,0],[0,0],[0,0]],[[0,0],[2,0],[0,1]]])
  self.assertEqual(r['degenerate'],1);self.assertEqual(r['out_of_bounds'],1);self.assertFalse(r['pass'])
 def test_uv_ok(self):
  self.assertTrue(audit_uv([[[0,0],[.5,0],[0,.5]]])['pass'])
 def test_repair_order(self):
  r=rank_repairs([dict(id='a',severity='minor',area='paint',observation='rough',action='vary'),dict(id='b',severity='critical',area='geometry',observation='collision',action='move')])
  self.assertEqual(r[0]['id'],'b')
 def test_missing_view(self):
  r=assess_views(['front','side'],[dict(view='front',observations=[dict(id='a',severity='minor',area='paint',observation='rough',action='vary')],reviewed=True)])
  self.assertFalse(r['pass']);self.assertEqual(r['missing'],['side'])
 def test_critical_review(self):
  r=assess_views(['front'],[dict(view='front',observations=[dict(id='a',severity='critical',area='geometry',observation='collision',action='move')],reviewed=True)])
  self.assertFalse(r['pass'])
