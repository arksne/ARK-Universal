"""Actual neural relative-depth inference, CPU, pinned model. Export a visible 2.5D surface only."""
from pathlib import Path
import sys,time,cv2,numpy as np
from ark_visual import safe,digest
from ark_complete21 import obj
ROOT=Path(__file__).resolve().parents[1]
def neural_depth_surface(root,image,output,depth_output,mask=None,size=392,grid=96,depth_span=.5,focal_px=None):
 if size not in (280,392,518) or not 24<=grid<=160 or not 0<depth_span<=3:raise ValueError('budget')
 model=ROOT/'models'/'depth-anything-v2-small-fp32.onnx'
 if not model.is_file():raise FileNotFoundError('FP32 model absent')
 mh=digest(model)
 if mh!='afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c':raise ValueError('model hash mismatch')
 sys.path.append(str(ROOT/'vendor_neural'))
 import onnxruntime as ort
 im=cv2.imdecode(np.fromfile(safe(root,image),dtype=np.uint8),cv2.IMREAD_COLOR)
 if im is None or im.size>24_000_000:raise ValueError('image')
 h,w=im.shape[:2];sw=max(28,round(w*size/max(h,w)/14)*14);sh=max(28,round(h*size/max(h,w)/14)*14);x=cv2.resize(im[:,:,::-1],(sw,sh),interpolation=cv2.INTER_CUBIC).astype(np.float32)/255
 x=(x-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32);x=np.ascontiguousarray(x.transpose(2,0,1)[None])
 so=ort.SessionOptions();so.intra_op_num_threads=4;so.inter_op_num_threads=1
 t=time.perf_counter();session=ort.InferenceSession(str(model),sess_options=so,providers=['CPUExecutionProvider']);inp=session.get_inputs()[0]
 fixed=inp.shape[-2:]
 if all(isinstance(k,int) for k in fixed) and fixed!=[sh,sw]:raise ValueError('model requires '+str(fixed))
 d=np.squeeze(session.run(None,{inp.name:x})[0]);elapsed=time.perf_counter()-t
 if d.ndim!=2 or not np.isfinite(d).all() or np.ptp(d)<1e-7:raise ValueError('invalid depth')
 d=cv2.resize(d,(w,h),interpolation=cv2.INTER_CUBIC);lo,hi=np.percentile(d,[2,98]);q=np.clip((d-lo)/max(hi-lo,1e-9),0,1)
 p=safe(root,depth_output)
 if p.exists() or p.suffix!='.png':raise ValueError('new depth PNG')
 ok,b=cv2.imencode('.png',np.uint16(q*65535))
 with p.open('xb') as f:f.write(b.tobytes())
 gh=max(12,round(grid*h/max(h,w)));gw=max(12,round(grid*w/max(h,w)));z=1+depth_span*(1-cv2.resize(q,(gw,gh)))
 if mask:
  a=cv2.imdecode(np.fromfile(safe(root,mask),dtype=np.uint8),0)
  if a is None or a.shape!=(h,w):raise ValueError('mask')
  keep=cv2.resize(a,(gw,gh),interpolation=cv2.INTER_NEAREST)>127
 else:keep=np.ones((gh,gw),bool)
 focal=float(focal_px or max(w,h));verts=[];uv=[];ids={}
 for i in range(gh):
  for j in range(gw):
   if not keep[i,j]:continue
   zz=float(z[i,j]);u=j/(gw-1);v=i/(gh-1);ids[(i,j)]=len(verts);verts.append(((u*w-w/2)*zz/focal,zz,-(v*h-h/2)*zz/focal));uv.append((u,1-v))
 faces=[]
 for i in range(gh-1):
  for j in range(gw-1):
   k=[(i,j),(i,j+1),(i+1,j+1),(i+1,j)]
   if all(v in ids for v in k):
    a,b,c,d=[ids[v] for v in k]
    if max(z[v] for v in k)-min(z[v] for v in k)<depth_span*.25:faces.extend([(a,b,c),(a,c,d)])
 if not faces:raise ValueError('no coherent visible surface')
 return {'pass':True,'model_sha256':mh,'network_resolution':[sw,sh],'image_sha256':digest(safe(root,image)),'provider':'CPUExecutionProvider','seconds':elapsed,'depth_range':[float(lo),float(hi)],'depth':{'file':depth_output,'sha256':digest(p)},'mesh':obj(root,output,verts,faces,uv),'scope':'Depth Anything V2 relative inverse depth, approximate camera and visible surface; not metric depth, hidden geometry, texture generation or full reconstruction'}
