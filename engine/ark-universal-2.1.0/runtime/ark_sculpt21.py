"""ARK sculpt kernels. Coordinates in local metres, authored brush paths, bounded displacement.
No Blender UI or destructive remesh needed."""
import numpy as np
def sculpt(vertices,normals,edges,strokes,mask=None,max_displacement=.03):
 v=np.asarray(vertices,dtype=float).copy();base=v.copy();n=np.asarray(normals,float);e=np.asarray(edges,int)
 if v.ndim!=2 or v.shape[1]!=3 or n.shape!=v.shape or not 3<=len(v)<=300000 or e.ndim!=2 or e.shape[1]!=2 or not len(e) or e.min()<0 or e.max()>=len(v) or not np.isfinite(v).all() or not np.isfinite(n).all():raise ValueError('mesh')
 if not 1<=len(strokes)<=100 or not 0<max_displacement<=.2:raise ValueError('budget')
 n=n/np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-9);m=np.ones(len(v)) if mask is None else np.asarray(mask,float)
 if m.shape!=(len(v),) or not np.isfinite(m).all() or np.any((m<0)|(m>1)):raise ValueError('mask')
 a,b=e.T;cnt=np.bincount(np.r_[a,b],minlength=len(v));rows=[]
 for s in strokes:
  typ=s['brush'];r=float(s['radius']);st=float(s['strength']);path=np.asarray(s['path'],float)
  if typ not in ('clay','grab','crease','inflate','smooth','pinch','flatten','detail') or not .001<=r<=1 or not np.isfinite(st) or abs(st)>.1 or path.ndim!=2 or path.shape[1]!=3 or not 1<=len(path)<=128 or not np.isfinite(path).all():raise ValueError('stroke')
  d=np.full(len(v),np.inf);nearest=np.zeros_like(v)
  for x,y in zip(path,np.vstack([path[1:],path[-1:]])):
   q=y-x;t=np.clip((v-x)@q/max(q@q,1e-12),0,1);p=x+t[:,None]*q;z=np.linalg.norm(v-p,axis=1);take=z<d;d[take]=z[take];nearest[take]=p[take]
  w=np.maximum(0,1-(d/r)**2)**2*m
  if 'normal' in s:
   axis=np.asarray(s['normal'],float);axis/=max(np.linalg.norm(axis),1e-9);w*=np.clip((n@axis-.1)/.65,0,1)
  if typ in ('clay','inflate'):delta=n*st*w[:,None]
  elif typ=='grab':
   vec=np.asarray(s['direction'],float)
   if vec.shape!=(3,) or not np.isfinite(vec).all():raise ValueError('direction')
   delta=vec*st*w[:,None]
  elif typ=='crease':delta=n*(-abs(st)*np.exp(-5*(d/r)**2)*w)[:,None]+(nearest-v)*(abs(st)/r*.2*w)[:,None]
  elif typ=='pinch':delta=(nearest-v)*(st/r*w)[:,None]
  elif typ=='smooth':
   avg=np.zeros_like(v);np.add.at(avg,a,v[b]);np.add.at(avg,b,v[a]);avg/=np.maximum(cnt[:,None],1)
   delta=(avg-v)*(min(1,abs(st)/r)*w*(cnt>0))[:,None]
  elif typ=='flatten':
   axis=np.asarray(s['normal'],float);axis/=max(np.linalg.norm(axis),1e-9)
   delta=-((v-nearest)@axis)[:,None]*axis*min(1,abs(st)/r)*w[:,None]
  else:
   f=float(s.get('frequency',180));phase=float(s.get('phase',0))
   if not 1<=f<=4000:raise ValueError('frequency')
   delta=n*(st*w*np.sin(f*v[:,0]+phase)*np.sin(f*v[:,1]+.7*f*v[:,2]))[:,None]
  v+=delta
  if np.linalg.norm(v-base,axis=1).max()>max_displacement:raise ValueError('displacement limit')
  rows.append({'brush':typ,'affected_vertices':int((np.linalg.norm(delta,axis=1)>1e-8).sum()),'max_step_m':float(np.linalg.norm(delta,axis=1).max())})
 old=np.linalg.norm(base[a]-base[b],axis=1);new=np.linalg.norm(v[a]-v[b],axis=1);ok=old>1e-7
 ratio=new[ok]/old[ok]
 return v,{'pass':bool(np.isfinite(v).all() and len(ratio) and ratio.min()>.3 and ratio.max()<2.5),'strokes':rows,'max_displacement_m':float(np.linalg.norm(v-base,axis=1).max()),'edge_ratio':[float(ratio.min()),float(ratio.max())],'changed_vertices':int((np.linalg.norm(v-base,axis=1)>1e-8).sum())}
def sculpt_strokes(vertices,normals,edges,strokes,mask=None,max_displacement=.03):
 v,r=sculpt(vertices,normals,edges,strokes,mask,max_displacement);return {**r,'vertices':v.tolist(),'scope':'authored local brush paths, not semantic anatomy or collision proof'}
