import unittest,sys,json,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a, ark_production21 as p, ark_visual as v, ark_v10
class ReleaseAudit(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def test_a04_self_assertion_not_verified(self):
  q=json.loads((ROOT/'REQUIREMENTS.json').read_text(encoding='utf8'))['requirements'][0]
  f=self.root/'claim.json';f.write_text(json.dumps({'pass':True,'operation':q['operation'],'requirement_id':q['id']}),encoding='utf8')
  r=p.release_gate(self.root,{q['id']:{'status':'verified','reports':[{'file':f.name,'sha256':v.digest(f)}]}},ROOT/'REQUIREMENTS.json')
  self.assertEqual(r['counts']['verified'],0)
 def test_a13_empty_manifest_rejected(self):
  f=self.root/'manifest.json';f.write_text('{"version":"fixture","requirements":[]}',encoding='utf8')
  with self.assertRaises(ValueError):p.release_gate(self.root,{},f)
 def test_a15_legacy_nested_graph_rejected(self):
  j={'operation':'execute_graph','args':{'tasks':[{'id':'x','operation':'fabrik','args':{'joints':[[0,0,0],[1,0,0]],'target':[0,1,0]}}]},'output':'nested.json'}
  with self.assertRaises(ValueError):a.run(j,self.root,False)
  self.assertFalse((self.root/'nested.json').exists())
 def test_a16_report_artifact_alias_rejected_before_work(self):
  j={'operation':'sweep_mesh','args':{'sections':[{'center':[0,0,z],'radii':[.2,.1]} for z in [0,.5,1]],'output':'same.ply'},'output':'same.ply'}
  with self.assertRaises(ValueError):a.run(j,self.root)
  self.assertFalse((self.root/'same.ply').exists())
 def test_a17_nonfinite_candidate_rejected(self):
  with self.assertRaises(ValueError):ark_v10.p.candidate_select([{'id':'x','pass':True,'metrics':{'m':float('nan')}}],[{'key':'m','direction':'min','threshold':1}])
 def test_contracts_resolve_to_registered_routes(self):
  from ark_release_checks import CONTRACTS
  known=set(a.PURE)|set(a.ROOT)|set(ark_v10.PURE)|set(ark_v10.ROOT)|{'capabilities','cached_pipeline','execute_pipeline','release_gate'}
  for key,q in CONTRACTS.items():
   self.assertTrue(q['full_acceptance'])
   for route in q['candidate_routes']:
    if route.startswith('blender_worker:'):self.assertIn(route.split(':',1)[1],a.WORKERS)
    else:self.assertIn(route,known)
  self.assertEqual(len(CONTRACTS),34)
 def test_fixed_probes_partial_not_release_pass(self):
  r=p.release_gate(self.root,{},ROOT/'REQUIREMENTS.json')
  self.assertEqual(r['counts'],{'verified':0,'partial':8,'open':0,'blocked':26})
  self.assertFalse(r['pass'])
  q=next(x for x in r['requirements'] if x['id']=='G02')
  self.assertTrue(q['independent_check']['closed_edges'])
  self.assertEqual(q['independent_check']['vertices'],96)
 def test_report_alias_json_and_valid_sweep(self):
  args={'sections':[{'center':[0,0,z],'radii':[.2,.1]} for z in [0,.5,1]],'output':'same.json'}
  with self.assertRaises(ValueError):a.run({'operation':'sweep_mesh','args':args,'output':'same.json'},self.root)
  self.assertFalse((self.root/'same.json').exists())
  args['output']='mesh.ply'
  self.assertTrue(a.run({'operation':'sweep_mesh','args':args,'output':'result.json'},self.root)['pass'])
  self.assertTrue((self.root/'mesh.ply').is_file())
 def test_valid_top_level_legacy_graph(self):
  j={'operation':'execute_graph','args':{'tasks':[{'id':'x','operation':'fabrik','args':{'joints':[[0,0,0],[1,0,0]],'target':[0,1,0]}}]},'output':'top.json'}
  self.assertTrue(a.run(j,self.root)['pass'])
 def test_candidate_valid_and_invalid(self):
  candidates=[{'id':'a','pass':True,'metrics':{'m':.2}},{'id':'b','pass':True,'metrics':{'m':2}}]
  r=ark_v10.p.candidate_select(candidates,[{'key':'m','direction':'min','threshold':1}])
  self.assertEqual([x['id'] for x in r['ranked']],['a'])
  for val in [float('inf'),float('-inf'),True]:
   with self.assertRaises(ValueError):ark_v10.p.candidate_select([{'id':'x','pass':True,'metrics':{'m':val}}],[{'key':'m','direction':'min','threshold':1}])
 def test_a14_forged_cache_rejected(self):
  tasks=[{'id':'a','operation':'spring_track','args':{'targets':[[0],[1]]}}]
  first=p.cached_graph(self.root,tasks,a.run,'fixture')
  self.assertTrue(first['pass'])
  key=first['tasks']['a']['key'];cache=self.root/'.ark21_cache'
  report=cache/(key+'.report.json');receipt=cache/(key+'.checkpoint.json')
  report.write_text('{"pass":true,"fabricated":true}',encoding='utf8')
  j=json.loads(receipt.read_text(encoding='utf8'));j['outputs'][str(report.relative_to(self.root))]=v.digest(report)
  receipt.write_text(json.dumps(j),encoding='utf8')
  again=p.cached_graph(self.root,tasks,a.run,'fixture')
  self.assertFalse(again['pass']);self.assertEqual(again['cache_hits'],0)
 def test_cache_replay_checks_real_result(self):
  tasks=[{'id':'a','operation':'spring_track','args':{'targets':[[0],[1]]}}]
  self.assertTrue(p.cached_graph(self.root,tasks,a.run,'fixture')['pass'])
  r=p.cached_graph(self.root,tasks,a.run,'fixture')
  self.assertTrue(r['pass']);self.assertEqual(r['cache_hits'],1)
  self.assertEqual(r['replayed'],1)
if __name__=='__main__':unittest.main()