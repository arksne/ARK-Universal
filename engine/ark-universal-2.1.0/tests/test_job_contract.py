import unittest,sys,tempfile,json,hashlib,subprocess,os
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a
class Contracts(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def job(self,op,args=None,output='result.json',**extra):
  return {'operation':op,'args':args or {},'output':output,**extra}
 def launcher(self,command,path,expected):
  result=subprocess.run(['pwsh','-NoProfile','-File',str(ROOT.parents[1]/'ark.ps1'),command,'-Job',path.name],
   cwd=path.parent,env={**os.environ,'ARK_PYTHON':sys.executable},capture_output=True,text=True,timeout=90)
  self.assertEqual(result.returncode,expected,result.stderr or result.stdout)
  if expected==2:
   self.assertEqual(json.loads(result.stderr)['status'],'error')
  else:
   return json.loads(result.stdout)
 @unittest.skipUnless(sys.platform=='win32','Windows PowerShell 7 launcher')
 def test_launcher_validate_before_job(self):
  path=self.root/'my job.json';report=self.root/'result.json'
  path.write_text(json.dumps(self.job('nonexistent')))
  self.launcher('validate',path,2)
  self.assertFalse(report.exists())
  path.write_bytes((ROOT.parents[1]/'examples/fabrik.json').read_bytes())
  check=self.launcher('validate',path,0)
  self.assertIs(check['pass'],True);self.assertEqual(check['operation'],'fabrik')
  self.assertEqual(check['output'],report.name);self.assertIn('structural preflight only',check['scope'])
  self.assertFalse(report.exists())
  self.assertIs(self.launcher('job',path,0)['pass'],True)
  saved=report.read_bytes();self.assertIs(json.loads(saved)['pass'],True)
  self.launcher('validate',path,2)
  self.assertEqual(report.read_bytes(),saved)
 @unittest.skipUnless(sys.platform=='win32','Windows PowerShell 7 launcher')
 def test_launcher_validate_and_run_literal_job(self):
  path=self.root/'my job [1].json'
  (self.root/'my job 1.json').write_text(json.dumps(self.job('nonexistent')))
  path.write_bytes((ROOT.parents[1]/'examples/fabrik.json').read_bytes())
  self.assertEqual(self.launcher('validate',path,0)['operation'],'fabrik')
  self.assertFalse((self.root/'result.json').exists())
  self.assertIs(self.launcher('job',path,0)['pass'],True)
  self.assertIs(json.loads((self.root/'result.json').read_bytes())['pass'],True)
 @unittest.skipUnless(sys.platform=='win32','Windows PowerShell 7 launcher')
 def test_launcher_validate_worker_manifest_without_execution(self):
  path=self.root/'job [1].json';manifest=self.root/'worker.json'
  path.write_text(json.dumps(self.job('blender_worker',{'worker':'compute_probe','job':manifest.name})))
  manifest.write_text('{"report":"worker-result.json"}')
  self.assertEqual(self.launcher('validate',path,0)['operation'],'blender_worker')
  manifest.write_text('{"report":"result.json"}')
  self.launcher('validate',path,2)
  self.assertEqual(set(self.root.iterdir()),{path,manifest})
 def cloth_panels(self):
  return [dict(id=name,pattern=[[0,0],[.1,0],[0,.1]],faces=[[0,1,2]],
   initial=[[s*.002,0,1],[s*.102,0,1],[s*.002,.1,1]],pins=[0,2]) for name,s in [('A',-1),('B',1)]]
 def test_native_cloth_panel_offsets(self):
  # The Blender worker's JSON assembly step, not a cloth simulation.
  from ark_cloth_panels21 import assemble_panels
  a,b=self.cloth_panels()
  b['pattern'].append([.1,.1]);b['initial'].append([.102,.1,1])
  b['faces'].append([1,3,2]);b['pins']=[0,3]
  verts,faces,uv,pins,offset=assemble_panels([a,b])
  self.assertEqual(pins,[0,2,3,6]);self.assertEqual(offset,{'A':(0,3),'B':(3,4)})
  self.assertEqual(verts,a['initial']+b['initial']);self.assertEqual(uv,a['pattern']+b['pattern'])
  self.assertEqual(faces,[(0,1,2),(3,4,5),(4,6,5)])
  del a['pins'];self.assertEqual(assemble_panels([a,b])[3],[3,6])
  b['pins']=[];self.assertEqual(assemble_panels([a,b])[3],[])
 def test_native_cloth_pins_are_panel_local(self):
  from ark_cloth_panels21 import assemble_panels
  for side in (0,1):
   for pins in ([0,2,4],[3],[-2],[True],[False],[1.0],[1.5],['1'],[None],None,False,{},''):
    with self.subTest(side=side,pins=pins):
     panels=self.cloth_panels();panels[side]['pins']=pins
     with self.assertRaisesRegex(ValueError,'panel pin'):assemble_panels(panels)
   for field in ('pattern','initial'):
    with self.subTest(side=side,extra=field):
     panels=self.cloth_panels();panels[side][field].append(panels[side][field][0])
     with self.assertRaisesRegex(ValueError,'panel vertex count'):assemble_panels(panels)
 def test_unknown_job_field(self):
  with self.assertRaises(ValueError):a.run(self.job('capabilities',typo=True),self.root)
  self.assertFalse((self.root/'result.json').exists())
 def test_unknown_argument(self):
  with self.assertRaises(ValueError):a.run(self.job('capabilities',{'typo':True}),self.root)
 def test_absolute_report(self):
  with self.assertRaises(ValueError):a.run(self.job('profile',output=str(self.root/'absolute.json')),self.root)
 def test_legacy_information_result(self):
  r=a.run(self.job('profile'),self.root)
  self.assertIs(r['pass'],True);self.assertEqual(r['verdict_scope'],'execution_only')
 def test_legacy_geometry_explicit_mesh_output(self):
  args={'kind':'loft','parameters':{'sections':[[0,.1,.1],[.5,.1,.1],[1,.1,.1]]},'mesh_output':'mesh.ply'}
  r=a.run(self.job('generate',args),self.root)
  self.assertIs(r['pass'],True);self.assertTrue((self.root/'mesh.ply').is_file());self.assertEqual(json.loads((self.root/'result.json').read_text())['pass'],True)
 def test_graph_invalid_second_preflight(self):
  tasks=[{'id':'first',**self.job('fabrik',{'joints':[[0,0,0],[1,0,0]],'target':[0,1,0]},'first.json')},{'id':'bad',**self.job('nonexistent',output='bad.json')}]
  with self.assertRaises(ValueError):a.run(self.job('execute_pipeline',{'tasks':tasks}),self.root)
  self.assertFalse((self.root/'first.json').exists())
 def test_worker_report_alias_preflight(self):
  (self.root/'worker.json').write_text('{"report":"result.json"}')
  with patch.object(a.subprocess,'run') as launch:
   with self.assertRaises(ValueError):a.run(self.job('blender_worker',{'worker':'compute_probe','job':'worker.json'}),self.root)
   launch.assert_not_called()
 def test_unknown_worker_argument(self):
  with self.assertRaises(ValueError):a.run(self.job('blender_worker',{'worker':'compute_probe','job':'worker.json','typo':1}),self.root)
 def test_capability_registry(self):
  c=a.caps();self.assertIn('profile',c['operations']);self.assertIn('blender_worker',c['operations']);self.assertIn('fabrik',c['operations'])
 def test_duplicate_json_and_nonfinite_rejected(self):
  for data in ['{"operation":"profile","operation":"capabilities","output":"r.json"}','{"operation":"spring","args":{"target":[0,NaN]},"output":"r.json"}']:
   f=self.root/'job.json';f.write_text(data)
   with self.assertRaises(ValueError):a.jc.load_json(f)
 def test_hash_bound_approval(self):
  f=self.root/'job.json';f.write_text(json.dumps(self.job('profile')))
  h=hashlib.sha256(f.read_bytes()).hexdigest()
  self.assertEqual(a.jc.load_json(f,expected_sha256=h)['operation'],'profile')
  f.write_text(json.dumps(self.job('capabilities')))
  r=subprocess.run([sys.executable,'-B',str(ROOT/'runtime/ark_v20.py'),str(f),'--expect-sha256',h],capture_output=True,text=True)
  self.assertEqual(r.returncode,2);self.assertEqual(json.loads(r.stderr)['status'],'error');self.assertFalse((self.root/'result.json').exists())
 def test_pipeline_artifact_alias_before_execution(self):
  tasks=[{'id':'first',**self.job('sweep_mesh',{'sections':[{'center':[0,0,z],'radii':[.2,.1]} for z in [0,.5,1]],'output':'second.json'},'first.json')},{'id':'second',**self.job('profile',output='second.json')}]
  with self.assertRaises(ValueError):a.run(self.job('execute_pipeline',{'tasks':tasks}),self.root)
  self.assertFalse((self.root/'first.json').exists());self.assertFalse((self.root/'second.json').exists())
 def test_atomic_report_never_overwrites(self):
  p=self.root/'r.json';p.write_text('original')
  with self.assertRaises(FileExistsError):a.jc.write_report(p,{'pass':True})
  self.assertEqual(p.read_text(),'original');self.assertFalse(list(self.root.glob('.ark-report-*')))
  q=self.root/'new.json'
  with self.assertRaises(ValueError):a.jc.write_report(q,{'pass':True,'bad':float('nan')})
  self.assertFalse(q.exists())
 def test_worker_success_without_report_rejected(self):
  import types
  (self.root/'worker.json').write_text('{"report":"worker-report.json"}')
  with patch.object(a,'discover_blender',return_value=Path('fixture.exe')),patch.object(a.subprocess,'run',return_value=types.SimpleNamespace(returncode=0,stdout='',stderr='')):
   r=a.run(self.job('blender_worker',{'worker':'compute_probe','job':'worker.json'}),self.root)
   self.assertFalse(r['pass']);self.assertEqual(r['report_evidence']['error'],'missing report')
 def test_legacy_adapter_routes(self):
  r=a.run(self.job('section_loft',{'sections':[[[x,y,z] for x,y in [(-.1,-.1),(.1,-.1),(.1,.1),(-.1,.1)]] for z in [0,.5,1]],'samples_per_ring':16,'longitudinal':8,'mesh_output':'loft.ply'},'loft.json'),self.root)
  self.assertTrue(r['pass']);self.assertTrue((self.root/'loft.ply').exists())
  m=a.run(self.job('mass_properties',{'mesh':'loft.ply','density':1},'mass.json'),self.root)
  self.assertTrue(m['pass'])
 def test_blender_disables_autoexec_before_source(self):
  import types
  (self.root/'scene.blend').write_bytes(b'isolated fixture placeholder')
  (self.root/'worker.json').write_text('{"report":"worker-report.json"}')
  with patch.object(a,'discover_blender',return_value=Path('fixture.exe')),patch.object(a.subprocess,'run',return_value=types.SimpleNamespace(returncode=1,stdout='',stderr='')) as launch:
   r=a.run(self.job('blender_worker',{'worker':'asset_integrity','source':'scene.blend','job':'worker.json'}),self.root)
   self.assertFalse(r['pass'])
   command=launch.call_args.args[0]
   self.assertLess(command.index('--disable-autoexec'),command.index(str((self.root/'scene.blend').resolve())))
 def test_worker_manifest_missing_report_rejected(self):
  (self.root/'worker.json').write_text('{}')
  with patch.object(a.subprocess,'run') as launch:
   with self.assertRaises(ValueError):a.run(self.job('blender_worker',{'worker':'compute_probe','job':'worker.json'}),self.root)
   launch.assert_not_called()
if __name__=='__main__':unittest.main()