"""Blender headless worker: trusted JSON, no AI, no destructive live edits.
Run blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P this.py -- job.json
"""
import bpy,bmesh,math,json,sys,pathlib
from mathutils import Vector
from mathutils.bvhtree import BVHTree

def req(ok,msg):
    if not ok:raise ValueError(msg)
def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene
def import_mesh(path,name):
    ext=path.suffix.lower()
    if ext==".stl":bpy.ops.wm.stl_import(filepath=str(path))
    elif ext==".obj":bpy.ops.wm.obj_import(filepath=str(path))
    elif ext==".ply":bpy.ops.wm.ply_import(filepath=str(path))
    elif ext in (".glb",".gltf"):bpy.ops.import_scene.gltf(filepath=str(path))
    else:raise ValueError("supported formats STL OBJ PLY glTF")
    obs=[x for x in bpy.context.selected_objects if x.type=="MESH"];req(len(obs)==1,"single mesh input expected")
    ob=obs[0];ob.name=name;return ob
def material(name,spec):
    m=bpy.data.materials.new(name);m.use_nodes=True
    p=next(n for n in m.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    color=spec.get("base_color",[.35,.42,.5,1]);req(len(color)==4 and all(0<=v<=1 for v in color),"linear RGBA")
    p.inputs["Base Color"].default_value=color;m.diffuse_color=color
    for field,key in [("Metallic","metallic"),("Roughness","roughness"),("Coat Weight","coat"),("Transmission Weight","transmission")]:
        value=float(spec.get(key,.45 if key=="roughness" else 0));req(0<=value<=1,key);p.inputs[field].default_value=value
    if spec.get("micro_bump",0)>0:
        t=m.node_tree;n=t.nodes.new("ShaderNodeTexNoise");n.inputs["Scale"].default_value=spec.get("noise_scale",120)
        bump=t.nodes.new("ShaderNodeBump");bump.inputs["Distance"].default_value=spec["micro_bump"];bump.inputs["Strength"].default_value=.2
        t.links.new(n.outputs["Fac"],bump.inputs["Height"]);t.links.new(bump.outputs["Normal"],p.inputs["Normal"])
    return m
def rig(ob,bones):
    req(bones and len(bones)<=128,"explicit skeleton required")
    req(all(x.get("parent") is None or x["parent"] in [b["name"] for b in bones[:i]] for i,x in enumerate(bones)),"parents must precede children")
    req(len({x["name"] for x in bones})==len(bones),"duplicate bone")
    bpy.ops.object.select_all(action="DESELECT")
    data=bpy.data.armatures.new(ob.name+" Skeleton");arm=bpy.data.objects.new(ob.name+" Rig",data);bpy.context.scene.collection.objects.link(arm)
    arm.matrix_world=ob.matrix_world.copy();bpy.context.view_layer.objects.active=arm;arm.select_set(True);bpy.ops.object.mode_set(mode="EDIT")
    for b in bones:
        e=data.edit_bones.new(b["name"]);e.head=b["head"];e.tail=b["tail"];req((e.tail-e.head).length>1e-6,"zero bone")
        if b.get("parent"):e.parent=data.edit_bones[b["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    # Distance weights are an explicit starting point, not production skinning acceptance.
    groups=[ob.vertex_groups.new(name=b["name"]) for b in bones]
    def dist(q,b):
        a=Vector(b["head"]);d=Vector(b["tail"])-a;t=max(0,min(1,(q-a).dot(d)/d.length_squared));return (q-a-d*t).length
    for v in ob.data.vertices:
        d=[(dist(v.co,b),i) for i,b in enumerate(bones)];d.sort();d=d[:min(4,len(d))]
        weights=[1/max(x,1e-4)**3 for x,i in d];total=sum(weights)
        for (_,i),w in zip(d,weights):groups[i].add([v.index],w/total,"REPLACE")
    mod=ob.modifiers.new("Skeleton deformation","ARMATURE");mod.object=arm
    return arm
def animate(arm,clips):
    actions=[]
    for clip in clips:
        req(clip["keys"],"empty animation")
        ad=arm.animation_data_create();ad.action=None
        for pb in arm.pose.bones:pb.rotation_mode="XYZ";pb.rotation_euler=(0,0,0);pb.location=(0,0,0)
        for k in clip["keys"]:
            pb=arm.pose.bones[k["bone"]];f=int(k["frame"]);req(f>=1,"frame")
            pb.rotation_euler=[math.radians(x) for x in k.get("rotation_deg",[0,0,0])]
            pb.location=k.get("location",[0,0,0])
            pb.keyframe_insert(data_path="rotation_euler",frame=f);pb.keyframe_insert(data_path="location",frame=f)
        act=ad.action;act.name=clip["name"];act.use_fake_user=True;actions.append(act)
    if actions:arm.animation_data.action=actions[0]
    return actions
def mesh_report(ob,dg,closed=True):
    e=ob.evaluated_get(dg);m=e.to_mesh()
    try:
        m.calc_loop_triangles();bm=bmesh.new();bm.from_mesh(m)
        try:r={"triangles":len(m.loop_triangles),"nonmanifold":sum(not x.is_manifold for x in bm.edges),"degenerate":sum(f.calc_area()<=1e-12 for f in bm.faces),"missing_material":sum(f.material_index>=len(m.materials) or not m.materials[f.material_index] for f in m.polygons),"nonfinite":sum(not all(math.isfinite(c) for c in v.co) for v in bm.verts)}
        finally:bm.free()
        r["pass"]=r["triangles"]>0 and not(r["degenerate"] or r["missing_material"] or r["nonfinite"]) and (not closed or not r["nonmanifold"])
        return r
    finally:e.to_mesh_clear()
def tree(ob,dg):
    e=ob.evaluated_get(dg);m=e.to_mesh()
    try:
        m.calc_loop_triangles()
        return BVHTree.FromPolygons([e.matrix_world@v.co for v in m.vertices],[tuple(f.vertices) for f in m.loop_triangles],all_triangles=True)
    finally:e.to_mesh_clear()
def audit(scene,obs,frames,pairs,closed=True):
    req(frames and len(frames)<=2000,"frame budget")
    req(all(p[0] in obs and p[1] in obs and p[0]!=p[1] for p in pairs),"invalid forbidden pair")
    bad=[];collisions=[];counts={}
    for f in frames:
        scene.frame_set(f);dg=bpy.context.evaluated_depsgraph_get()
        for name,ob in obs.items():
            r=mesh_report(ob,dg,closed);counts[name]=r
            if not r["pass"]:bad.append({"frame":f,"object":name,**r})
        trees={}
        for a,b in pairs:
            for k in (a,b):
                if k not in trees:trees[k]=tree(obs[k],dg)
            n=len(trees[a].overlap(trees[b]))
            if n:collisions.append({"frame":f,"pair":[a,b],"triangle_pair_hits":n})
    return {"pass":not bad and not collisions,"frames":len(frames),"objects":counts,"mesh_errors":bad,"collision_hits":collisions,"collision_pair_coverage":len(pairs),"collision_method":"evaluated triangle BVH; containment and unlisted pairs not checked"}
def bounds(obs):
    pts=[o.matrix_world@Vector(c) for o in obs for c in o.bound_box];req(pts,"empty bounds")
    lo=Vector([min(p[i] for p in pts) for i in range(3)]);hi=Vector([max(p[i] for p in pts) for i in range(3)]);return lo,hi
def lookdev(scene,obs,root,angles,resolution,samples):
    lo,hi=bounds(obs);center=(lo+hi)/2;r=(hi-lo).length/2;req(r>0,"empty bounds")
    scene.world=bpy.data.worlds.new("ARK neutral world");scene.world.use_nodes=True
    bg=next(n for n in scene.world.node_tree.nodes if n.type=="BACKGROUND");bg.inputs[0].default_value=(.18,.18,.18,1);bg.inputs[1].default_value=.4
    for i,(v,power,size) in enumerate([((3,-4,5),950,4),((-4,-1,3),550,5),((1,4,4),1200,3)]):
        d=bpy.data.lights.new("Softbox"+str(i),"AREA");d.energy=power*r*r;d.shape="RECTANGLE";d.size=size*r;d.size_y=size*r*.45
        o=bpy.data.objects.new(d.name,d);scene.collection.objects.link(o);o.location=center+Vector(v)*r;o.rotation_euler=(center-o.location).to_track_quat("-Z","Y").to_euler()
    d=bpy.data.cameras.new("ARK calibrated orbit");d.type="ORTHO";d.ortho_scale=2.35*r
    cam=bpy.data.objects.new(d.name,d);scene.collection.objects.link(cam);scene.camera=cam
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=samples;scene.cycles.use_denoising=True
    scene.render.resolution_x=resolution;scene.render.resolution_y=resolution;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_mode="RGBA";scene.render.film_transparent=True
    paths=[]
    for i,deg in enumerate(angles):
        theta=math.radians(deg);cam.location=center+Vector((math.sin(theta),-math.cos(theta),.6 if i%2==0 else .3))*r*4;cam.rotation_euler=(center-cam.location).to_track_quat("-Z","Y").to_euler()
        p=root/("view_%02d.png"%i);req(not p.exists(),"render exists");scene.render.filepath=str(p);bpy.ops.render.render(write_still=True);paths.append(str(p))
    return paths
def main(jobfile):
    root=jobfile.parent.resolve();job=json.loads(jobfile.read_text(encoding="utf-8-sig"))
    def path(n):
        p=(root/n).resolve();req(p.is_relative_to(root),"path outside project");return p
    out=path(job["output"]);report=path(job["report"]);req(not out.exists() and not report.exists(),"refuse overwrite")
    s=setup();obs={};arms={};acts={}
    for part in job["parts"]:
        n=part["name"];req(n not in obs,"duplicate part")
        o=import_mesh(path(part["mesh"]),n);o.location=part.get("location",[0,0,0]);o.data.materials.clear();o.data.materials.append(material(n+" Material",part.get("material",{})))
        for poly in o.data.polygons:poly.use_smooth=part.get("smooth",True)
        obs[n]=o
        if part.get("bones"):
            arm=rig(o,part["bones"]);arms[n]=arm;acts[n]=animate(arm,part.get("clips",[]))
    s.render.fps=int(job.get("fps",30));s.frame_start=1;s.frame_end=int(job.get("frame_end",1))
    req(1<=s.frame_end<=2000,"frame budget")
    frame_list=list(range(1,s.frame_end+1))
    audit_result=audit(s,obs,frame_list,job.get("forbidden_pairs",[]),job.get("closed",True))
    # Check every authored action independently, not only the first active action.
    clip_reports=[]
    for name,actions in acts.items():
        arm=arms[name]
        for action in actions:
            arm.animation_data.action=action
            for pb in arm.pose.bones:pb.rotation_euler=(0,0,0);pb.location=(0,0,0)
            a,b=map(int,action.frame_range);req(b-a<2000,"clip frame budget")
            positions=[]
            for f in range(a,b+1):
                s.frame_set(f);positions.append([(arm.matrix_world@pb.tail).to_tuple() for pb in arm.pose.bones])
            ar=audit(s,obs,list(range(a,b+1)),job.get("forbidden_pairs",[]),job.get("closed",True))
            clip_reports.append({"clip":action.name,"frame_range":[a,b],"pass":ar["pass"],"audit":ar,"joint_positions":positions})
        if actions:arm.animation_data.action=actions[0]
    s.frame_set(1);bpy.context.view_layer.update()
    required=job["required_parts"];missing=sorted(set(required)-set(obs));req(required,"required parts cannot be empty")
    lo,hi=bounds(list(obs.values()))
    # Optional actual renders; no inferred visual approval.
    renders=lookdev(s,list(obs.values()),root,job.get("angles",[0,45,90,135,180,225,270,315]),int(job.get("resolution",384)),int(job.get("samples",8))) if job.get("render",True) else []
    technical=audit_result["pass"] and not missing and all(x["pass"] for x in clip_reports)
    r={"ok":True,"pass":technical,"errors":(["mesh or collision failures"] if not audit_result["pass"] else [])+missing+["clip "+x["clip"] for x in clip_reports if not x["pass"]],"warnings":[],"technical_only":True,"visual_review":"pending","reference_fidelity":"unmeasured","asset_final_accepted":False,"audit":audit_result,"clips":clip_reports,"parts":list(obs),"missing":missing,"dimensions":list(hi-lo),"renders":renders}
    report.write_text(json.dumps(r,indent=2,allow_nan=False),encoding="utf8")
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print("ARK_TECHNICAL",json.dumps({"pass":technical,"parts":len(obs),"clips":len(clip_reports),"frames":len(frame_list),"renders":len(renders),"final_accepted":False}),flush=True)
    req(technical,"technical QA failed")
if __name__=="__main__":
    main(pathlib.Path(sys.argv[sys.argv.index("--")+1]).resolve())
