"""Read-only semantic/spatial inspection of a saved Blender scene, in world coordinates."""
import bpy,bmesh,sys,json,math
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,sha,path,arr,ids

def inspect(spec):
    p=Path(bpy.data.filepath);req(p.is_file(),'saved input required');before=sha(p)
    coll=bpy.data.collections.get(spec['collection']);req(coll is not None,'collection missing')
    s=bpy.context.scene;frames=spec.get('frames',[s.frame_current]);req(isinstance(frames,list) and 1<=len(frames)<=30 and all(type(f) is int for f in frames),'frame budget')
    names=spec.get('objects')
    selected={o.name:o for o in coll.all_objects}
    if names is not None:
        ids(names);req(set(names)<=set(selected),'missing named object');selected={n:selected[n] for n in names}
    req(len(selected)<=3000,'object budget')
    rays=spec.get('rays',[]);req(len(rays)<=100,'ray budget')
    rayvec=[]
    for r in rays:
        a=Vector(arr(r['origin'],(3,)).tolist());d=Vector(arr(r['direction'],(3,)).tolist());req(d.length>1e-8,'zero ray')
        rayvec.append((a,d.normalized()))
    plane=spec.get('plane');normal=None
    if plane:
        origin=Vector(arr(plane['origin'],(3,)).tolist());normal=Vector(arr(plane['normal'],(3,)).tolist());req(normal.length>1e-8,'zero plane normal');normal.normalize()
    all_frames=[]
    for frame in frames:
        s.frame_set(frame);dg=bpy.context.evaluated_depsgraph_get();rows=[];hits=[None]*len(rayvec)
        for name,o in sorted(selected.items()):
            e=o.evaluated_get(dg);row={'id':name,'type':o.type,'parent':o.parent.name if o.parent else None,'parent_bone':o.parent_bone if o.parent_type=='BONE' else None,'world_matrix':[list(r) for r in e.matrix_world],'materials':[m.name if m else None for m in getattr(e.data,'materials',[])]}
            if o.type=='MESH':
                m=e.to_mesh()
                try:
                    m.calc_loop_triangles();v=[e.matrix_world@x.co for x in m.vertices];tri=[tuple(t.vertices) for t in m.loop_triangles]
                    if v:
                        lo=[min(x[i] for x in v) for i in range(3)];hi=[max(x[i] for x in v) for i in range(3)]
                        row.update(vertices=len(v),triangles=len(tri),bounds=[lo,hi],extents=[b-a for a,b in zip(lo,hi)],uv_layers=[u.name for u in m.uv_layers])
                        if spec.get('surface_stats',False):
                            bm=bmesh.new();bm.from_mesh(m)
                            try:
                                angles=[math.degrees(edge.calc_face_angle()) for edge in bm.edges if edge.is_manifold]
                                row['surface']={'boundary_edges':sum(edge.is_boundary for edge in bm.edges),'nonmanifold_edges':sum(not edge.is_manifold for edge in bm.edges),'mean_dihedral_deg':sum(angles)/len(angles) if angles else None,'sharp_edges_30deg':sum(a>30 for a in angles),'area_world_m2':sum((v[b]-v[a]).cross(v[c]-v[a]).length*.5 for a,b,c in tri)}
                            finally:bm.free()
                        if rayvec and tri:
                            tree=BVHTree.FromPolygons(v,tri,all_triangles=True)
                            for i,(a,d) in enumerate(rayvec):
                                loc,n,idx,distance=tree.ray_cast(a,d)
                                if loc is not None and (hits[i] is None or distance<hits[i]['distance']):
                                    hits[i]={'object':name,'point':list(loc),'normal':list(n),'distance':distance,'triangle':idx}
                        if normal is not None:
                            # Slice triangles: skip coplanar triangles explicitly; count segments/length.
                            dist=[normal.dot(x-origin) for x in v];length=0.;count=0;coplanar=0;sample=[]
                            for a,b,c in tri:
                                ij=(a,b,c);ds=[dist[j] for j in ij]
                                if all(abs(x)<1e-8 for x in ds):coplanar+=1;continue
                                if min(ds)>1e-8 or max(ds)<-1e-8:continue
                                cut=[]
                                for j,k in ((a,b),(b,c),(c,a)):
                                    x,y=dist[j],dist[k]
                                    if abs(x)<1e-8:cut.append(v[j])
                                    if x*y<0 and abs(x)>1e-8 and abs(y)>1e-8:cut.append(v[j]+(v[k]-v[j])*(x/(x-y)))
                                uniq=[]
                                for q in cut:
                                    if not any((q-w).length<1e-7 for w in uniq):uniq.append(q)
                                if len(uniq)==2:
                                    count+=1;length+=(uniq[1]-uniq[0]).length
                                    if len(sample)<20:sample.append([list(q) for q in uniq])
                            row['section']={'segments':count,'length':length,'coplanar_triangles_skipped':coplanar,'sample_segments':sample}
                finally:e.to_mesh_clear()
            elif o.type=='ARMATURE':
                row['bones']=[{'name':b.name,'parent':b.parent.name if b.parent else None,'head_world':list(e.matrix_world@b.head),'tail_world':list(e.matrix_world@b.tail)} for b in e.pose.bones]
            rows.append(row)
        all_frames.append({'frame':frame,'objects':rows,'rays':hits})
    materials={}
    for row in all_frames[0]['objects']:
        for name in row['materials']:
            if not name or name in materials:continue
            m=bpy.data.materials.get(name);nodes=[];links=[]
            if m and m.use_nodes:
                for n in m.node_tree.nodes:
                    item={'id':n.name,'type':n.bl_idname}
                    if n.type=='BSDF_PRINCIPLED':
                        vals={}
                        for k in ('Base Color','Metallic','Roughness','IOR','Coat Weight','Transmission Weight'):
                            if k in n.inputs:
                                v=n.inputs[k].default_value;vals[k]={'default':list(v) if hasattr(v,'__len__') else float(v),'linked':n.inputs[k].is_linked}
                        item['parameters']=vals
                    nodes.append(item)
                links=[{'from':[l.from_node.name,l.from_socket.name],'to':[l.to_node.name,l.to_socket.name]} for l in m.node_tree.links]
            materials[name]={'nodes':nodes,'links':links}
    req(sha(p)==before,'saved file changed')
    return {'pass':True,'asset_sha256':before,'collection':coll.name,'object_count':len(selected),'frames':all_frames,'materials':materials,'scope':'evaluated mesh/pose data; rays restricted to selected collection/objects; sections may double-count edges on slicing plane, no inferred function, curvature estimate is dihedral only'}
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();spec=json.loads(p.read_text(encoding='utf-8-sig'));out=path(p.parent,spec['output']);req(not out.exists(),'refuse overwrite')
    r=inspect(spec)
    with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
    print(json.dumps({'pass':r['pass'],'objects':r['object_count'],'frames':len(r['frames']),'materials':len(r['materials']),'asset_sha256':r['asset_sha256']}))
