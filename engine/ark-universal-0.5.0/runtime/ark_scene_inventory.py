"""Measure approximate projected AABB footprints and evaluated triangle costs."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,path,sha,ids

def run(spec,root):
    source=Path(bpy.data.filepath);req(source.is_file(),'saved asset');before=sha(source)
    c=bpy.data.collections.get(spec['collection']);req(c is not None,'missing collection')
    s=bpy.context.scene;s.frame_set(spec.get('frame',1));dg=bpy.context.evaluated_depsgraph_get()
    names=spec['cameras'];ids(names);req(len(names)<=16,'camera budget')
    cams=[bpy.data.objects.get(n) for n in names];req(all(o and o.type=='CAMERA' and o.data.type in ('PERSP','ORTHO') for o in cams),'supported cameras')
    width=s.render.resolution_x*s.render.resolution_percentage/100;height=s.render.resolution_y*s.render.resolution_percentage/100
    result=[]
    for o in c.all_objects:
        if o.type!='MESH':continue
        e=o.evaluated_get(dg);m=e.to_mesh()
        try:m.calc_loop_triangles();tris=len(m.loop_triangles)
        finally:e.to_mesh_clear()
        pts=[e.matrix_world@Vector(v) for v in e.bound_box]
        by={}
        for camera in cams:
            p=[world_to_camera_view(s,camera,v) for v in pts]
            if all(v.z<=camera.data.clip_start for v in p):pixels=0
            elif any(v.z<=camera.data.clip_start for v in p):pixels=max(width,height)
            else:
                x0,x1=min(v.x for v in p),max(v.x for v in p);y0,y1=min(v.y for v in p),max(v.y for v in p)
                w=max(0,min(1,x1)-max(0,x0))*width;h=max(0,min(1,y1)-max(0,y0))*height
                pixels=max(w,h) if w>0 and h>0 else 0
            by[camera.name]=round(pixels,3)
        result.append({'id':o.name,'base':tris,'pixels':max(by.values()),'views':by,'bone':o.parent_bone if o.parent_type=='BONE' else None})
    req(sha(source)==before,'source changed')
    return {'pass':True,'source_sha256':before,'frame':s.frame_current,'mesh_objects':len(result),'triangles':sum(p['base'] for p in result),'parts':result,'scope':'projected bounds in specified cameras, conservative near clip; no occlusion or exact surface coverage; importance/feature cost remain authored'}
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();spec=json.loads(p.read_text(encoding='utf-8-sig'));out=path(p.parent,spec['output']);req(not out.exists(),'refuse overwrite')
    r=run(spec,p.parent)
    with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
    print(json.dumps({k:v for k,v in r.items() if k!='parts'}))
