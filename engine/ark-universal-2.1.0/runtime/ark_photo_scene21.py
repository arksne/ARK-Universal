"""Build editable photo-fit scene on existing topology/UV with estimated skeletal weights.
Keep original template unchanged as hidden reference. Separate face surface asset."""
import bpy,sys,json,hashlib,math,time
from pathlib import Path
from mathutils import Vector
import numpy as np
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('outside job')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=safe(j['output']);rep=safe(j['report'])
if out.exists() or rep.exists():raise ValueError('new output')
bpy.ops.wm.read_factory_settings(use_empty=True);S=bpy.context.scene
kind=j['kind'];rows={}
if kind=='body':
 fit=safe(j['fit_data']);r=json.loads(fit.read_text(encoding='utf8'));v=np.asarray(r['vertices'],float);source=np.asarray(r['source_vertices'],float);W=np.asarray(r['weights'],float);bones=r['bones']
 library=Path(__file__).resolve().parents[1]/'templates/blender-studio/human-base-meshes-bundle-v1.4.1/human_base_meshes_bundle.blend'
 name=j.get('template','GEO-body_male_realistic')
 if name not in ['GEO-body_male_realistic','GEO-body_female_realistic','GEO-body_male_stylized','GEO-body_female_stylized']:raise ValueError('approved template')
 with bpy.data.libraries.load(str(library),link=False) as (a,b):b.objects=[name]
 o=b.objects[0];S.collection.objects.link(o);o.location=(0,0,0);o.rotation_euler=(0,0,0);o.scale=(1,1,1)
 m=o.data
 if len(m.vertices)!=len(v) or not np.allclose(np.asarray([tuple(x.co) for x in m.vertices]),source,atol=1e-7) or [list(x.vertices) for x in m.polygons]!=r['faces']:raise ValueError('template geometry mismatch')
 def sig(m):
  return hashlib.sha256(repr(([(tuple(f.vertices),f.material_index) for f in m.polygons],[(u.name,[tuple(x.uv) for x in u.data]) for u in m.uv_layers])).encode()).hexdigest()
 before=sig(m)
 ref=o;ref.name='Original anatomical template';ref.hide_render=True;ref.hide_set(True)
 o=ref.copy();o.data=ref.data.copy();S.collection.objects.link(o);o.name='Photo fitted anatomical mesh';o.hide_render=False;o.hide_set(False)
 # Multires displacement from the original template would no longer be valid under severe pose change.
 for mod in list(o.modifiers):o.modifiers.remove(mod)
 o.data.vertices.foreach_set('co',v.ravel());o.data.update()
 if sig(o.data)!=before:raise ValueError('UV/topology changed')
 # Separate armature rest pose defined by estimated skeletal joints; normalized approximate weights.
 A=bpy.data.armatures.new('Estimated photo skeleton');rig=bpy.data.objects.new('ARK photo anatomy rig',A);S.collection.objects.link(rig)
 bpy.context.view_layer.objects.active=rig;rig.select_set(True);bpy.ops.object.mode_set(mode='EDIT')
 parent={'neck':'pelvis','head':'neck','clavicle.L':'pelvis','clavicle.R':'pelvis','hip.L':'pelvis','hip.R':'pelvis','upper_arm.L':'clavicle.L','upper_arm.R':'clavicle.R','forearm.L':'upper_arm.L','forearm.R':'upper_arm.R','hand.L':'forearm.L','hand.R':'forearm.R','thigh.L':'hip.L','thigh.R':'hip.R','shin.L':'thigh.L','shin.R':'thigh.R','foot.L':'shin.L','foot.R':'shin.R'}
 for q in bones:
  b=A.edit_bones.new(q['name']);b.head=q['head'];b.tail=q['tail']
  if b.length<.005:raise ValueError('degenerate')
  if q['name'] in parent:b.parent=A.edit_bones[parent[q['name']]]
 bpy.ops.object.mode_set(mode='OBJECT');rig.show_in_front=True;rig.hide_render=True
 for vg in list(o.vertex_groups):o.vertex_groups.remove(vg)
 # Limit to four weights, renormalize. Retain full weight field in JSON for review.
 idx=np.argsort(W,axis=1)[:,-4:];weights=np.zeros_like(W);np.put_along_axis(weights,idx,np.take_along_axis(W,idx,axis=1),axis=1);weights/=weights.sum(axis=1,keepdims=True)
 for k,q in enumerate(bones):
  g=o.vertex_groups.new(name=q['name'])
  for i in np.flatnonzero(weights[:,k]>0):g.add([int(i)],float(weights[i,k]),'REPLACE')
 o.parent=rig;md=o.modifiers.new('Estimated anatomical skinning','ARMATURE');md.object=rig;md.use_deform_preserve_volume=True
 # Small motion test only, not arbitrary-pose acceptance.
 def evalverts():
  bpy.context.view_layer.update();dg=bpy.context.evaluated_depsgraph_get();ev=o.evaluated_get(dg);m=ev.to_mesh();a=np.array([tuple(x.co) for x in m.vertices]);ev.to_mesh_clear();return a
 base=evalverts();b=rig.pose.bones['forearm.L'];b.rotation_mode='XYZ';b.rotation_euler.x=.15;test=evalverts();b.rotation_euler.x=0.;bpy.context.view_layer.update()
 e=np.array([tuple(x.vertices) for x in o.data.edges]);length=np.linalg.norm(base[e[:,0]]-base[e[:,1]],axis=1);good=length>1e-7;ratio=np.linalg.norm(test[e[:,0]]-test[e[:,1]],axis=1)[good]/length[good]
 rows={'template_preserved':True,'uv_layers':list(o.data.uv_layers.keys()),'vertices':len(v),'faces':len(o.data.polygons),'quads':sum(len(x.vertices)==4 for x in o.data.polygons),'bones':len(bones),'max_weight_sum_error':float(max(abs(sum(g.weight for g in x.groups)-1) for x in o.data.vertices)),'rest_error_m':float(np.linalg.norm(base-v,axis=1).max()),'test_displacement_m':float(np.linalg.norm(test-base,axis=1).max()),'test_edge_ratio_p01_p99':[float(np.percentile(ratio,1)),float(np.percentile(ratio,99))],'fit_data_sha256':sha(fit)}
elif kind=='head':
 import bmesh
 fit=safe(j['fit_data']);r=json.loads(fit.read_text(encoding='utf8'))
 library=Path(__file__).resolve().parents[1]/'templates/blender-studio/human-base-meshes-bundle-v1.4.1/human_base_meshes_bundle.blend'
 with bpy.data.libraries.load(str(library),link=False) as (a,b):b.objects=['GEO-body_male_realistic']
 o=b.objects[0];S.collection.objects.link(o);o.location=(0,0,0);o.rotation_euler=(0,0,0);o.scale=(1,1,1)
 for mod in list(o.modifiers):o.modifiers.remove(mod)
 m=o.data;ids=r['vertex_ids'];keep=set(ids);coords=dict(zip(ids,r['vertices']))
 if not np.allclose(np.array([tuple(m.vertices[i].co) for i in ids]),r['source_vertices'],atol=1e-7):raise ValueError('head template mismatch')
 old_uv=list(m.uv_layers.keys());bm=bmesh.new();bm.from_mesh(m);bm.verts.ensure_lookup_table()
 for vert in bm.verts:
  if vert.index in keep:vert.co=coords[vert.index]
 bmesh.ops.delete(bm,geom=[v for v in bm.verts if v.index not in keep],context='VERTS')
 bm.normal_update();bm.to_mesh(m);bm.free();m.update();o.name='Photo sculpted template head'
 if len(m.vertices)!=len(ids) or len(m.polygons)!=len(r['faces']) or list(m.uv_layers.keys())!=old_uv:raise ValueError('head topology mismatch')
 rows={'vertices':len(m.vertices),'faces':len(m.polygons),'quads':sum(len(f.vertices)==4 for f in m.polygons),'uv_layers':old_uv,'fit_data_sha256':sha(fit),'source_template_preserved_on_disk':True}
elif kind=='face':
 before=set(bpy.data.objects);bpy.ops.wm.obj_import(filepath=str(safe(j['mesh'])),forward_axis='NEGATIVE_Y',up_axis='Z');o=next(x for x in bpy.data.objects if x not in before and x.type=='MESH');o.name='Estimated visible face sculpt'
 rows={'vertices':len(o.data.vertices),'faces':len(o.data.polygons),'uv_layers':list(o.data.uv_layers.keys()),'input_mesh_sha256':sha(safe(j['mesh']))}
else:raise ValueError('kind')
# Clay without a photo texture so actual geometry is visible.
mat=bpy.data.materials.new('Neutral sculpt clay');mat.diffuse_color=(.55,.48,.43,1);o.data.materials.clear();o.data.materials.append(mat)
for f in o.data.polygons:f.use_smooth=True
# Photo UV and template UV remain; neutral review intentionally ignores texture.
cam=bpy.data.objects.new('Review',bpy.data.cameras.new('Review'));S.collection.objects.link(cam);S.camera=cam;cam.data.type='ORTHO'
S.render.engine='BLENDER_WORKBENCH';S.display.shading.light='STUDIO';S.display.shading.color_type='MATERIAL';S.display.shading.show_shadows=True;S.display.shading.show_cavity=True;S.display.shading.cavity_type='BOTH';S.display.shading.background_type='WORLD';S.render.resolution_x=S.render.resolution_y=720;S.render.resolution_percentage=100
views=[]
for v in j['views']:
 cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.ortho_scale=v['scale'];p=safe(v['file'])
 if p.exists():raise ValueError('new render')
 S.render.filepath=str(p);bpy.ops.render.render(write_still=True);views.append({'id':v['id'],'file':v['file'],'sha256':sha(p)})
# Open the first review camera in viewport, no heavy CPU rendered mode.
v=j['views'][0];cam.location=v['location'];cam.rotation_euler=(Vector(v['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.ortho_scale=v['scale']
for sc in bpy.data.screens:
 for a in sc.areas:
  if a.type=='VIEW_3D':
   a.spaces.active.shading.type='SOLID';a.spaces.active.shading.color_type='MATERIAL';a.spaces.active.region_3d.view_perspective='CAMERA';a.spaces.active.overlay.show_overlays=False
bpy.ops.wm.save_as_mainfile(filepath=str(out))
ok=rows['vertices']>0 and (kind!='body' or rows['max_weight_sum_error']<1e-5 and rows['rest_error_m']<.001 and rows['test_displacement_m']>.001)
r={'pass':ok,'source_sha256':sha(out),'kind':kind,'geometry':rows,'views':views,'scope':'photo-conditioned editable geometry, original UV and approximate rig for body; small bend test only; face visible patch, not a complete head; no independent likeness approval'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
if not ok:sys.exit(1)
