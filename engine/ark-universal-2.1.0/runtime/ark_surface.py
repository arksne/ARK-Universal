"""Bounded authored implicit surfaces and apparel shells."""
import numpy as np,trimesh
from skimage.measure import marching_cubes
from ark_visual import safe,digest
def finite(a,shape):
 a=np.asarray(a,float)
 if a.shape!=shape or not np.isfinite(a).all():raise ValueError('invalid shape or nonfinite')
 return a
def save_mesh(root,n,m):
 p=safe(root,n)
 if p.exists() or p.suffix.lower() not in ('.ply','.obj'):raise ValueError('new ply or obj required')
 raw=m.export(file_type=p.suffix[1:])
 with p.open('xb') as f:f.write(raw if isinstance(raw,bytes) else raw.encode())
 return {'file':n,'sha256':digest(p),'vertices':len(m.vertices),'triangles':len(m.faces),'watertight':bool(m.is_watertight),'winding_consistent':bool(m.is_winding_consistent),'volume_m3':float(m.volume),'components':len(m.split(only_watertight=False)),'bounds_m':m.bounds.tolist()}
def sdf_mesh(root,primitives,bounds,resolution,mesh_output,require_closed=True):
 b=finite(bounds,(2,3));dims=b[1]-b[0]
 if np.any(dims<=0) or not 24<=resolution<=144 or not 1<=len(primitives)<=80:raise ValueError('SDF budget')
 step=dims.max()/(resolution-1);shape=np.ceil(dims/step).astype(int)+1
 x,y,z=np.ogrid[:shape[0],:shape[1],:shape[2]];xyz=[q.astype(np.float32)*step+b[0,i] for i,q in enumerate([x,y,z])]
 d=None
 for q in primitives:
  typ=q['type'];center=finite(q.get('center',[0,0,0]),(3,));p=[xyz[i]-center[i] for i in range(3)]
  if typ=='ellipsoid':
   r=finite(q['radii'],(3,))
   if np.any(r<=0):raise ValueError('radii')
   v=(np.sqrt(sum((p[i]/r[i])**2 for i in range(3)))-1)*r.min()
  elif typ=='capsule':
   a=finite(q['a'],(3,));t=finite(q['b'],(3,))-a;rr=float(q['radius'])
   if t@t<=1e-12 or rr<=0:raise ValueError('capsule')
   p=[xyz[i]-a[i] for i in range(3)];h=np.clip(sum(p[i]*t[i] for i in range(3))/(t@t),0,1)
   v=np.sqrt(sum((p[i]-h*t[i])**2 for i in range(3)))-rr
  elif typ=='box':
   r=finite(q['half_extents'],(3,))
   if np.any(r<=0):raise ValueError('box')
   t=[np.abs(p[i])-r[i] for i in range(3)]
   v=np.sqrt(sum(np.maximum(k,0)**2 for k in t))+np.minimum(np.maximum(np.maximum(t[0],t[1]),t[2]),0)
  else:raise ValueError('unknown primitive')
  if not np.isfinite(v).all():raise ValueError('invalid field')
  op=q.get('operation','union');k=float(q.get('smooth',0))
  if k<0 or not np.isfinite(k):raise ValueError('smooth radius')
  if d is None:
   if op!='union':raise ValueError('first primitive union')
   d=v
  elif op=='union':
   if k>0:
    h=np.clip(.5+.5*(v-d)/k,0,1);d=v*(1-h)+d*h-k*h*(1-h)
   else:d=np.minimum(d,v)
  elif op=='subtract':d=np.maximum(d,-v)
  elif op=='intersect':d=np.maximum(d,v)
  else:raise ValueError('operation')
 if not d.min()<0<d.max():raise ValueError('empty or full SDF')
 clipped=any(np.any(np.take(d,i,axis=ax)<=0) for ax in range(3) for i in (0,-1))
 if clipped and require_closed:raise ValueError('surface touches grid boundary')
 v,f,_,_=marching_cubes(d,0,spacing=(step,)*3,allow_degenerate=False)
 m=trimesh.Trimesh(v+b[0],f,process=False);m.fix_normals()
 r=save_mesh(root,mesh_output,m)
 return {'pass':bool((not require_closed or (r['watertight'] and r['winding_consistent'] and m.is_volume)) and not clipped),'mesh':r,'grid_shape':shape.tolist(),'voxel_m':float(step),'scope':'authored SDF/approximate ellipsoid field and boolean extraction; not automatic anatomy'}
def garment_shell(root,sections,mesh_output,segments=64,thickness=.003,fold_amplitude=.008,fold_count=7):
 """Closed-thickness open-ended radial garment, authored elliptical body sections."""
 a=np.asarray(sections,float)
 if a.ndim!=2 or a.shape[1]!=5 or not 2<=len(a)<=40 or not np.isfinite(a).all() or np.any(np.diff(a[:,0])<=0) or np.any(a[:,3:]<=thickness+fold_amplitude) or not 16<=segments<=128 or not 0<thickness<.05 or not 0<=fold_amplitude<.05 or not 1<=fold_count<=24:raise ValueError('garment inputs')
 v=[];f=[];n=len(a);N=segments;ang=np.arange(N)*2*np.pi/N
 for layer in [0,1]:
  for i,(z,cx,cy,rx,ry) in enumerate(a):
   t=i/(n-1);wave=fold_amplitude*np.sin(fold_count*ang+5*t)*np.sin(np.pi*t)
   v.extend(np.c_[cx+(rx+wave-layer*thickness)*np.cos(ang),cy+(ry+wave-layer*thickness)*np.sin(ang),np.full(N,z)])
 for layer in [0,1]:
  off=layer*n*N
  for k in range(n-1):
   for j in range(N):
    p=off+k*N+j;q=off+k*N+(j+1)%N
    face=(p,q,q+N,p+N);f.append(face if layer==0 else face[::-1])
 for k in [0,n-1]:
  for j in range(N):
   p=k*N+j;q=k*N+(j+1)%N;f.append((p,p+n*N,q+n*N,q) if k==0 else (p,q,q+n*N,p+n*N))
 m=trimesh.Trimesh(v,f,process=False);m.fix_normals()
 r=save_mesh(root,mesh_output,m)
 return {'pass':r['watertight'] and r['winding_consistent'] and m.is_volume,'mesh':r,'thickness_m':thickness,'scope':'authored radial garment with geometric folds; not sewing-pattern simulation or fit guarantee'}
