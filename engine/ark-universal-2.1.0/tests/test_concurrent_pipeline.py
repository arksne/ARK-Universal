import sys,tempfile,unittest,threading,time,json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a,ark_production21 as p
class Concurrent(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def test_cache_single_writer(self):
  task=[{'id':'s','operation':'spring_track','args':{'targets':[[0],[1]]}}]
  entered=threading.Event();release=threading.Event();calls=[]
  def slow(job,root,allow_graph):
   calls.append(job['output']);entered.set()
   if not release.wait(5):raise RuntimeError('fixture deadline')
   return a.run(job,root,allow_graph)
  with ThreadPoolExecutor(2) as pool:
   f=pool.submit(p.cached_graph,self.root,task,slow,'fixture')
   try:
    self.assertTrue(entered.wait(5))
    second=pool.submit(p.cached_graph,self.root,task,slow,'fixture')
    # competing writer must fail closed before it calls slow().
    r=second.result(timeout=2)
    self.assertFalse(r['pass']);self.assertEqual(len(calls),1)
    self.assertIn('busy',r['tasks']['s']['error'].lower())
   finally:release.set()
   self.assertTrue(f.result(timeout=5)['pass'])
  again=p.cached_graph(self.root,task,a.run,'fixture');self.assertTrue(again['pass']);self.assertEqual(again['cache_hits'],1)
 def test_failed_pipeline_node_not_completed(self):
  r=a.run({'operation':'execute_pipeline','args':{'tasks':[{'id':'bad','operation':'support_balance','args':{'com':[[3,0,1]],'support':[[-1,-1],[1,-1],[1,1],[-1,1]]},'output':'bad.json'},{'id':'downstream','depends':['bad'],'operation':'spring_track','args':{'targets':[[0],[1]]},'output':'down.json'}]},'output':'pipeline.json'},self.root)
  self.assertFalse(r['pass']);self.assertEqual(r['tasks']['bad']['status'],'failed');self.assertEqual(r['tasks']['downstream']['status'],'blocked')
  self.assertFalse((self.root/'down.json').exists())
if __name__=='__main__':unittest.main()
