"""Numerical animation operations. Metres, seconds, xyzw quaternions."""
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from scipy.optimize import least_squares
def arr(x,shape=None):
 a=np.asarray(x,dtype=float)
 if not np.all(np.isfinite(a)) or (shape is not None and a.shape!=shape):raise ValueError('invalid finite shape')
 return a
def unit(v):
 n=np.linalg.norm(v)
 if n<1e-12:raise ValueError('zero direction')
 return v/n
def fabrik(joints,target,tolerance=.0001,max_iterations=100):
 p=arr(joints).copy();t=arr(target,(3,))
 if p.ndim!=2 or p.shape[1]!=3 or not 2<=len(p)<=128 or not 1<=max_iterations<=1000 or tolerance<=0:raise ValueError('chain constraints')
 lengths=np.linalg.norm(np.diff(p,axis=0),axis=1)
 if np.any(lengths<1e-9):raise ValueError('zero bone')
 base=p[0].copy();reach=np.linalg.norm(t-base);it=0
 if reach>=lengths.sum():
  d=unit(t-base)
  for i,l in enumerate(lengths):p[i+1]=p[i]+l*d
 else:
  for it in range(1,max_iterations+1):
   if np.linalg.norm(p[-1]-t)<=tolerance:break
   p[-1]=t
   for i in range(len(p)-2,-1,-1):
    d=p[i]-p[i+1];p[i]=p[i+1]+lengths[i]*unit(d if np.linalg.norm(d)>1e-12 else np.array([1.,0,0]))
   p[0]=base
   for i,l in enumerate(lengths):
    d=p[i+1]-p[i];p[i+1]=p[i]+l*unit(d if np.linalg.norm(d)>1e-12 else np.array([1.,0,0]))
 err=float(np.linalg.norm(p[-1]-t));drift=float(np.max(np.abs(np.linalg.norm(np.diff(p,axis=0),axis=1)-lengths)))
 return {'pass':err<=tolerance and drift<1e-8,'joints':p.tolist(),'target_error_m':err,'bone_error_m':drift,'iterations':it,'reachable_bound':bool(reach<=lengths.sum())}
def slerp(q0,q1,t):
 q=arr([q0,q1],(2,4));tt=arr(t)
 if np.any((tt<0)|(tt>1)):raise ValueError('t in [0,1]')
 return {'pass':True,'quaternions':Slerp([0,1],Rotation.from_quat(q))(np.atleast_1d(tt)).as_quat().tolist()}
def retarget_rotations(source_rest,target_rest,source_pose):
 s=Rotation.from_quat(arr(source_rest));t=Rotation.from_quat(arr(target_rest));p=Rotation.from_quat(arr(source_pose))
 # local bone rest-frame delta; caller supplies corresponding joint order
 if len(s)!=len(t) or len(s)!=len(p):raise ValueError('joint mapping mismatch')
 return {'pass':True,'quaternions':(t*(s.inv()*p)).as_quat().tolist(),'scope':'mapped local rotations only; not root motion or contact repair'}
def contact_audit(points,anchors,active,tolerance=.005):
 p=arr(points);a=arr(anchors,p.shape);m=np.asarray(active,dtype=bool)
 if p.ndim!=3 or p.shape[-1]!=3 or m.shape!=p.shape[:2] or not m.any() or tolerance<0:raise ValueError('invalid contact samples')
 d=np.linalg.norm(p-a,axis=-1);bad=np.argwhere(m&(d>tolerance))
 return {'pass':not len(bad),'max_error_m':float(d[m].max()),'rms_m':float(np.sqrt(np.mean(d[m]**2))),'active_samples':int(m.sum()),'violations':bad.tolist()}
def weight_audit(weights,tolerance=1e-5,max_influences=4):
 w=arr(weights)
 if w.ndim!=2 or min(w.shape)==0 or tolerance<=0 or max_influences<1:raise ValueError('weights shape')
 neg=np.any(w<0,axis=1);s=w.sum(axis=1);count=(w>tolerance).sum(axis=1);bad=neg|(np.abs(s-1)>tolerance)|(count>max_influences)
 return {'pass':not bad.any(),'bad_vertices':np.flatnonzero(bad).tolist(),'max_sum_error':float(np.abs(s-1).max()),'max_influences':int(count.max())}
def normalize_weights(weights,max_influences=4):
 w=arr(weights).copy()
 if w.ndim!=2 or min(w.shape)==0 or np.any(w<0) or max_influences<1:raise ValueError('invalid weights')
 ix=np.argsort(-w,axis=1,kind='stable')[:,max_influences:];np.put_along_axis(w,ix,0,axis=1)
 sums=w.sum(axis=1)
 if np.any(sums<=1e-12):raise ValueError('unweighted vertex cannot infer assignment')
 w/=sums[:,None];return {'pass':True,'weights':w.tolist(),'audit':weight_audit(w,max_influences=max_influences)}
def motion_match(features,query,weights=None,exclude=(),top_k=3):
 f=arr(features);q=arr(query)
 if f.ndim!=2 or len(f)==0 or q.shape!=(f.shape[1],) or not 1<=top_k<=100:raise ValueError('feature shape')
 w=np.ones_like(q) if weights is None else arr(weights,q.shape)
 if np.any(w<0) or not w.any():raise ValueError('invalid feature weights')
 d=np.sum((f-q)**2*w,axis=1);valid=np.ones(len(f),bool)
 for i in exclude:
  if not isinstance(i,int) or not 0<=i<len(f):raise ValueError('exclude index')
  valid[i]=False
 ids=np.flatnonzero(valid);ids=ids[np.argsort(d[ids],kind='stable')[:top_k]]
 return {'pass':bool(len(ids)),'matches':[{'index':int(i),'cost':float(d[i])} for i in ids]}
def loop_audit(positions,dt=1/24,position_tolerance=.005,velocity_tolerance=.05):
 p=arr(positions)
 if p.ndim!=3 or p.shape[-1]!=3 or len(p)<4 or dt<=0:raise ValueError('samples')
 ep=float(np.linalg.norm(p[-1]-p[0],axis=-1).max());ev=float(np.linalg.norm((p[-1]-p[-2]-p[1]+p[0])/dt,axis=-1).max())
 return {'pass':ep<=position_tolerance and ev<=velocity_tolerance,'position_error_m':ep,'velocity_error_m_s':ev}
def smooth_motion(positions,window=5,polyorder=2):
 from scipy.signal import savgol_filter
 p=arr(positions)
 if window%2!=1 or not 1<=window<=len(p) or not 0<=polyorder<window:raise ValueError('filter bounds')
 r=savgol_filter(p,window,polyorder,axis=0,mode='interp')
 return {'pass':True,'positions':r.tolist(),'max_displacement':float(np.max(np.abs(r-p)))}
def moving_sphere_ccd(a0,a1,ra,b0,b1,rb):
 # exact linear sphere-sphere swept contact including initial overlap
 a0,a1,b0,b1=[arr(x,(3,)) for x in (a0,a1,b0,b1)]
 if not np.isfinite([ra,rb]).all() or min(ra,rb)<0:raise ValueError('radii')
 p=a0-b0;v=(a1-a0)-(b1-b0);r=ra+rb;c=float(p@p-r*r);aa=float(v@v);bb=float(2*p@v);hit=None
 if c<=0:hit=0.
 elif aa>1e-20:
  disc=bb*bb-4*aa*c
  if disc>=0:
   t=(-bb-np.sqrt(disc))/(2*aa)
   if 0<=t<=1:hit=float(t)
 return {'pass':True,'collision':hit is not None,'time_fraction':hit,'scope':'exact linear sphere proxies; not rotating triangle CCD'}
def balance(com,support_polygon,tolerance=.005):
 from scipy.spatial import ConvexHull
 p=arr(support_polygon);q=arr(com)
 if p.ndim!=2 or p.shape[1]!=2 or q.shape not in [(2,),(3,)] or len(p)<3:raise ValueError('support polygon')
 hull=ConvexHull(p);dist=hull.equations[:,:2]@q[:2]+hull.equations[:,2];margin=-float(dist.max())
 return {'pass':margin>=-tolerance,'signed_margin_m':margin,'scope':'static horizontal COM projection, not dynamic balance'}
def compress_motion(positions,tolerance=.001):
 p=arr(positions)
 if p.ndim<2 or len(p)<2 or tolerance<0:raise ValueError('frames')
 keep={0,len(p)-1};stack=[(0,len(p)-1)]
 while stack:
  a,b=stack.pop()
  if b-a<=1:continue
  u=np.arange(1,b-a)/(b-a);x=p[a]+u.reshape((-1,)+(1,)*(p.ndim-1))*(p[b]-p[a]);e=np.linalg.norm((p[a+1:b]-x).reshape(b-a-1,-1),axis=1);i=int(np.argmax(e))
  if e[i]>tolerance:
   j=a+1+i;keep.add(j);stack.extend([(a,j),(j,b)])
 ids=sorted(keep);error=0.
 for a,b in zip(ids,ids[1:]):
  for k in range(a,b+1):
   x=p[a]+(p[b]-p[a])*(k-a)/(b-a);error=max(error,float(np.linalg.norm(p[k]-x)))
 return {'pass':error<=tolerance+1e-12,'frames':ids,'values':p[ids].tolist(),'max_error':error,'original_frames':len(p)}
