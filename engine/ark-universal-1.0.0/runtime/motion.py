"""Reusable procedural and kinematic motion algorithms."""
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares
from animation import arr,unit
def ccd_ik(joints,target,tolerance=.0001,max_iterations=100):
 p=arr(joints).copy();t=arr(target,(3,))
 if p.ndim!=2 or p.shape[1]!=3 or not 2<=len(p)<=128 or not 1<=max_iterations<=1000 or tolerance<=0:raise ValueError('chain bounds')
 lengths=np.linalg.norm(np.diff(p,axis=0),axis=1)
 if np.any(lengths<1e-9):raise ValueError('zero bone')
 for k in range(max_iterations):
  if np.linalg.norm(p[-1]-t)<=tolerance:break
  for j in range(len(p)-2,-1,-1):
   a=p[-1]-p[j];b=t-p[j]
   if min(np.linalg.norm(a),np.linalg.norm(b))<1e-12:continue
   a,b=unit(a),unit(b);c=np.cross(a,b);s=np.linalg.norm(c);d=np.clip(a@b,-1,1)
   if s<1e-10:
    if d>0:continue
    basis=np.eye(3)[np.argmin(np.abs(a))];axis=unit(np.cross(a,basis));theta=np.pi
   else:axis=c/s;theta=np.arctan2(s,d)
   p[j+1:]=p[j]+Rotation.from_rotvec(theta*axis).apply(p[j+1:]-p[j])
 e=float(np.linalg.norm(p[-1]-t));return {'pass':e<=tolerance,'joints':p.tolist(),'target_error_m':e,'bone_error_m':float(np.max(np.abs(np.linalg.norm(np.diff(p,axis=0),axis=1)-lengths)))}
def jacobian_ik(lengths,target,initial=None,limits=None,tolerance=.0001):
 # planar serial chain, bounded nonlinear least squares with analytic Jacobian
 l=arr(lengths);t=arr(target,(2,));n=len(l)
 if l.ndim!=1 or not 1<=n<=32 or np.any(l<=0) or tolerance<=0:raise ValueError('chain')
 lo,hi=(np.full(n,-np.pi),np.full(n,np.pi)) if limits is None else (arr(limits[0],(n,)),arr(limits[1],(n,)))
 if np.any(lo>=hi):raise ValueError('limits')
 q=np.clip(np.full(n,.05) if initial is None else arr(initial,(n,)),lo,hi)
 def xy(q):
  a=np.cumsum(q);return np.stack([l*np.cos(a),l*np.sin(a)],axis=1)
 def fun(q):return xy(q).sum(axis=0)-t
 def jac(q):
  a=np.cumsum(q);return np.vstack([-np.cumsum((l*np.sin(a))[::-1])[::-1],np.cumsum((l*np.cos(a))[::-1])[::-1]])
 r=least_squares(fun,q,jac=jac,bounds=(lo,hi),max_nfev=300,ftol=1e-10,gtol=1e-10,xtol=1e-10);e=float(np.linalg.norm(r.fun))
 return {'pass':e<=tolerance,'angles_rad':r.x.tolist(),'joints':np.vstack([np.zeros(2),np.cumsum(xy(r.x),axis=0)]).tolist(),'target_error_m':e,'scope':'planar serial chain'}
def inertial_decay(offset,velocity,half_life,dt,frames):
 x=arr(offset);v=arr(velocity,x.shape)
 if half_life<=0 or dt<=0 or not 2<=frames<=10000:raise ValueError('decay bounds')
 k=np.log(2)/half_life;t=np.arange(frames)*dt;z=np.array([(x+(v+k*x)*u)*np.exp(-k*u) for u in t])
 return {'pass':True,'offsets':z.tolist(),'scope':'critically damped offset, not rotational inertialization'}
def gait_targets(stride=.65,step_height=.12,duration=1,fps=24,cycles=2,stance=.60):
 # world-space left/right foot targets, linear root path; fixed contact anchors
 if min(stride,step_height,duration,fps,cycles)<=0 or not .5<=stance<.95 or not isinstance(cycles,int) or duration*fps*cycles>10000:raise ValueError('gait parameters')
 speed=stride/duration;N=round(duration*fps*cycles)+1;frames=[]
 for k in range(N):
  t=k/fps;feet=[];active=[]
  for j,phase0 in enumerate([0,.5]):
   phase=t/duration+phase0;c=np.floor(phase);u=phase-c;anchor=(c-phase0)*stride
   if u<stance:x=anchor;z=0.;contact=True
   else:
    r=(u-stance)/(1-stance);x=anchor+stride*r*r*(3-2*r);z=step_height*np.sin(np.pi*r)**2;contact=False
   feet.append([float(x),(-1 if j==0 else 1)*.12,float(z)]);active.append(contact)
  frames.append({'frame':k+1,'root':[t*speed,0,0],'feet':feet,'active':active})
 return {'pass':True,'frames':frames,'scope':'foot trajectories only, not finished full-body gait'}
def segment_weights(vertices,segments,max_influences=4,falloff=2):
 v=arr(vertices);s=arr(segments)
 if v.ndim!=2 or v.shape[1]!=3 or s.ndim!=3 or s.shape[1:]!=(2,3) or len(s)==0 or len(v)*len(s)>5000000 or falloff<=0 or max_influences<1:raise ValueError('geometry/budget')
 a=s[:,0];d=s[:,1]-a;dd=np.sum(d*d,axis=1)
 if np.any(dd<1e-12):raise ValueError('zero segment')
 x=v[:,None,:]-a;u=np.clip(np.sum(x*d,axis=2)/dd,0,1);dist=np.linalg.norm(x-u[:,:,None]*d,axis=2);w=1/np.maximum(dist,.001)**falloff
 from animation import normalize_weights
 r=normalize_weights(w,max_influences);r['scope']='distance weighting seed, requires deformation review';return r
