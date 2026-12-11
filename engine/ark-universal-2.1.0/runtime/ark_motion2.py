"""Bounded multi-effector position IK and measured deformation metrics."""
import numpy as np
from scipy.optimize import least_squares
def multi_effector_ik(joints,parents,targets,root_fixed=True,tolerance=.003,regularization=.015,max_evaluations=300):
 # Check original index types and bounds before coercion or solver indexing.
 def integer(i):return isinstance(i,(int,np.integer)) and not isinstance(i,(bool,np.bool_))
 p=np.asarray(joints,float);pa=np.asarray(parents,dtype=object)
 if p.ndim!=2 or p.shape[1]!=3 or not 2<=len(p)<=48 or pa.shape!=(len(p),) or not np.isfinite(p).all() or not targets or not 1<=max_evaluations<=500 or not 0<tolerance<=.1 or not 0<=regularization<=1:raise ValueError('invalid tree')
 if not all(integer(i) for i in pa) or pa[0]!=-1 or any(not 0<=pa[i]<i for i in range(1,len(p))):raise ValueError('invalid tree')
 ids=[t.get('joint') if isinstance(t,dict) else None for t in targets]
 if any(not integer(i) or not 0<=i<len(p) for i in ids):raise ValueError('targets')
 pa=pa.astype(np.intp);ids=np.asarray(ids,dtype=np.intp)
 lens=np.linalg.norm(p[1:]-p[pa[1:]],axis=1)
 if np.any(lens<1e-7):raise ValueError('zero-length bone')
 v=np.array([t['position'] for t in targets],float)
 if v.shape!=(len(ids),3) or not np.isfinite(v).all():raise ValueError('targets')
 def unpack(z):return np.vstack([p[0],z.reshape(-1,3)]) if root_fixed else z.reshape(-1,3)
 def residual(z):
  q=unpack(z)
  return np.r_[10*(q[ids]-v).ravel(),30*(np.linalg.norm(q[1:]-q[pa[1:]],axis=1)-lens),regularization*(q-p).ravel()]
 r=least_squares(residual,(p[1:] if root_fixed else p).ravel(),max_nfev=max_evaluations,ftol=1e-10,xtol=1e-10,gtol=1e-10)
 q=unpack(r.x);te=np.linalg.norm(q[ids]-v,axis=1);be=np.abs(np.linalg.norm(q[1:]-q[pa[1:]],axis=1)-lens)
 return {'pass':bool(te.max()<=tolerance and be.max()<=tolerance*.25),'joints':q.tolist(),'target_max_m':float(te.max()),'bone_max_m':float(be.max()),'evaluations':r.nfev,'scope':'joint-position least squares; not joint-angle limits or dynamically balanced full-body IK'}
def deformation_audit(rest,posed,edges,max_stretch=1.35,min_stretch=.65):
 a=np.asarray(rest,float);b=np.asarray(posed,float)
 # Keep original element types: NumPy otherwise promotes mixed booleans or truncates floats.
 e=np.asarray(edges,dtype=object)
 if a.shape!=b.shape or a.ndim!=2 or a.shape[1]!=3 or e.ndim!=2 or e.shape[1]!=2 or not len(e) or len(e)>500000 or not np.isfinite(a).all() or not np.isfinite(b).all() or not 0<min_stretch<=1<=max_stretch:raise ValueError('deformation inputs')
 if any(not isinstance(i,(int,np.integer)) or isinstance(i,(bool,np.bool_)) or not 0<=i<len(a) for i in e.flat):raise ValueError('integer edge indices within vertex range required')
 e=e.astype(np.intp)
 d=np.linalg.norm(a[e[:,0]]-a[e[:,1]],axis=1)
 if np.any(d<1e-9):raise ValueError('zero rest edge')
 r=np.linalg.norm(b[e[:,0]]-b[e[:,1]],axis=1)/d
 bad=(r<min_stretch)|(r>max_stretch)
 return {'pass':not bad.any(),'min_ratio':float(r.min()),'max_ratio':float(r.max()),'p95_ratio':float(np.percentile(r,95)),'bad_edges':int(bad.sum()),'scope':'edge strain, not surface collision'}
