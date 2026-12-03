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
def write(p,r):
 with p.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
def worker(root,worker,job=None,source=None,directory=None,timeout=180):
 if worker not in WORKERS or not 5<=timeout<=600:raise ValueError('worker/timeout')
 script,mode,needs=WORKERS[worker];root=Path(root)
 if needs and not source:raise ValueError('source required')
 if source and not needs:raise ValueError('source disallowed')
 arg=v.safe(root,job if mode=='job' else directory)
 if mode=='dir' and arg.exists():raise ValueError('new worker directory')
 if mode=='job' and (not arg.is_file() or arg.suffix!='.json'):raise ValueError('job required')
 command=[str(discover_blender()),'-b']
 if source:command.append(str(v.safe(root,source)))
 command+=['--disable-autoexec','--python-exit-code','1','-P',str(script),'--',str(arg)]
 if not source:command.insert(2,'--factory-startup')
 r=subprocess.run(command,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=timeout,cwd=root)
 return {'pass':r.returncode==0,'worker':worker,'exit_code':r.returncode,'stdout_tail':r.stdout[-4000:],'stderr_tail':r.stderr[-4000:],'scope':'worker execution only; artistic gate separate'}
def caps():
 old=ark_v10.dispatch('capabilities',{},HERE)
 return {'pass':True,'version':'3.0.0-rc.1','roblox_workflow':'roblox_mesh_package -> roblox_install -> roblox_saved_audit -> roblox_play_audit; roblox_native_build -> roblox_native_play_audit; local rbxlx, no publication','new_operations':{k:str(inspect.signature(f)) for k,f in {**PURE,**ROOT}.items()},'workers':list(WORKERS),'previous_1_0_operations':old['operations'],'previous_0_6_and_earlier':'direct delegation','graph':['execute_pipeline','cached_pipeline'],'character_workflow':'character_project_init -> character_reference_plan -> character_build_features / character_model -> character_review -> character_shape_gate -> character_advance; marked project blocks raw operations','release_contract':'REQUIREMENTS.json; release_gate','photo_workflow':'photo_sculpt(photo,kind=body|head|face,prefix): automatic supported adult template fit; technical gate and separate artistic review','optional_models':'Depth Anything V2 Small FP32 and MediaPipe pose/face CPU adapters; no full general 3D generation'}
def run(job,root,allow_graph=True):
 root=Path(root).resolve();out=v.safe(root,job['output']);op=job['operation'];a=dict(job.get('args',{}))
 if out.exists():raise FileExistsError(out)
 blocked=ch21.enforce_project(root,op,a)
 if blocked is not None:
  write(out,blocked);return blocked
 if op=='capabilities':r=caps()
 elif op=='character_project_init':r=ch21.character_project_init(root,**a)
 elif op in PURE:r=PURE[op](**a)
 elif op in ROOT:r=ROOT[op](root,**a)
 elif op=='blender_worker':r=worker(root,**a)
 elif op=='photo_sculpt':r=pp21.photo_sculpt(root,worker=worker,**a)
 elif op=='character_build_features':r=ch21.character_build_features(root,worker=worker,**a)
 elif op=='character_model':r=ch21.character_model(root,worker=worker,**a)
 elif op=='character_review':r=ch21.character_review(root,worker=worker,**a)
 elif op=='character_advance':r=ch21.character_advance(root,worker=worker,**a)
 elif op=='character_visual_capture':r=worker(root,'look_capture',**a)
 elif op=='release_gate':r=p21.release_gate(root,a['evidence'],HERE.parent/'REQUIREMENTS.json')
 elif op=='cached_pipeline' and allow_graph:
  code=p21.hash_obj({str(x.relative_to(HERE.parent.parent)):v.digest(x) for folder in [HERE,OLD/'runtime',V6,HERE.parent.parent/'ark-universal-0.5.0'/'runtime',HERE.parent.parent/'ark-universal-0.4.0'/'runtime',HERE.parent.parent/'ark-universal-0.3.0'/'runtime'] for x in sorted(folder.glob('*.py'))})
  r=p21.cached_graph(root,a['tasks'],run,code,a.get('cancel_file'))
 elif op=='cached_pipeline':raise ValueError('nested cached graph')
 elif op=='execute_pipeline' and allow_graph:
  tasks=a['tasks']
  if not 1<=len(tasks)<=40:raise ValueError('task budget')
  plan=ark_v10.p.plan(tasks);by={t['id']:t for t in tasks};res={}
  outs=[v.safe(root,t['output']) for t in tasks]
  if len(set(outs))!=len(outs) or out in outs or any(p.exists() for p in outs):raise ValueError('distinct new task reports')
  for wave in plan['waves']:
   for id in wave:
    t=by[id]
    if any(not res[d]['pass'] for d in t.get('depends',[])):
     res[id]={'pass':False,'status':'blocked'};continue
    if t['operation']=='execute_pipeline':raise ValueError('nested pipeline disallowed')
    try:
     rr=run(t,root,False);p=v.safe(root,t['output'])
     res[id]={'pass':rr.get('pass') is True,'status':'completed','report':t['output'],'sha256':v.digest(p)}
    except Exception as e:res[id]={'pass':False,'status':'failed','error':str(e)}
  r={'pass':all(x['pass'] for x in res.values()),'tasks':res,'scope':'bounded dependency execution; not autonomous modeling'}
 elif op=='execute_pipeline':raise ValueError('nested pipeline')
 else:return ark_v10.run(job,root)
 write(out,r);return r
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('job',type=Path);j=p.parse_args().job.resolve()
 r=run(json.loads(j.read_text(encoding='utf-8-sig')),j.parent)
 print(json.dumps(r,allow_nan=False));sys.exit(0 if r.get('pass',False) else 1)
