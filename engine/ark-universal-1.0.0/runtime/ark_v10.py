"""ARK 1.0 candidate CLI: isolated extensions with unchanged v0.6 dispatch."""
import sys,json,argparse,inspect
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'vendor'))
sys.path.append(str(HERE.parent.parent/'ark-universal-0.6.0'/'runtime'))
import animation as a,vision as v,production as p,integrations as i,motion as m,advanced as adv,ipc_collision as ipc
PURE={n:getattr(a,n) for n in ['fabrik','slerp','retarget_rotations','contact_audit','weight_audit','normalize_weights','motion_match','loop_audit','smooth_motion','moving_sphere_ccd','balance','compress_motion']}
PURE.update({n:getattr(m,n) for n in ['ccd_ik','jacobian_ik','inertial_decay','gait_targets','segment_weights']})
PURE.update({n:getattr(v,n) for n in ['landmark_compare','depth_compare']})
PURE.update({n:getattr(p,n) for n in ['plan','candidate_select']})
PURE.update({n:getattr(i,n) for n in ['tabular_summary','linear_constraints','python_structure']})
PURE.update({n:getattr(adv,n) for n in ['pendulum_sim','harmonic_scalar','optimize_quadratic','trace_graph']})
PURE.update({n:getattr(ipc,n) for n in ['point_triangle_ccd','edge_edge_ccd']})
ROOT={'silhouette_compare':v.silhouette_compare,'optical_flow':v.optical_flow,'artifact_verify':p.artifact_verify,'usd_mesh_roundtrip':adv.usd_mesh_roundtrip,'materialx_surface':adv.materialx_surface}
def dispatch(op,args,root,allow_graph=True):
 if op in PURE:return PURE[op](**args)
 if op in ROOT:return ROOT[op](root,**args)
 if op=='execute_graph' and allow_graph:return p.execute_graph(root,dispatch=dispatch,**args)
 if op=='capabilities':return {'pass':True,'version':'1.0.0-preview.1','operations':{k:str(inspect.signature(f)) for k,f in {**PURE,**ROOT}.items()},'graph':'execute_graph','optional_import_discovery':i.probe(),'legacy':'0.6 job dispatch unchanged','blender_worker':'ark_blender_animation.py'}
 raise ValueError('unknown or disallowed graph operation '+op)
def run(job,root):
 op=job['operation'];out=p.safe(root,job['output'])
 if out.exists():raise FileExistsError(out)
 if op not in PURE and op not in ROOT and op not in ('execute_graph','capabilities'):
  import ark_v6
  return ark_v6.run(job,root)
 r=dispatch(op,dict(job.get('args',{})),root)
 with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
 return r
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('job',type=Path);j=parser.parse_args().job.resolve()
 r=run(json.loads(j.read_text(encoding='utf-8-sig')),j.parent)
 print(json.dumps(r,allow_nan=False));sys.exit(0 if r.get('pass',False) else 1)
