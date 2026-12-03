"""ARK 0.6 job registry: bounded, typed operation dispatch; legacy 0.5 compatibility."""
import argparse,json,sys
from pathlib import Path
from ark_quality import req,path,sha
import ark_v5 as legacy,ark_deep_research as research,ark_deep_geometry as geo,ark_deep_reference as ref
import trimesh
from ark_uv_quality import uv_quality
import ark_deep_knowledge as knowledge
def export(root,name,mesh):
    p=path(root,name);req(p.suffix.lower() in ('.obj','.stl','.ply') and not p.exists(),'new OBJ/STL/PLY required')
    with p.open('xb') as f:
        raw=mesh.export(file_type=p.suffix[1:]);f.write(raw.encode('utf8') if isinstance(raw,str) else raw)
    return {'file':name,'sha256':sha(p),'triangles':len(mesh.faces),'watertight':bool(mesh.is_watertight)}
def mesh(root,name):
    p=path(root,name);req(p.suffix.lower() in ('.obj','.stl','.ply') and p.stat().st_size<=300_000_000,'mesh format/budget')
    # Preserve defects in input for repair; OBJ external materials not loaded.
    return geo.open_mesh(trimesh.load_mesh(p,process=False,skip_materials=True))
PURE={'evidence_audit':research.evidence_audit,'dependency_plan':research.dependency_plan,'impact_analysis':research.impact_analysis,'knowledge_search':lambda **a:{'pass':True,'results':research.knowledge_search(**a)},'research_plan':research.research_plan,'resource_snapshot':research.resource_snapshot,'symbolic_check':research.symbolic_check,'reference_coverage':ref.reference_coverage,'triangulate_tracks':ref.triangulate_tracks,'swept_aabb':geo.swept_aabb,'uv_quality':uv_quality,'suspension_response':geo.suspension_response,'dimension_conflicts':knowledge.dimension_conflicts}
ROOT={'code_inspect':research.code_inspect,'reference_scan':ref.reference_scan,'stereo_reconstruct':ref.stereo_reconstruct,'dense_stereo':ref.dense_stereo,'crop_reference':ref.crop_reference,'knowledge_snapshot':knowledge.knowledge_snapshot,'knowledge_retrieve':knowledge.knowledge_retrieve,'experiment_select':knowledge.experiment_select,'scene_diff':knowledge.scene_diff}
MESH={'mesh_perception':geo.mesh_perception,'mass_properties':geo.mass_properties}
GEN={'gear_mesh':geo.gear_mesh,'anatomy_mesh':geo.anatomy_mesh}
REPAIR={'mesh_repair':geo.mesh_repair,'decimate':geo.decimate}
def run(job,root):
    op=job['operation'];args=dict(job.get('args',{}));out=path(root,job['output']);req(not out.exists(),'refuse overwrite')
    if op=='capabilities':
        import inspect
        registry={**PURE,**ROOT,**MESH,**GEN,**REPAIR,'surface_reconstruct':geo.surface_reconstruct,'cylinder_assembly':geo.cylinder_assembly}
        r={'pass':True,'version':'0.6.0','operations':{k:{'signature':str(inspect.signature(v)),'module':v.__module__} for k,v in sorted(registry.items())},'workers':['ark_perception_blender.py','ark_bake_pbr.py','ark_uv_blender.py'],'legacy':'0.5.0 and earlier via ark_v5.run'}
    elif op in PURE:r=PURE[op](**args)
    elif op in ROOT:
        req(op!='crop_reference' or path(root,args['output'])!=out,'distinct crop/report paths')
        r=ROOT[op](root,**args)
    elif op in MESH:r=MESH[op](mesh(root,args.pop('mesh')),**args)
    elif op in GEN:
        name=args.pop('mesh_output');req(path(root,name)!=out,'distinct report/mesh')
        m=GEN[op](**args);req(m.is_volume,'generated mesh invalid');r={'pass':True,'mesh':export(root,name,m),'scope':'authored parametric template; not certified mechanical/anatomical reference'}
    elif op in REPAIR:
        name=args.pop('mesh_output');req(path(root,name)!=out,'distinct report/mesh')
        m,r=REPAIR[op](mesh(root,args.pop('mesh')),**args)
        if r['pass']:r['mesh']=export(root,name,m)
    elif op=='surface_reconstruct':
        name=args.pop('mesh_output');req(path(root,name)!=out,'distinct report/mesh')
        m,r=geo.surface_reconstruct(**args)
        if r['pass']:r['mesh']=export(root,name,m)
    elif op=='cylinder_assembly':
        outputs=args.pop('mesh_outputs');req(set(outputs)=={'barrel','rod','cap'},'component output names');ps=[path(root,n) for n in outputs.values()];req(len(set(ps))==3 and out not in ps and all(not p.exists() and p.suffix.lower() in ('.obj','.stl','.ply') for p in ps),'distinct new outputs')
        m=geo.cylinder_assembly(**args);r={'pass':True,'parts':{k:export(root,outputs[k],v) for k,v in m.items()},'scope':'three rigid parts, visual prototype, not engineering certified'}
    else:return legacy.run(job,root)
    with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
    return r
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('job',type=Path);p=parser.parse_args().job.resolve()
    r=run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
    print(json.dumps({k:v for k,v in r.items() if k not in ('points','images','files','parts','results')},allow_nan=False))
    sys.exit(0 if r.get('pass',r.get('topology',{}).get('pass',True)) else 1)
