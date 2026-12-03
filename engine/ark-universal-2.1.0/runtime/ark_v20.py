"""Single local entrypoint. Previous runtimes read-only; no external services."""
import sys,json,inspect,argparse,subprocess,hashlib,os,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
OLD=HERE.parent.parent/'ark-universal-1.0.0'
sys.path.insert(0,str(OLD/'runtime'))
import ark_v10
import ark_visual as v,ark_surface as s,ark_motion2 as m,ark_gate as g
import ark_quality3 as q3,ark_appearance_manifest3 as am3
import ark_deep21 as d21,ark_production21 as p21,ark_fx_quality21 as fx21
import ark_complete21 as c21,ark_neural21 as n21,ark_opensim21 as os21,ark_bake_quality21 as bq21
import ark_sculpt21 as sc21,ark_anatomy21 as an21,ark_photo_pipeline21 as pp21
import ark_character21 as ch21
import ark_look_gate21 as look21
import ark_roblox21 as rb21
import ark_job_contract as jc,ark_legacy_adapter as la
PURE={'sculpt_strokes':sc21.sculpt_strokes,'multi_effector_ik':m.multi_effector_ik,'deformation_audit':m.deformation_audit,**{n:getattr(d21,n) for n in ['template_fit','landmark_projection','joint_limits','retarget_local','support_balance','spring_track','texture_budget']},'inverse_dynamics_planar':c21.inverse_dynamics_planar}
ROOT={'reference_segment':v.reference_segment,'render_mask':v.render_mask,'render_fidelity':v.render_fidelity,'compare_view':v.compare_view,'compare_multiview':v.compare_multiview,'fit_ellipsoid_views':v.fit_ellipsoid_views,'sdf_mesh':s.sdf_mesh,'garment_shell':s.garment_shell,'production_gate':g.gate,'appearance_compare':q3.appearance_compare,'lineage_gate':q3.lineage_gate,'lod_appearance':am3.audit,'compare_rgb':fx21.compare_rgb,'fx_quality_gate':fx21.fx_gate,**{n:getattr(d21,n) for n in ['sweep_mesh','visual_hull','regional_compare']},**{n:getattr(c21,n) for n in ['anatomical_loops','sew_patterns','bounded_repair']},'neural_depth_surface':n21.neural_depth_surface,'opensim_inverse':os21.opensim_inverse,'bake_quality':bq21.bake_quality,'anatomy_detect':an21.anatomy_detect,'face_sculpt':an21.face_sculpt,'fit_body_photo':an21.fit_body_photo,'fit_head_photo':an21.fit_head_photo,'character_reference_plan':ch21.reference_plan,'character_shape_gate':ch21.character_shape_gate,'character_visual_gate':look21.character_visual_gate,'roblox_mesh_package':rb21.mesh_package,'roblox_install':rb21.install,'roblox_saved_audit':rb21.saved_audit,'roblox_play_audit':rb21.play_audit,'roblox_native_build':rb21.native_build,'roblox_native_play_audit':rb21.native_play_audit}
V6=HERE.parent.parent/'ark-universal-0.6.0'/'runtime'
def discover_blender():
 config=HERE.parent/'blender_path.json'
 candidates=[]
 if os.environ.get('ARK_BLENDER_EXE'):candidates.append(os.environ['ARK_BLENDER_EXE'])
 if config.exists():candidates.append(json.loads(config.read_text(encoding='utf-8-sig'))['executable'])
 if shutil.which('blender'):candidates.append(shutil.which('blender'))
 for name in candidates:
  p=Path(name)
  if p.is_file():return p.resolve()
 raise FileNotFoundError('Set ARK_BLENDER_EXE or blender_path.json')

WORKERS={'surface_review':(HERE/'ark_blender_surface.py','job',False),'rig':(OLD/'runtime'/'ark_rig_worker.py','job',False),'contact':(OLD/'runtime'/'ark_scene_motion_audit.py','job',True),'fire_fixture':(OLD/'runtime'/'ark_fire_worker.py','dir',False),'cloth_fixture':(OLD/'runtime'/'ark_blender_animation.py','dir',False),'fire':(HERE/'ark_blender_fire.py','job',False),'perception':(V6/'ark_perception_blender.py','job',True),'uv':(V6/'ark_uv_blender.py','job',True),'uv_repair':(HERE/'ark_uv_repair.py','job',True),'bake_pbr':(V6/'ark_bake_pbr.py','job',True),'optimize_scene':(HERE/'ark_optimize_scene.py','job',True),'compute_probe':(HERE/'ark_compute_probe.py','job',False),'adaptive_lod':(HERE/'ark_lod3.py','job',True),'scene_inventory':(HERE/'ark_scene_inventory3.py','job',True),'author_motion':(HERE/'ark_motion_author3.py','job',True),'audit_motion':(HERE/'ark_motion_scene3.py','job',True),'articulate_jaw':(HERE/'ark_articulate_jaw3.py','job',True),'clip_preview':(HERE/'ark_clip_preview3.py','job',True),'asset_integrity':(HERE/'ark_asset21.py','job',True),'dynamic_lod':(HERE/'ark_live_lod21.py','job',True),'detail_region':(HERE/'ark_detail21.py','job',True),'texture_resize':(HERE/'ark_texture21.py','job',True),'preserve_fx':(HERE/'ark_fx_preserve21.py','job',True),'mesh_cleanup':(HERE/'ark_mesh_cleanup21.py','job',True),'fullfx_preview':(HERE/'ark_fullfx_preview21.py','job',True),'fx_inventory':(HERE/'ark_fx_inventory21.py','job',False),'limb_bake_rig':(HERE/'ark_limb_bake_rig21.py','job',False),'rigify_human':(HERE/'ark_rigify21.py','job',False),'human_template':(HERE/'ark_template_library21.py','job',False),'render_repair':(HERE/'ark_render_repair21.py','job',True),'cloth_pattern':(HERE/'ark_cloth_pattern21.py','job',False),'bake_compare':(HERE/'ark_bake_compare21.py','job',False),'sculpt_layers':(HERE/'ark_sculpt_worker21.py','job',True),'photo_sculpt_scene':(HERE/'ark_photo_scene21.py','job',False),'character_features':(HERE/'ark_character_features21.py','job',False),'shape_review':(HERE/'ark_shape_review21.py','job',True),'look_capture':(HERE/'ark_look_baseline21.py','job',True)}
def write(p,r):jc.write_report(p,r)
def worker_preflight(root,worker,job=None,source=None,directory=None,timeout=180):
 if worker not in WORKERS or type(timeout) not in (int,float) or not 5<=timeout<=600:raise ValueError('worker/timeout')
 script,mode,needs=WORKERS[worker];root=Path(root).resolve()
 if not script.is_file():raise ValueError('worker script missing')
 if bool(source)!=needs:raise ValueError('source requirement')
 src=jc.local(root,source) if source else None
 if src and (not src.is_file() or src.suffix.lower()!='.blend'):raise ValueError('source .blend required')
 if mode=='dir':
  if job is not None:raise ValueError('directory worker does not take job')
  arg=jc.new_path(root,directory,jc.ACTIVE_REPORTS.get())
  if any(p.is_relative_to(arg) for p in jc.ACTIVE_REPORTS.get()):raise ValueError('worker directory overlaps report')
 else:
  if directory is not None:raise ValueError('JSON worker does not take directory')
  arg=jc.local(root,job)
  if arg.suffix.lower()!='.json':raise ValueError('worker job required')
  manifest=jc.load_json(arg)
  if not isinstance(manifest,dict):raise ValueError('worker job object required')
  json.dumps(manifest,allow_nan=False)
  report=manifest.get('output') if worker in ('contact','perception') else manifest.get('report')
  if not isinstance(report,str) or Path(report).suffix.lower()!='.json':raise ValueError('explicit JSON worker report required')
  protected=(arg,src,*jc.ACTIVE_REPORTS.get())
  keys={'output','report','cache','render','frames_dir','before_render','after_render','preview','normal'}
  paths=jc.output_paths(arg.parent,manifest,protected,keys)
  # Explicit per-view destinations used by saved-scene workers.
  for row in manifest.get('views',[]):
   if isinstance(row,dict):
    for key in ('file','before','after'):
     if key in row and isinstance(row[key],str):paths.append(jc.new_path(arg.parent,row[key],protected))
  if len(set(paths))!=len(paths):raise ValueError('duplicate worker outputs')
  if any(any(p==q or p.is_relative_to(q) or q.is_relative_to(p) for q in paths[i+1:]) for i,p in enumerate(paths)):raise ValueError('overlapping worker outputs')
 return script,arg,src
def worker(root,worker,job=None,source=None,directory=None,timeout=180):
 script,arg,src=worker_preflight(root,worker,job,source,directory,timeout)
 root=Path(root).resolve()
 manifest_sha=v.digest(arg) if WORKERS[worker][1]=='job' else None
 command=[str(discover_blender()),'-b','--disable-autoexec']
 if src:command.append(str(src))
 else:command.append('--factory-startup')
 command+=['--python-exit-code','1','-P',str(script),'--',str(arg)]
 r=subprocess.run(command,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=timeout,cwd=root)
 evidence=None
 if WORKERS[worker][1]=='job':
  manifest=jc.load_json(arg,expected_sha256=manifest_sha)
  report=manifest.get('report',manifest.get('output') if worker in ('contact','perception') else None)
  if report is not None:
   rp=jc.local(arg.parent,report)
   if rp.is_file():
    try:
     rr=jc.load_json(rp,max_bytes=32*1024*1024)
     evidence={'file':str(rp.relative_to(root)),'sha256':v.digest(rp),'pass':isinstance(rr,dict) and rr.get('pass') is True}
    except (ValueError,OSError):evidence={'file':str(rp.relative_to(root)),'pass':False,'error':'invalid report'}
   else:evidence={'file':str(rp.relative_to(root)),'pass':False,'error':'missing report'}
 return {'pass':r.returncode==0 and (evidence is None or evidence['pass']),'worker':worker,'exit_code':r.returncode,'report_evidence':evidence,'stdout_tail':r.stdout[-4000:],'stderr_tail':r.stderr[-4000:],'scope':'worker execution and explicit report verdict only; artistic gate separate'}
def caps():
 old=ark_v10.dispatch('capabilities',{},HERE)
 return {'pass':True,'version':'3.0.0-rc.1','roblox_workflow':'roblox_mesh_package -> roblox_install -> roblox_saved_audit -> roblox_play_audit; roblox_native_build -> roblox_native_play_audit; local rbxlx, no publication','new_operations':{k:str(inspect.signature(f)) for k,f in {**PURE,**ROOT}.items()},'workers':list(WORKERS),'previous_1_0_operations':old['operations'],'previous_0_6_and_earlier':'explicit compatibility adapters; historical CLI remains separate','operations':{n:{'signature':str(e['signature']),'origin':e['origin'],'kind':e['kind'],'verdict_scope':'execution_only' if e['info'] else 'operation_specific'} for n,e in operation_registry().items()},'graph':['execute_pipeline','cached_pipeline'],'character_workflow':'character_project_init -> character_reference_plan -> character_build_features / character_model -> character_review -> character_shape_gate -> character_advance; marked project blocks raw operations','release_contract':'REQUIREMENTS.json; release_gate','photo_workflow':'photo_sculpt(photo,kind=body|head|face,prefix): automatic supported adult template fit; technical gate and separate artistic review','optional_models':'Depth Anything V2 Small FP32 and MediaPipe pose/face CPU adapters; no full general 3D generation'}
def operation_registry():
 rows={}
 def add(group,origin,kind,hidden=(),info=()):
  for op,fn in group.items():
   if op in rows:raise RuntimeError('duplicate operation: '+op)
   rows[op]=jc.contract(op,fn,origin,kind,hidden,op in info)
 add(PURE,'current','pure')
 add(ROOT,'current','root',('root',))
 add(ark_v10.PURE,'1.0 adapter','pure')
 add(ark_v10.ROOT,'1.0 adapter','root',('root',))
 add(la.PURE,'legacy adapter','pure',info=la.INFO)
 add(la.ROOT,'legacy adapter','root',('root',),la.INFO)
 add({'capabilities':caps},'current','pure')
 add({'blender_worker':worker},'current','root',('root',))
 add({'character_project_init':ch21.character_project_init},'current','root',('root',))
 add({n:getattr(ch21,n) for n in ('character_build_features','character_model','character_review','character_advance')},'current','worker_wrapper',('root','worker'))
 add({'photo_sculpt':pp21.photo_sculpt},'current','worker_wrapper',('root','worker'))
 add({'character_visual_capture':worker},'current','worker_wrapper',('root','worker','directory'))
 add({'release_gate':p21.release_gate},'current','special',('root','manifest_path'))
 add({'execute_graph':inline_graph,'execute_pipeline':pipeline,'cached_pipeline':cached},'current','graph',('root',))
 return rows
def inline_graph(root,tasks,max_tasks=40):
 if type(max_tasks) is not int or not 1<=len(tasks)<=max_tasks<=40:raise ValueError('task budget')
 registry=operation_registry();jc.graph_rows(tasks,registry,'inline')
 def dispatch(op,args,root,allow_graph=False):
  entry=registry[op]
  if entry['kind']!='pure' or op=='capabilities':raise ValueError('inline graph operation')
  return jc.normalize(entry['fn'](**args),entry)
 return ark_v10.p.execute_graph(root,tasks,dispatch,max_tasks)
def pipeline_preflight(root,tasks):
 registry=operation_registry();jc.graph_rows(tasks,registry,'pipeline')
 outs=[jc.validate_job({k:v for k,v in t.items() if k in ('operation','args','output')},root,registry,False,False)[2] for t in tasks]
 if len(set(outs))!=len(outs) or set(outs)&set(jc.ACTIVE_REPORTS.get()):raise ValueError('distinct task reports')
 # Validate statically known output paths for all tasks before any execution.
 # Inputs generated by dependencies are validated at actual execution time.
 destinations=list(outs)
 for t in tasks:
  if registry[t['operation']]['kind']=='root' and t['operation']!='blender_worker':
   aa=t.get('args',{});keys=jc.OUTPUT_KEYS-({'fit_data'} if t['operation'] not in ('fit_body_photo','fit_head_photo') else set())
   destinations+=jc.output_paths(root,aa,(*outs,*jc.ACTIVE_REPORTS.get()),keys)
   if t['operation']=='roblox_mesh_package':destinations.append(jc.new_path(root,aa['package'],(*outs,*jc.ACTIVE_REPORTS.get())))
 if len(set(destinations))!=len(destinations):raise ValueError('graph output alias')
 return outs
def pipeline(root,tasks):
 outs=pipeline_preflight(root,tasks)
 plan=ark_v10.p.plan(tasks);by={t['id']:t for t in tasks};res={}
 for wave in plan['waves']:
  for id in wave:
   t=by[id]
   if any(not res[d]['pass'] for d in t.get('depends',[])):
    res[id]={'pass':False,'status':'blocked'};continue
   try:
    p=jc.local(root,t['output'])
    token=jc.ACTIVE_REPORTS.set((*jc.ACTIVE_REPORTS.get(),*(q for q in outs if q!=p)))
    try:rr=run({k:v for k,v in t.items() if k in ('operation','args','output')},root,False)
    finally:jc.ACTIVE_REPORTS.reset(token)
    res[id]={'pass':rr['pass'],'status':'completed' if rr['pass'] else 'failed','report':t['output'],'sha256':v.digest(p)}
   except Exception as e:res[id]={'pass':False,'status':'failed','error':str(e),'error_type':type(e).__name__}
 return {'pass':all(x['pass'] for x in res.values()),'tasks':res,'scope':'bounded dependency execution; not a multi-artifact transaction'}
def cached(root,tasks,cancel_file=None):
 jc.graph_rows(tasks,operation_registry(),'cached')
 if cancel_file is not None:jc.local(root,cancel_file)
 code=p21.hash_obj({str(x.relative_to(HERE.parent.parent)):v.digest(x) for folder in [HERE,OLD/'runtime',V6,HERE.parent.parent/'ark-universal-0.5.0'/'runtime',HERE.parent.parent/'ark-universal-0.4.0'/'runtime',HERE.parent.parent/'ark-universal-0.3.0'/'runtime'] for x in sorted(folder.glob('*.py'))})
 return p21.cached_graph(root,tasks,run,code,cancel_file)
def validate(job,root,allow_graph=True,preflight=True):
 root=Path(root).resolve();reg=operation_registry()
 op,a,out=jc.validate_job(job,root,reg,allow_graph)
 if out in jc.ACTIVE_REPORTS.get():raise ValueError('report alias')
 if preflight and op=='blender_worker':
  token=jc.ACTIVE_REPORTS.set((*jc.ACTIVE_REPORTS.get(),out))
  try:worker_preflight(root,**a)
  finally:jc.ACTIVE_REPORTS.reset(token)
 elif op in jc.GRAPHS:
  jc.graph_rows(a['tasks'],reg,{'execute_graph':'inline','execute_pipeline':'pipeline','cached_pipeline':'cached'}[op])
  if op=='cached_pipeline' and any(t['operation'] not in p21.CACHEABLE for t in a['tasks']):raise ValueError('noncacheable task operation')
  if op=='execute_pipeline':
   token=jc.ACTIVE_REPORTS.set((*jc.ACTIVE_REPORTS.get(),out))
   try:pipeline_preflight(root,a['tasks'])
   finally:jc.ACTIVE_REPORTS.reset(token)
 return op,a,out,reg[op]
def run(job,root,allow_graph=True):
 root=Path(root).resolve()
 op,a,out,entry=validate(job,root,allow_graph,preflight=False)
 token=jc.ACTIVE_REPORTS.set((*jc.ACTIVE_REPORTS.get(),out))
 try:
  blocked=ch21.enforce_project(root,op,a)
  if blocked is not None:r=blocked
  elif entry['kind']=='pure':r=entry['fn'](**a)
  elif op=='character_visual_capture':r=worker(root,'look_capture',**a)
  elif entry['kind']=='worker_wrapper':r=entry['fn'](root,worker=worker,**a)
  elif op=='release_gate':r=p21.release_gate(root,a['evidence'],HERE.parent/'REQUIREMENTS.json')
  else:r=entry['fn'](root,**a)
  r=jc.normalize(r,entry);write(out,r);return r
 finally:jc.ACTIVE_REPORTS.reset(token)
def main():
 parser=argparse.ArgumentParser();parser.add_argument('job',type=Path);parser.add_argument('--validate',action='store_true');parser.add_argument('--expect-sha256')
 args=parser.parse_args();j=args.job.resolve()
 try:
  job=jc.load_json(j,expected_sha256=args.expect_sha256)
  if args.validate:
   op,a,out,_=validate(job,j.parent,preflight=False);blocked=ch21.enforce_project(j.parent,op,a)
   if blocked is not None:raise ValueError('project policy blocks operation')
   validate(job,j.parent);r={'pass':True,'operation':op,'output':job['output'],'scope':'structural preflight only; kernel and execution checks remain'}
  else:r=run(job,j.parent)
  print(json.dumps(r,allow_nan=False));return 0 if r['pass'] else 1
 except Exception as e:
  print(json.dumps({'pass':False,'status':'error','error_type':type(e).__name__,'error':str(e)},allow_nan=False),file=sys.stderr)
  return 2
if __name__=='__main__':sys.exit(main())
