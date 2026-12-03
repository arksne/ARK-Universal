"""Actual geometry-only clay views on a saved asset; no source modification."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_character21 import safe,digest,PROFILES
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
src=Path(bpy.data.filepath);h=digest(src);rep=safe(root,j['report'])
if rep.exists():raise ValueError('new report required')
profile=j['profile'];need=PROFILES[profile];S=bpy.context.scene
fixture=bool(j.get('fixture_scope',False))
if fixture:
 selected=set(j['feature_objects'])
 if not selected or not selected<=set(need):raise ValueError('invalid fixture feature set')
 need={k:v for k,v in need.items() if k in selected}
mapping=j['feature_objects']
if set(mapping)!=set(need):raise ValueError('missing required semantic object mapping')
objects={}
for k,names in mapping.items():
 if not names or len(set(names))!=len(names):raise ValueError('feature object inventory '+k)
 objects[k]=[bpy.data.objects[n] for n in names]
 if any(o.type!='MESH' for o in objects[k]):raise ValueError('geometry required '+k)
if profile=='skeletal_biker':
 dental=['incisors','canines','premolars','molars'];all_names=[o.name for k in dental if k in objects for o in objects[k]]
 if len(set(all_names))!=len(all_names):raise ValueError('different tooth classes cannot reuse the same object')
 # Reject normalized exact copies across classes, even when resized or renamed.
 import numpy as np
 signatures={}
 for k in dental:
  for o in objects.get(k,[]):
   a=np.array([tuple(v.co) for v in o.data.vertices]);extent=np.ptp(a,axis=0)
   if min(extent)<1e-6:raise ValueError('collapsed tooth geometry '+o.name)
   a=np.round((a-a.min(axis=0))/extent,4);signature=tuple(sorted(tuple(row) for row in a))
   if signature in signatures and signatures[signature]!=k:raise ValueError('identical normalized tooth shape across groups '+o.name)
   signatures[signature]=k
visible={o.name for obs in objects.values() for o in obs}
for o in S.objects:o.hide_render=o.name not in visible
# use unlit neutral clay studio, no fire, smoke, textures, bloom or existing camera/lights
mat=bpy.data.materials.new('ARK neutral clay');mat.diffuse_color=(.42,.42,.42,1)
S.render.engine='BLENDER_WORKBENCH';S.display.shading.light='STUDIO';S.display.shading.color_type='SINGLE';S.display.shading.single_color=(.42,.42,.42);S.display.shading.show_shadows=True;S.display.shading.show_cavity=True;S.display.shading.cavity_type='BOTH';S.display.shading.show_specular_highlight=True
S.render.film_transparent=False;S.render.resolution_x=S.render.resolution_y=int(j.get('resolution',768));S.render.resolution_percentage=100;S.render.image_settings.file_format='PNG'
if not 512<=S.render.resolution_x<=1536:raise ValueError('review resolution')
d=bpy.data.cameras.new('ARK shape review camera');cam=bpy.data.objects.new('ARK shape review camera',d);S.collection.objects.link(cam);S.camera=cam;d.type='ORTHO'
rows=[];pairs=set();paths=set();S.frame_set(j.get('frame',1))
for v in j['views']:
 view=v['view'];features=v['features'];p=safe(root,v['file'])
 if view not in ('front','three_quarter','side','rear') or not features or any(k not in need or view not in need[k] or (k,view) in pairs for k in features) or p.exists() or p in paths:raise ValueError('review views/features')
 paths.add(p);cam.location=v['location'];aim=Vector(v['aim']);direction=cam.location-aim
 if direction.length<.01:raise ValueError('camera')
 # Engine convention front=-Y, right/left=±X; no arbitrary duplicate angles.
 angle=math.degrees(math.atan2(abs(direction.x),-direction.y))
 ranges={'front':(0,15),'three_quarter':(25,65),'side':(75,105),'rear':(155,180)}
 if not ranges[view][0]<=angle<=ranges[view][1]:raise ValueError('camera angle does not match '+view)
 cam.rotation_euler=(aim-cam.location).to_track_quat('-Z','Y').to_euler();d.ortho_scale=float(v['scale'])
 if not .02<=d.ortho_scale<=20:raise ValueError('scale')
 bpy.context.view_layer.update();dg=bpy.context.evaluated_depsgraph_get();feature_rows=[]
 for k in features:
  pixels=[]
  for o in objects[k]:
   ev=o.evaluated_get(dg)
   for corner in ev.bound_box:
    q=world_to_camera_view(S,cam,ev.matrix_world@Vector(corner));pixels.append((q.x,q.y,q.z))
  lo=[min(q[i] for q in pixels) for i in (0,1)];hi=[max(q[i] for q in pixels) for i in (0,1)]
  span=[(hi[i]-lo[i])*S.render.resolution_x for i in (0,1)]
  # Bounding box projection is a conservative estimate, not visible pixels or occlusion.
  if min(span)<64 or min(lo)<-.01 or max(hi)>1.01 or min(q[2] for q in pixels)<=0:raise ValueError('feature too small/clipped '+k+' '+view)
  feature_rows.append({'feature':k,'view':view,'bbox_pixels':span,'roi':[lo[0],1-hi[1],hi[0],1-lo[1]],'objects':mapping[k]});pairs.add((k,view))
 S.render.filepath=str(p);bpy.ops.render.render(write_still=True)
 for row in feature_rows:rows.append({**row,'style':'clay_no_fx','file':v['file'],'sha256':digest(p)})
missing=sorted(set((k,v) for k,vv in need.items() for v in vv)-pairs)
if digest(src)!=h:raise ValueError('source changed')
report={'pass':not missing,'mode':'fixture_shape_review' if fixture else 'shape_review','profile':profile,'plan_sha256':j['plan_sha256'],'source_sha256':h,'views':rows,'missing':missing,'scope':'actual clay geometry renders; bounding boxes are not measured visible pixels; independent review required'}
with rep.open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
print({'pass':report['pass'],'views':len(rows),'missing':missing},flush=True)
if not report['pass']:sys.exit(1)
