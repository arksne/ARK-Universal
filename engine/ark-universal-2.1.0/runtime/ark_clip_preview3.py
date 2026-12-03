"""Bounded EEVEE clip preview from the exact saved scene. No source edits."""
import bpy,sys,json,hashlib,subprocess,shutil
from pathlib import Path
from mathutils import Vector
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();root=P.parent;j=json.loads(P.read_text(encoding='utf-8-sig'))
def safe(n):
 p=(root/n).resolve()
 if not p.is_relative_to(root):raise ValueError('path escape')
 return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=Path(bpy.data.filepath);h=sha(src);S=bpy.context.scene;out=safe(j['output']);rep=safe(j['report']);d=safe(j['frames_dir'])
if out.exists() or rep.exists() or d.exists() or out.suffix!='.mp4':raise ValueError('new outputs')
start,end,step=map(int,j['range']);frames=list(range(start,end+1,step));res=int(j.get('resolution',384))
if not 2<=len(frames)<=120 or step<1 or not 256<=res<=720 or start<S.frame_start or end>S.frame_end:raise ValueError('clip budget')
ff=shutil.which('ffmpeg')
if not ff:raise FileNotFoundError('ffmpeg not on PATH')
d.mkdir()
S.render.engine='BLENDER_EEVEE';S.eevee.taa_render_samples=8;S.render.resolution_x=S.render.resolution_y=res;S.render.resolution_percentage=100;S.render.image_settings.file_format='PNG';S.render.film_transparent=False
cam=S.camera;cam.location=j['location'];cam.rotation_euler=(Vector(j['aim'])-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=j['scale']
for i,f in enumerate(frames):
 S.frame_set(f);S.render.filepath=str(d/f'{i:04d}.png');bpy.ops.render.render(write_still=True)
 if i%12==0:print('CLIP',i+1,len(frames),flush=True)
fps=S.render.fps/S.render.fps_base/step
subprocess.run([ff,'-hide_banner','-loglevel','error','-n','-framerate',str(fps),'-i',str(d/'%04d.png'),'-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],check=True)
if sha(src)!=h or not out.is_file() or out.stat().st_size<1000:raise ValueError('source or video')
r={'pass':True,'source_sha256':h,'video':j['output'],'video_sha256':sha(out),'frames':len(frames),'fps':fps,'duration_s':len(frames)/fps,'scope':'sampled EEVEE preview, not real-time FPS or full-resolution render'}
with rep.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r,flush=True)
