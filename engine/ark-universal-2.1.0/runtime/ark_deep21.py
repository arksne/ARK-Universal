"""Bounded deterministic geometry, motion and resource primitives."""
from functools import cache
import numpy as np, cv2, trimesh, math, json
from scipy.spatial.transform import Rotation, Slerp
from scipy.sparse import coo_matrix,eye
from scipy.sparse.linalg import spsolve
from scipy.spatial import ConvexHull
from skimage.measure import marching_cubes
from ark_visual import safe,digest,metric
from ark_surface import save_mesh
def arr(x,shape=None):
 a=np.asarray(x,float)
 if not np.isfinite(a).all() or (shape is not None and a.shape!=shape):raise ValueError('invalid finite array')
 return a
def scalar(x,lo,hi):
 if isinstance(x,bool) or not isinstance(x,(int,float,np.integer,np.floating)) or not math.isfinite(x) or not lo<=x<=hi:raise ValueError('scalar outside finite budget')
 return float(x)
def indices(x):
 # Mixed sequences promote booleans to 0 or 1. Inspect them before dtype inference.
 if not isinstance(x,np.ndarray) and any(isinstance(i,(bool,np.bool_)) for i in np.asarray(x,dtype=object).flat):raise ValueError('integer indices required')
 a=np.asarray(x)
 if a.dtype.kind not in 'iu' or (a.dtype.kind=='u' and a.size and int(a.max())>np.iinfo(np.int64).max):raise ValueError('integer indices required')
 return a.astype(np.int64)
def template_fit(vertices,edges,landmarks,smooth=1.,max_displacement=.2):
 """Graph-harmonic landmark fit, fixed topology. Exact anchors, smooth displacement."""
 smooth=scalar(smooth,1e-12,1e12);max_displacement=scalar(max_displacement,0,1e6)
 v=arr(vertices);e=indices(edges)
 if v.ndim!=2 or v.shape[1]!=3 or not 3<=len(v)<=100000 or e.ndim!=2 or e.shape[1]!=2 or not len(e) or len(e)>600000 or np.any(e[:,0]==e[:,1]) or np.any(e<0) or np.any(e>=len(v)) or smooth<=0:raise ValueError('mesh')
 ids=indices([x['vertex'] for x in landmarks]);tar=arr([x['target'] for x in landmarks],(len(ids),3))
 if ids.ndim!=1 or not len(ids) or len(set(ids))!=len(ids) or np.any(ids<0) or np.any(ids>=len(v)):raise ValueError('anchors')
 d=np.linalg.norm(v[e[:,0]]-v[e[:,1]],axis=1);w=1/np.maximum(d,1e-6)
 row=np.r_[e[:,0],e[:,1]];col=np.r_[e[:,1],e[:,0]]
 W=coo_matrix((np.r_[w,w],(row,col)),shape=(len(v),len(v))).tocsr()
 from scipy.sparse import diags
 L=diags(np.asarray(W.sum(axis=1)).ravel())-W+eye(len(v))*smooth
 free=np.setdiff1d(np.arange(len(v)),ids);disp=np.zeros_like(v);disp[ids]=tar-v[ids]
 if len(free):disp[free]=spsolve(L[free][:,free].tocsc(),-L[free][:,ids]@disp[ids])
 if not np.isfinite(disp).all():raise ValueError('solve')
 result=v+disp;mx=float(np.linalg.norm(disp,axis=1).max())
 ratio=np.linalg.norm(result[e[:,0]]-result[e[:,1]],axis=1)/np.maximum(d,1e-9)
 return {'pass':mx<=max_displacement and float(ratio.min())>.3 and float(ratio.max())<2.5,'vertices':result.tolist(),'max_displacement':mx,'anchor_error':float(np.linalg.norm(result[ids]-tar,axis=1).max()),'edge_ratio':[float(ratio.min()),float(ratio.max())],'scope':'authored graph harmonic template deformation; no anatomical inference or self-intersection guarantee'}
def sweep_mesh(root,sections,output,segments=48,closed=True):
 """Curved centerline, transported frames and arbitrary elliptical cross-sections."""
 c=arr([x['center'] for x in sections]);r=arr([x['radii'] for x in sections],(len(c),2))
 if c.ndim!=2 or c.shape[1]!=3 or not 3<=len(c)<=256 or type(segments) is not int or not 12<=segments<=128 or np.any(r<=0):raise ValueError('sections')
 if np.any(np.linalg.norm(np.diff(c,axis=0),axis=1)<1e-7):raise ValueError('duplicate adjacent center')
 tangent=np.gradient(c,axis=0);length=np.linalg.norm(tangent,axis=1)
 if np.any(length<1e-7):raise ValueError('degenerate tangent')
 tangent/=length[:,None];v=[];f=[];a=np.arange(segments)*2*np.pi/segments;u=np.array([1.,0,0])
 for p,t,(rx,ry) in zip(c,tangent,r):
  u=u-np.dot(u,t)*t
  if np.linalg.norm(u)<1e-5:u=np.eye(3)[np.argmin(abs(t))];u-=np.dot(u,t)*t
  u/=np.linalg.norm(u);b=np.cross(t,u)
  v.extend(p+rx*np.cos(a)[:,None]*u+ry*np.sin(a)[:,None]*b)
 for k in range(len(c)-1):
  for i in range(segments):
   x=k*segments+i;y=k*segments+(i+1)%segments;f.append((x,y,y+segments,x+segments))
 if closed:f.extend([tuple(reversed(range(segments))),tuple((len(c)-1)*segments+i for i in range(segments))])
 # explicit triangulation for non-quads
 faces=[]
 for p in f:
  faces.extend((p[0],p[k],p[k+1]) for k in range(1,len(p)-1))
 m=trimesh.Trimesh(vertices=v,faces=faces,process=False);m.fix_normals();out=save_mesh(root,output,m)
 return {'pass':bool(m.is_winding_consistent and (m.is_watertight if closed else True)),'mesh':out,'scope':'authored swept geometry, not automated sculpt'}
def visual_hull(root,views,bounds,resolution,output):
 """Calibrated projection matrices in pixel coordinates; intersect training silhouettes."""
 b=arr(bounds,(2,3));d=b[1]-b[0]
 if np.any(d<=0) or not 24<=resolution<=112 or not 3<=len(views)<=12:raise ValueError('bounds')
 step=d.max()/(resolution-1);shape=np.ceil(d/step).astype(int)+1
 pts=np.indices(shape,dtype=np.float32).reshape(3,-1).T*step+b[0];p=np.c_[pts,np.ones(len(pts))];valid=np.ones(len(p),bool)
 for v in views:
  im=cv2.imdecode(np.fromfile(safe(root,v['mask']),dtype=np.uint8),0)
  if im is None or im.size>4_000_000:raise ValueError('mask')
  M=arr(v['projection'],(3,4));uv=p@M.T;z=uv[:,2];q=np.zeros((len(p),2));good=z>1e-7;q[good]=uv[good,:2]/z[good,None];q=np.rint(q).astype(int)
  good &= (q[:,0]>=0)&(q[:,0]<im.shape[1])&(q[:,1]>=0)&(q[:,1]<im.shape[0]);hit=np.zeros(len(p),bool);hit[good]=im[q[good,1],q[good,0]]>127;valid &= hit
 field=valid.reshape(tuple(shape))
 if not field.any() or field.all() or any(np.take(field,i,axis=ax).any() for ax in range(3) for i in (0,-1)):raise ValueError('empty or clipped visual hull')
 v,f,_,_=marching_cubes(field.astype(np.float32),.5,spacing=(step,)*3);m=trimesh.Trimesh(v+b[0],f,process=False);m.fix_normals()
 return {'pass':bool(m.is_volume),'mesh':save_mesh(root,output,m),'voxel_m':float(step),'input_masks':[{'file':x['mask'],'sha256':digest(safe(root,x['mask']))} for x in views],'scope':'calibrated visual hull; no hidden concavity recovery'}
def landmark_projection(points,views,max_p95_px=3):
 p=arr(points);p=np.c_[p,np.ones(len(p))];rows=[]
 view_ids=set();projection_splits={}
 for v in views:
  holdout=v.get('holdout',False)
  if type(holdout) is not bool:raise ValueError('holdout must be a boolean')
  view_id=v['id']
  # Preserve structured JSON ids without conflating them with strings.
  key=(json.dumps(view_id,sort_keys=True),) if isinstance(view_id,(list,dict)) else view_id
  if key in view_ids:raise ValueError('duplicate view id')
  view_ids.add(key)
  # Exact numeric reuse across splits only; this does not establish camera independence.
  projection=arr(v['projection'],(3,4))
  if projection_splits.setdefault(tuple(projection.flat),holdout)!=holdout:
   raise ValueError('projection reused across training and holdout views')
  uv=p@projection.T
  if np.any(uv[:,2]<=1e-8):raise ValueError('behind camera')
  q=uv[:,:2]/uv[:,2,None];err=np.linalg.norm(q-arr(v['pixels'],q.shape),axis=1);p95=float(np.percentile(err,95))
  rows.append({'id':view_id,'holdout':holdout,'p95_px':p95,'max_px':float(err.max()),'pass':p95<=max_p95_px})
 return {'pass':bool(rows and any(x['holdout'] for x in rows) and all(x['pass'] for x in rows)),'views':rows,'scope':'explicit correspondences, not automatic detection'}
def regional_compare(root,reference,candidate,regions,output,max_mean_delta=8,min_iou=.9):
 from ark_quality3 import read_rgba,foreground_mask,image_lab
 a=read_rgba(root,reference);b=read_rgba(root,candidate)
 if a.shape!=b.shape or not regions:raise ValueError('aligned images')
 diff=np.linalg.norm(image_lab(a)-image_lab(b),axis=2)
 heat=np.zeros(a.shape[:2],np.float32);rows=[]
 for r in regions:
  x,y,w,h=map(int,r['rect'])
  if min(x,y)<0 or min(w,h)<1 or x+w>a.shape[1] or y+h>a.shape[0]:raise ValueError('region bounds')
  aa=foreground_mask(a[y:y+h,x:x+w]);bb=foreground_mask(b[y:y+h,x:x+w]);inter=aa&bb;union=aa|bb
  if not union.any():raise ValueError('empty region')
  de=diff[y:y+h,x:x+w];e=float(de[inter].mean()) if inter.any() else 100.;iou=float(inter.sum()/union.sum())
  heat[y:y+h,x:x+w]=np.maximum(heat[y:y+h,x:x+w],np.where(aa^bb,100,np.where(inter,de,0)))
  rows.append({'id':r['id'],'iou':iou,'mean_delta_e':e,'pass':iou>=min_iou and e<=max_mean_delta})
 from ark_visual import write_png
 return {'pass':all(x['pass'] for x in rows),'regions':rows,'heatmap':write_png(root,output,cv2.applyColorMap(np.uint8(np.clip(heat*2.55,0,255)),cv2.COLORMAP_TURBO)),'scope':'authored regions, not semantic material classification'}
def joint_limits(rotations,limits,max_speed_deg_s=360,fps=24):
 fps=scalar(fps,1e-6,10000);max_speed_deg_s=scalar(max_speed_deg_s,0,1e9)
 q=arr(rotations)
 if q.ndim!=3 or q.shape[2]!=3 or not 2<=len(q)<=10000 or not 1<=q.shape[1]<=512 or q.size>3000000:raise ValueError('Euler samples')
 lim=arr(limits,(q.shape[1],3,2))
 if np.any(lim[:,:,0]>lim[:,:,1]):raise ValueError('limits')
 bad=(q<lim[:,:,0])|(q>lim[:,:,1]);speed=np.abs(np.diff(q,axis=0))*fps
 return {'pass':not bad.any() and float(speed.max())<=max_speed_deg_s,'limit_violations':int(bad.sum()),'max_euler_speed_deg_s':float(speed.max()),'scope':'unwrapped authored local Euler channels, not anatomical limit inference'}
def retarget_local(source_quaternions,basis_quaternions,source_fps,target_fps):
 """Explicit rest-basis conjugation, xyzw input; resampling by shortest-arc SLERP."""
 source_fps=scalar(source_fps,1e-6,240);target_fps=scalar(target_fps,1e-6,240)
 q=arr(source_quaternions);b=arr(basis_quaternions)
 if q.ndim!=3 or q.shape[-1]!=4 or b.shape!=(q.shape[1],4) or not 2<=len(q)<=10000 or min(source_fps,target_fps)<=0 or max(source_fps,target_fps)>240:raise ValueError('rotations')
 if not 1<=q.shape[1]<=512 or q.size>4000000:raise ValueError('joint/sample budget')
 t=np.arange(len(q))/source_fps;count=max(2,round(t[-1]*target_fps)+1)
 if count>10000 or count*q.shape[1]*4>4000000:raise ValueError('resampling output budget')
 nt=np.linspace(0,t[-1],count);out=[]
 for i in range(q.shape[1]):
  basis=Rotation.from_quat(b[i]);r=basis*Rotation.from_quat(q[:,i])*basis.inv();out.append(Slerp(t,r)(nt).as_quat())
 return {'pass':True,'quaternions':np.stack(out,axis=1).tolist(),'times_s':nt.tolist(),'scope':'local rotational delta rest-basis transfer; no root/contact correction or recorded source included'}
def support_balance(com,support,margin=.0):
 a=arr(com);p=arr(support)
 if a.shape[-1]!=3 or p.ndim!=2 or p.shape[1]!=2 or len(p)<3:raise ValueError('support polygon')
 h=ConvexHull(p);distance=-(a[...,:2]@h.equations[:,:2].T+h.equations[:,2]);min_d=float(distance.min())
 return {'pass':min_d>=margin,'min_margin_m':min_d,'scope':'static horizontal COM projection; not dynamic balance'}
def spring_track(targets,fps=24,frequency=3,damping=.85):
 fps=scalar(fps,1,240);frequency=scalar(frequency,.1,30);damping=scalar(damping,0,3)
 a=arr(targets)
 if a.ndim!=2 or not 2<=len(a)<=10000 or not 1<=a.shape[1]<=512 or a.size>1000000:raise ValueError('spring')
 # stable implicit Euler, four substeps per frame
 dt=1/fps/4;w=2*np.pi*frequency;x=a[0].copy();v=np.zeros_like(x);out=[x.copy()]
 for i in range(1,len(a)):
  for k in range(4):
   goal=a[i-1]+(a[i]-a[i-1])*(k+1)/4
   v=(v+dt*w*w*(goal-x))/(1+2*damping*w*dt+w*w*dt*dt);x=x+dt*v
  out.append(x.copy())
 o=np.array(out)
 return {'pass':bool(np.isfinite(o).all()),'positions':o.tolist(),'max_lag':float(np.linalg.norm(o-a,axis=1).max()),'scope':'secondary translational spring, no collision'}
def texture_budget(images,budget_mb):
 budget_mb=scalar(budget_mb,1e-12,1e9)
 if not 1<=len(images)<=10000:raise ValueError('budget')
 rows=[];seen=set()
 for i in images:
  w,h,b,m=i['width'],i['height'],i.get('bytes_per_pixel',4),i.get('min_side',256)
  if any(type(x) is not int for x in (w,h,b,m)) or not 1<=m<=16384 or not 1<=b<=32:raise ValueError('integer image dimensions')
  name=i['id']
  if not isinstance(name,str) or not name or name in seen:raise ValueError('unique image IDs')
  seen.add(name);importance=scalar(i.get('importance',1),1e-12,100)
  if min(w,h,b)<1 or max(w,h)>16384 or not 0<importance<=100:raise ValueError('image')
  rows.append({'id':i['id'],'w':w,'h':h,'bpp':b,'importance':importance,'min_side':int(i.get('min_side',256))})
 @cache
 def mip_texels(w,h):
  # min_side limits source resizing only. Each mip axis continues down to one.
  total=w*h
  while w>1 or h>1:
   w,h=max(1,w//2),max(1,h//2)
   total+=w*h
  return total
 def cost(r):return mip_texels(r['w'],r['h'])*r['bpp']
 before=after=sum(map(cost,rows));limit=budget_mb*1024**2
 while after>limit:
  avail=[r for r in rows if min(r['w'],r['h'])//2>=r['min_side']]
  if not avail:break
  r=max(avail,key=lambda q:cost(q)/q['importance'])
  after-=cost(r)
  r['w']//=2;r['h']//=2
  after+=cost(r)
 return {'pass':after<=limit,'before_mb':before/1024**2,'after_mb':after/1024**2,'images':rows,'scope':'uncompressed mip estimate, not measured VRAM or automatic texture resampling'}
