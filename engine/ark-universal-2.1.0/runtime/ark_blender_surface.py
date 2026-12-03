"""Import authored meshes, optional QuadriFlow, layered materials, UV, render and inspect."""
import bpy,bmesh,sys,json,math,hashlib
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def new(n,suffix):
 p=safe(n)
 if p.exists() or p.suffix.lower()!=suffix:raise ValueError('new '+suffix+' required')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=new(j['output'],'.blend');rep=new(j['report'],'.json')
views=j['views'];outputs=[new(v['file'],'.png') for v in views]
if not 1<=len(views)<=12 or len(set(outputs))!=len(outputs) or len({v['id'] for v in views})!=len(views):raise ValueError('view budget')
bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene;s.unit_settings.system='METRIC'
asset_collection=bpy.data.collections.new('ARK20_ASSETS');s.collection.children.link(asset_collection)
def select(o):
 bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
def materials(name,kind):
 presets={'bone':((.38,.25,.14),(.78,.64,.43),.42,0,.005,65),'leather':((.008,.006,.005),(.064,.044,.03),.48,.0,.002,130),'metal':((.05,.055,.065),(.33,.32,.3),.28,.82,.001,85),'rubber':((.006,.006,.006),(.045,.043,.04),.82,0,.002,85),'clay':((.15,.10,.085),(.52,.34,.22),.52,0,.002,50)}
 if kind not in presets:raise ValueError('material preset')
 lo,hi,rough,metal,depth,grain=presets[kind]
 m=bpy.data.materials.new(name);m.diffuse_color=(*hi,1);m.use_nodes=True;n=m.node_tree.nodes;L=m.node_tree.links;b=next(x for x in n if x.type=='BSDF_PRINCIPLED')
 coord=n.new('ShaderNodeTexCoord');coord.label='Object scale in metres'
 broad=n.new('ShaderNodeTexNoise');broad.inputs['Scale'].default_value=6;broad.inputs['Detail'].default_value=4
 fine=n.new('ShaderNodeTexNoise');fine.inputs['Scale'].default_value=grain;fine.inputs['Detail'].default_value=3;fine.inputs['Roughness'].default_value=.75
 for tex in [broad,fine]:L.new(coord.outputs['Object'],tex.inputs['Vector'])
 ramp=n.new('ShaderNodeValToRGB');ramp.color_ramp.elements[0].position=.22;ramp.color_ramp.elements[0].color=(*lo,1);ramp.color_ramp.elements[1].position=.78;ramp.color_ramp.elements[1].color=(*hi,1)
 L.new(broad.outputs['Fac'],ramp.inputs['Fac']);L.new(ramp.outputs['Color'],b.inputs['Base Color'])
 rr=n.new('ShaderNodeMapRange');rr.inputs['To Min'].default_value=max(.03,rough-.14);rr.inputs['To Max'].default_value=min(.98,rough+.14)
 L.new(fine.outputs['Fac'],rr.inputs['Value']);L.new(rr.outputs['Result'],b.inputs['Roughness'])
 bump=n.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.40;bump.inputs['Distance'].default_value=depth
 L.new(fine.outputs['Fac'],bump.inputs['Height']);L.new(bump.outputs['Normal'],b.inputs['Normal']);b.inputs['Metallic'].default_value=metal
 if kind=='leather':b.inputs['Coat Weight'].default_value=.16;b.inputs['Coat Roughness'].default_value=.45
 return m
def topology(o):
 bm=bmesh.new();bm.from_mesh(o.data);m=o.data;m.calc_loop_triangles()
 r={'vertices':len(m.vertices),'faces':len(m.polygons),'triangles':len(m.loop_triangles),'quads':sum(len(p.vertices)==4 for p in m.polygons),'boundary_edges':sum(e.is_boundary for e in bm.edges),'nonmanifold_edges':sum(not e.is_manifold for e in bm.edges),'degenerate_faces':sum(f.calc_area()<1e-12 for f in bm.faces),'uv_layers':len(m.uv_layers),'bounds_m':[float(x) for x in o.dimensions]}
 bm.free();return r
def deviation(source,target):
 from mathutils.bvhtree import BVHTree
 def tree(ob):
  vs=[ob.matrix_world@v.co for v in ob.data.vertices];ps=[tuple(p.vertices) for p in ob.data.polygons]
  return vs,BVHTree.FromPolygons(vs,ps,all_triangles=False)
 a,ta=tree(source);b,tb=tree(target)
 def errs(v,t):
  return [t.find_nearest(x)[3] for x in v[::max(1,len(v)//2500)]]
 es=sorted(errs(a,tb)+errs(b,ta));return {'p95_m':float(es[int(.95*(len(es)-1))]),'max_m':float(max(es)),'samples':len(es)}
assets=[];rows=[]
if not 1<=len(j['assets'])<=16 or len({a['name'] for a in j['assets']})!=len(j['assets']):raise ValueError('assets')
for a in j['assets']:
 src=safe(a['mesh']);before=set(bpy.data.objects)
 if src.suffix.lower()=='.ply':bpy.ops.wm.ply_import(filepath=str(src))
 elif src.suffix.lower()=='.obj':bpy.ops.wm.obj_import(filepath=str(src),forward_axis='NEGATIVE_Y',up_axis='Z')
 else:raise ValueError('mesh format')
 obs=[o for o in bpy.data.objects if o not in before and o.type=='MESH']
 if len(obs)!=1:raise ValueError('single mesh required')
 o=obs[0];o.name=a['name'];asset_collection.objects.link(o)
 for cc in list(o.users_collection):
  if cc!=asset_collection:cc.objects.unlink(o)
 o.location=a.get('location',[0,0,0]);select(o)
 bpy.ops.object.transform_apply(location=False,rotation=True,scale=True)
 orig=topology(o);ret=None
 if a.get('quad_target'):
  count=int(a['quad_target'])
  if not 100<=count<=20000:raise ValueError('quad target budget')
  backup=o.copy();backup.data=o.data.copy();s.collection.objects.link(backup);backup.name=o.name+' source check'
  # Repair tiny marching-cubes edges on the working copy before retopology.
  bm=bmesh.new();bm.from_mesh(o.data)
  bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=0.000012)
  bmesh.ops.dissolve_degenerate(bm,edges=list(bm.edges),dist=0.000012)
  bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
  bm.to_mesh(o.data);bm.free();o.data.update()
  preclean=topology(o)
  select(o);r=bpy.ops.object.quadriflow_remesh(use_mesh_symmetry=False,use_preserve_sharp=False,use_preserve_boundary=False,target_faces=count)
  attempts=[{'method':'clean_then_quadriflow','operator':list(r)}]
  if 'FINISHED' not in r:
   # Restore original topology before decimation; evaluate against the untouched source.
   o.data=backup.data.copy();select(o)
   md=o.modifiers.new('Retopo preconditioning','DECIMATE');md.ratio=.20
   bpy.ops.object.modifier_apply(modifier=md.name)
   bm=bmesh.new();bm.from_mesh(o.data);bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=.00002);bmesh.ops.dissolve_degenerate(bm,edges=list(bm.edges),dist=.00002);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(o.data);bm.free();o.data.update()
   r=bpy.ops.object.quadriflow_remesh(use_mesh_symmetry=False,use_preserve_sharp=False,use_preserve_boundary=False,target_faces=count)
   attempts.append({'method':'decimate_then_quadriflow','operator':list(r)})
  if 'FINISHED' not in r:
   o.data=backup.data.copy()
   # Voxel reconstruction is an explicit fallback for pathological imported triangulations.
   select(o);o.data.remesh_voxel_size=float(a.get('fallback_voxel_m',.007))
   o.data.remesh_voxel_adaptivity=0
   vr=bpy.ops.object.voxel_remesh()
   bm=bmesh.new();bm.from_mesh(o.data);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(o.data);bm.free()
   select(o);r=bpy.ops.object.quadriflow_remesh(use_mesh_symmetry=False,use_preserve_sharp=False,use_preserve_boundary=False,target_faces=count)
   attempts.append({'method':'voxel_then_quadriflow','voxel_operator':list(vr),'operator':list(r)})
  bpy.context.view_layer.update()
  ret={'operator':list(r),'deviation':deviation(backup,o),'before':orig,'after_preclean':preclean,'attempts':attempts}
  bpy.data.objects.remove(backup,do_unlink=True)
 select(o);bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(angle_limit=math.radians(66),island_margin=.02);bpy.ops.object.mode_set(mode='OBJECT')
 o.data.materials.clear();o.data.materials.append(materials(a['name']+' layered',a.get('material','clay')))
 for f in o.data.polygons:f.use_smooth=True
 q=topology(o);ok=q['nonmanifold_edges']==0 and q['degenerate_faces']==0 and q['uv_layers']>=1
 if ret:
  ok=ok and 'FINISHED' in ret['operator'] and q['quads']/max(1,q['faces'])>.90 and .5*a['quad_target']<=q['faces']<=1.5*a['quad_target'] and ret['deviation']['p95_m']<=a.get('max_p95_m',.01)
 rows.append({'name':o.name,'pass':bool(ok),'source_sha256':sha(src),'topology':q,'retopo':ret,'material_nodes':len(o.data.materials[0].node_tree.nodes)})
 assets.append(o)
# studio renderer, no hidden ground interfering with silhouettes
world=bpy.data.worlds.new('Neutral studio');world.use_nodes=True;s.world=world;world.node_tree.nodes.get('Background').inputs[0].default_value=(.12,.15,.20,1);world.node_tree.nodes.get('Background').inputs[1].default_value=.35
def area(n,loc,power,col,size):
 d=bpy.data.lights.new(n,'AREA');d.energy=power;d.color=col;d.shape='DISK';d.size=size;o=bpy.data.objects.new(n,d);s.collection.objects.link(o);o.location=loc;o.rotation_euler=(Vector(j.get('aim',[0,0,.7]))-o.location).to_track_quat('-Z','Y').to_euler()
area('Key',(3,-4,5),650,(1,.82,.66),3);area('Fill',(-3,-1,3),300,(.62,.75,1),3);area('Rim',(0,4,4),650,(1,.5,.25),2)
camd=bpy.data.cameras.new('Review camera');cam=bpy.data.objects.new('Review camera',camd);s.collection.objects.link(cam);s.camera=cam;camd.type='ORTHO'
s.render.engine='CYCLES';s.cycles.samples=min(48,max(4,int(j.get('samples',12))));s.cycles.use_denoising=True
s.render.resolution_x=s.render.resolution_y=min(1200,max(256,int(j.get('resolution',512))));s.render.resolution_percentage=100;s.render.image_settings.file_format='PNG'
def configure(v):
 cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();camd.ortho_scale=v['ortho_scale'];s.render.film_transparent=bool(v.get('transparent',False))
configure(views[0]);bpy.ops.wm.save_as_mainfile(filepath=str(out));assetsha=sha(out)
rendered=[]
for v,p in zip(views,outputs):
 configure(v);s.render.filepath=str(p);bpy.ops.render.render(write_still=True)
 rendered.append({'id':v['id'],'file':v['file'],'sha256':sha(p),'asset_sha256':assetsha})
r={'pass':all(x['pass'] for x in rows),'source_sha256':assetsha,'asset':j['output'],'meshes':rows,'views':rendered,'scope':'mesh/manifold, sampled bidirectional deviation, QuadriFlow quads and material renders; no UV overlap or deformation guarantee'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not r['pass']:sys.exit(1)
