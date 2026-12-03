"""Read-only evaluated mesh discovery and UV audit for Blender saved assets.
Unclassified overlaps require review, not automatic deletion or repair."""
import bpy,bmesh,sys,json,math
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,path,sha
from ark_adaptive import broadphase,audit_uv

def snapshot(ob,dg):
    e=ob.evaluated_get(dg);m=e.to_mesh()
    try:
        m.calc_loop_triangles()
        pts=[e.matrix_world@v.co for v in m.vertices]
        req(pts,'empty evaluated mesh: '+ob.name)
        tri=[tuple(f.vertices) for f in m.loop_triangles]
        lo=[min(v[i] for v in pts) for i in range(3)];hi=[max(v[i] for v in pts) for i in range(3)]
        return {'id':ob.name,'lo':lo,'hi':hi},pts,tri
    finally:e.to_mesh_clear()

def uv_report(ob):
    me=ob.data
    if not me.uv_layers:return {'pass':False,'reason':'missing UV'}
    me.calc_loop_triangles();uv=me.uv_layers.active
    return audit_uv([[tuple(uv.uv[i].vector) for i in t.loops] for t in me.loop_triangles])

def run(spec,root):
    source=Path(bpy.data.filepath);req(source.is_file(),'saved asset required');before=sha(source)
    c=bpy.data.collections.get(spec['collection']);req(c is not None,'collection missing')
    mesh={o.name:o for o in c.all_objects if o.type=='MESH'}
    req(mesh and len(mesh)<=3000,'mesh budget')
    s=bpy.context.scene;frames=spec.get('frames',[1]);req(isinstance(frames,list) and 0<len(frames)<=100 and len(set(frames))==len(frames) and all(type(f) is int and s.frame_start<=f<=s.frame_end for f in frames),'sampled frame budget')
    allow={}
    for a in spec.get('allowed_contacts',[]):
        p=a['pair'];req(len(p)==2 and len(set(p))==2 and all(x in mesh for x in p) and isinstance(a['reason'],str) and a['reason'].strip(),'explicit allowed contact')
        allow[tuple(sorted(p))]=a['reason']
    max_pairs=spec.get('max_pairs_per_frame',50000);max_findings=spec.get('max_findings',20000)
    req(type(max_findings) is int and 1<=max_findings<=100000,'findings budget')
    findings=[];complete=True;counts=[];all_hits=0;allowed_hits=0
    for f in frames:
        s.frame_set(f);dg=bpy.context.evaluated_depsgraph_get()
        bounds=[];data={}
        for n,ob in mesh.items():
            b,pts,tri=snapshot(ob,dg);bounds.append(b);data[n]=(pts,tri)
        broad=broadphase(bounds,max_pairs=max_pairs);complete &= broad['complete'];trees={};hit=0;ok=0
        for a,b in broad['pairs']:
            for n in (a,b):
                if n not in trees:
                    pts,tri=data[n];trees[n]=BVHTree.FromPolygons(pts,tri,all_triangles=True) if tri else None
            if trees[a] is None or trees[b] is None:continue
            overlaps=trees[a].overlap(trees[b])
            if not overlaps:continue
            hit+=1;pair=tuple(sorted((a,b)))
            if pair in allow:ok+=1;continue
            if len(findings)<max_findings:findings.append({'frame':f,'pair':list(pair),'triangle_pairs':len(overlaps),'status':'unclassified'})
            else:complete=False
        counts.append({'frame':f,'candidates':len(broad['pairs']),'overlaps':hit,'allowed':ok});all_hits+=hit;allowed_hits+=ok
    uv={n:uv_report(o) for n,o in mesh.items()};bad={n:v for n,v in uv.items() if not v['pass']}
    req(sha(source)==before,'input changed')
    return {'pass':bool(complete and not findings and not bad),'complete':bool(complete),'source_sha256':before,'mesh_objects':len(mesh),'frames':counts,'collision_hits':all_hits,'allowed_hits':allowed_hits,'unclassified_count':all_hits-allowed_hits,'unclassified':findings,'uv_failed':bad,'uv_passed':len(mesh)-len(bad),'scope':'sampled frames, evaluated triangle BVH for discovered AABB pairs; intended contacts require explicit decisions; no containment/self-intersection, swept continuous collision, UV overlaps or visual acceptance'}

if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();spec=json.loads(p.read_text(encoding='utf-8-sig'));out=path(p.parent,spec['output']);req(not out.exists(),'refuse overwrite')
    result=run(spec,p.parent)
    with out.open('x',encoding='utf8') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result.items() if k not in ('unclassified','uv_failed')}))
    if not result['pass']:raise RuntimeError('discovery gate requires review; report saved')
