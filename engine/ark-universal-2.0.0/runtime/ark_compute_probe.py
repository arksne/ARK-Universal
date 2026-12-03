"""Report actual available Cycles devices and GPU graphics API where available."""
import bpy,sys,json,platform,hashlib
from pathlib import Path
P=Path(sys.argv[sys.argv.index('--')+1]).resolve();j=json.loads(P.read_text(encoding='utf-8-sig'));out=(P.parent/j['report']).resolve()
if not out.is_relative_to(P.parent) or out.exists():raise ValueError('new report')
p=bpy.context.preferences.addons['cycles'].preferences
devices={}
for b in ['HIP','CUDA','OPTIX','ONEAPI','METAL']:
 try:
  p.compute_device_type=b;p.refresh_devices();devices[b]=[{'name':d.name,'type':d.type} for d in p.devices if d.type==b]
 except Exception as ex:devices[b]=[]
gpu_info={}
try:
 import gpu
 gpu_info={'vendor':gpu.platform.vendor_get(),'renderer':gpu.platform.renderer_get(),'backend':gpu.platform.backend_type_get()}
except Exception as ex:gpu_info={'unavailable':str(ex)}
r={'pass':True,'blender':bpy.app.version_string,'cycles_devices':devices,'gpu_context':gpu_info,'recommended_cycles':'GPU if backend device exists, benchmark before choosing' if any(devices.values()) else 'CPU','recommended_preview':'EEVEE; verify render on host','scope':'enumeration only, no GPU speed or driver change'}
with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2)
print(r)
