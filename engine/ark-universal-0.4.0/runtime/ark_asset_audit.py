"""Headless read-only asset QA. Run on a saved blend; no save or scene edit beyond frame evaluation."""
import bpy,bmesh,math,json,sys,hashlib
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_blender import mesh_report,tree,req
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(spec,root):
    s=bpy.context.scene;blend=Path(bpy.data.filepath);req(blend.is_file(),'saved input required');before=digest(blend)
    col=bpy.data.collections.get(spec['collection']);req(col is not None,'asset collection missing')
    obs={o.name:o for o in col.all_objects};mesh={n:o for n,o in obs.items() if o.type=='MESH'};req(mesh,'no meshes')
    frame=int(spec.get('rest_frame',1));s.frame_set(frame);dg=bpy.context.evaluated_depsgraph_get()
    reports={n:mesh_report(o,dg,closed=spec.get('closed',True)) for n,o in mesh.items()}
    failures=[n for n,r in reports.items() if not r['pass']]
    uv_missing=[n for n,o in mesh.items() if len(o.data.uv_layers)==0]
    materials={m.name for o in obs.values() if o.type in {'MESH','CURVE','FONT'} for m in o.data.materials if m}
    images=set()
    for name in materials:
        m=bpy.data.materials[name]
        if m.node_tree:
            for node in m.node_tree.nodes:
                if node.type=='TEX_IMAGE' and node.image:images.add(node.image.name)
    texture_px=max((max(bpy.data.images[n].size) for n in images),default=0)
    rig=obs.get(spec.get('rig',''));clips=spec.get('clips',[])
    req(not clips or (rig and rig.type=='ARMATURE'),'rig missing')
    req(len({c['name'] for c in clips})==len(clips),'duplicate clip name')
    intervals=[(c['start'],c['end']) for c in clips];req(all(type(a)==type(b)==int and s.frame_start<=a<b<=s.frame_end for a,b in intervals),'bad clip range')
    allframes=sum(b-a+1 for a,b in intervals);req(allframes<=int(spec.get('frame_budget',2000))<=5000,'frame budget')
    checks=[];endpoints=[];rolling=[];collision=[];pairs=spec.get('forbidden_pairs',[]);req(len(pairs)<=64,'collision pair budget')
    for a,b in pairs:req(a in mesh and b in mesh and a!=b,'missing collision object')
    roll=spec.get('rolling',{});ram=spec.get('actuator',{});roll_names=set(roll.get('clips',[]));ram_names=set(ram.get('clips',[]));pair_clips=set(spec.get('collision_clips',[]))
    names={c['name'] for c in clips};req(roll_names|ram_names|pair_clips<=names,'unknown test clip')
    if roll:
        req(roll['root'] in rig.pose.bones and all(n in rig.pose.bones for n in roll['wheels']),'missing rolling bones')
        req(math.isfinite(roll['radius_m']) and roll['radius_m']>0,'invalid radius')
        req(roll['distance_axis'] in [0,1,2] and roll['angle_axis'] in [0,1,2] and roll['sign'] in [-1,1],'invalid rolling axes')
    if ram:req(all(n in obs for n in [ram['base'],ram['target'],ram['rod']]),'missing actuator objects')
    strips=[st for tr in rig.animation_data.nla_tracks for st in tr.strips] if rig and rig.animation_data else []
    for c in clips:
        start,end=c['start'],c['end'];first=None;last=None;maxmotion=0;maxslip=0;maxendpoint=0;minlen=float('inf');maxlen=0;hits=0;nonfinite=False
        name=c['name'];linked=any(st.action and st.action.name==c.get('action',name) and abs(st.frame_start-start)<1e-4 and abs(st.frame_end-end)<1.1 for st in strips)
        for f in range(start,end+1):
            s.frame_set(f);bpy.context.view_layer.update()
            pose={b.name:tuple(b.location)+tuple(b.rotation_euler if b.rotation_mode not in ['QUATERNION','AXIS_ANGLE'] else b.rotation_quaternion if b.rotation_mode=='QUATERNION' else b.rotation_axis_angle) for b in rig.pose.bones}
            if any(not math.isfinite(v) for values in pose.values() for v in values):nonfinite=True
            if first is None:first=pose
            last=pose;maxmotion=max(maxmotion,max(abs(x-y) for n in pose for x,y in zip(pose[n],first[n])))
            if name in roll_names:
                rootbone=roll['root'];d=roll['sign']*(pose[rootbone][roll['distance_axis']]-first[rootbone][roll['distance_axis']])
                for wheel in roll['wheels']:
                    axis=3+roll['angle_axis'];a=pose[wheel][axis]-first[wheel][axis];maxslip=max(maxslip,abs(d-roll['radius_m']*a))
            if name in ram_names:
                target=obs[ram['target']].matrix_world.translation;base=obs[ram['base']].matrix_world.translation
                endpt=obs[ram['rod']].matrix_world@Vector(ram['local_endpoint']);err=(target-endpt).length;l=(target-base).length
                maxendpoint=max(maxendpoint,err);minlen=min(minlen,l);maxlen=max(maxlen,l)
            if name in pair_clips:
                dg=bpy.context.evaluated_depsgraph_get();trees={}
                for a,b in pairs:
                    for n in [a,b]:
                        if n not in trees:trees[n]=tree(mesh[n],dg)
                    n=len(trees[a].overlap(trees[b]))
                    if n:
                        hits+=1
                        if len(collision)<100:collision.append({'clip':name,'frame':f,'pair':[a,b],'hits':n})
        seam=max(abs(x-y) for n in first for x,y in zip(first[n],last[n])) if c.get('loop') else None
        checks.append({'name':name,'frames':end-start+1,'motion':maxmotion,'linked':linked,'loop_error':seam,'pass':linked and not nonfinite and maxmotion>1e-5 and (seam is None or seam<=spec.get('loop_tolerance',.001))})
        if name in roll_names:rolling.append({'name':name,'max_slip_m':maxslip,'pass':maxslip<=roll['tolerance_m']})
        if name in ram_names:endpoints.append({'name':name,'max_endpoint_error_m':maxendpoint,'length_range_m':[minlen,maxlen],'pass':maxendpoint<=ram['tolerance_m']})
    s.frame_set(frame)
    missing=[n for n in spec.get('required_objects',[]) if n not in obs]
    tris=sum(r['triangles'] for r in reports.values());limits=spec.get('limits',{});budget_errors=[n for n,v in [('triangles',tris),('materials',len(materials)),('texture_px',texture_px)] if n in limits and v>limits[n]]
    errors=[*failures,*missing,*budget_errors,*[c['name'] for c in checks+rolling+endpoints if not c['pass']]]
    if collision:errors.append('forbidden pair overlap')
    if spec.get('require_uv',False) and uv_missing:errors.append('missing UV')
    req(digest(blend)==before,'input blend changed')
    return {'pass':not errors,'errors':errors,'blend_sha256':before,'collection':col.name,'objects':len(obs),'triangles':tris,'mesh_objects':len(mesh),'material_count':len(materials),'texture_px':texture_px,'uv_missing_count':len(uv_missing),'uv_missing_examples':uv_missing[:30],'required_missing':missing,'mesh_failures':failures,'frames_checked':allframes,'clips':checks,'rolling':rolling,'actuator':endpoints,'forbidden_pairs':pairs,'collision_clips':list(pair_clips),'collision_hits':collision,'scope':'rest-frame evaluated mesh topology; every integer clip frame pose checks; explicitly selected triangle BVH pairs only (no containment/all-pairs); UV existence, not quality; no art acceptance'}
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();spec=json.loads(p.read_text(encoding='utf-8-sig'));out=(p.parent/spec['output']).resolve();req(out.is_relative_to(p.parent) and out!=p and not out.exists(),'invalid output')
    r=run(spec,p.parent)
    with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in r.items() if k not in ['clips','uv_missing_examples']},allow_nan=False))
    if not r['pass']:raise RuntimeError('asset QA gate failed; report saved')
