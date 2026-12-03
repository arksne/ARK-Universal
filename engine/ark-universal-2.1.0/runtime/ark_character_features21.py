"""Build authored anatomical feature meshes as a new scene; optional scoped fixture renders."""
import bpy,bmesh,sys,json,math,hashlib
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_character21 import tooth_mesh,joint_fold_mesh,orbital_patch,anatomical_loft,dental_arch,safe,digest
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
out=safe(root,j['output']);rep=safe(root,j['report'])
if out.exists() or rep.exists():raise ValueError('new output required')
bpy.ops.wm.read_factory_settings(use_empty=True);S=bpy.context.scene
def material(name,color):
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True;p=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.67;return m
bone=material('Anatomical bone',(.52,.44,.34));enamel=material('Dental enamel',(.67,.58,.45));leather=material('Leather geometry clay',(.18,.16,.14))
rows=[]
def create(spec,v,f,m,extra):
 d=bpy.data.meshes.new(spec['name']);d.from_pydata(v,[],f);d.update()
 bm=bmesh.new();bm.from_mesh(d);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
 boundary=sum(e.is_boundary for e in bm.edges);nonmanifold=sum(not e.is_manifold and not e.is_boundary for e in bm.edges);degenerate=sum(f.calc_area()<1e-12 for f in bm.faces);bm.to_mesh(d);bm.free()
 o=bpy.data.objects.new(spec['name'],d);S.collection.objects.link(o);d.materials.append(m);o.location=spec.get('location',[0,0,0]);o.rotation_euler=spec.get('rotation',[0,0,0])
 for p in d.polygons:p.use_smooth=True
 o['ARK_FEATURE']=spec['feature'];o['ARK_METHOD']=spec['kind'];o['ARK_GEOMETRY']=True
 bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
 bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(angle_limit=1.2,island_margin=.01);bpy.ops.object.mode_set(mode='OBJECT')
 d.calc_loop_triangles();rows.append({'name':o.name,'feature':spec['feature'],'kind':spec['kind'],'vertices':len(d.vertices),'triangles':len(d.loop_triangles),'boundary_edges':boundary,'nonmanifold':nonmanifold,'degenerate':degenerate,'pass':nonmanifold==0 and degenerate==0 and (boundary==0 or spec['kind']=='orbital_patch'),'uv_layers':list(d.uv_layers.keys()),**extra})
 return o
if not 1<=len(j['features'])<=80:raise ValueError('feature budget')
for spec in j['features']:
 p=spec['parameters'];kind=spec['kind']
 if kind=='tooth':
  v,f=tooth_mesh(**p);create(spec,v,f,enamel,{'tooth_class':p['kind']})
 elif kind=='dental_arch':
  offset=Vector(spec.get('location',[0,0,0]))
  for t in dental_arch(**p):
   ts={**spec,'name':spec['name']+' | '+t['name'],'feature':t['feature'],'location':list(offset+Vector(t['location'])),'rotation':t['rotation'],'kind':'tooth'};create(ts,t['vertices'],t['faces'],enamel,{'tooth_class':t['tooth_class'],'arch':spec['name']})
 elif kind=='joint_fold':
  v,f,meta=joint_fold_mesh(**p);create(spec,v,f,leather,meta)
 elif kind=='orbital_patch':
  v,f=orbital_patch(**p);create(spec,v,f,bone,{'depth_m':p['depth']})
 elif kind=='anatomical_loft':
  v,f=anatomical_loft(**p);create(spec,v,f,bone,{'sections':len(p['sections'])})
 else:raise ValueError('unsupported feature')
if sum(x['triangles'] for x in rows)>j.get('triangle_budget',220000):raise ValueError('triangle budget')
S['ARK_CHARACTER_SCOPE']='Authored geometry feature library; no likeness or complete asset claim'
S.render.engine='CYCLES';S.cycles.device='CPU';S.cycles.samples=12;S.cycles.use_denoising=True;S.render.threads_mode='FIXED';S.render.threads=8
world=bpy.data.worlds.new('Neutral studio');world.use_nodes=True;nt=world.node_tree;bg=next((n for n in nt.nodes if n.type=='BACKGROUND'),None) or nt.nodes.new('ShaderNodeBackground');wo=next((n for n in nt.nodes if n.type=='OUTPUT_WORLD'),None) or nt.nodes.new('ShaderNodeOutputWorld');nt.links.new(bg.outputs[0],wo.inputs['Surface']);bg.inputs[0].default_value=(.11,.13,.16,1);bg.inputs[1].default_value=.4;S.world=world
def light(name,position,target,power,size):
 d=bpy.data.lights.new(name,'AREA');d.energy=power;d.shape='DISK';d.size=size;o=bpy.data.objects.new(name,d);S.collection.objects.link(o);o.location=position;o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
# fixtures use object-scale studio
light('Key',(.35,-.55,.65),(0,0,0),35,.35);light('Rim',(-.35,.25,.45),(0,0,0),22,.3);light('Fill',(-.35,-.5,.1),(0,0,0),12,.45)
d=bpy.data.cameras.new('Feature review camera');cam=bpy.data.objects.new('Feature review camera',d);S.collection.objects.link(cam);S.camera=cam;d.type='ORTHO'
S.render.resolution_x=S.render.resolution_y=512;S.render.resolution_percentage=100;S.render.image_settings.file_format='PNG'
def setcam(v):
 cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.ortho_scale=v['scale']
views=j.get('views',[])
if views:setcam(views[0])
bpy.ops.wm.save_as_mainfile(filepath=str(out))
render=[]
for v in views:
 p=safe(root,v['file'])
 if p.exists():raise ValueError('new render required')
 setcam(v);S.render.filepath=str(p);bpy.ops.render.render(write_still=True);render.append({'id':v['id'],'file':v['file'],'sha256':digest(p)})
report={'pass':bool(rows) and all(x['pass'] for x in rows),'source_sha256':digest(out),'output':j['output'],'objects':rows,'triangles':sum(x['triangles'] for x in rows),'renders':render,'scope':'actual editable feature meshes; authored anatomical parameters, not completed skull/jacket or automatic reference matching'}
with rep.open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
print(report,flush=True)
if not report['pass']:sys.exit(1)
