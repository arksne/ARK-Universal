"""Explicit deformation-loop retopology, sewn pattern solver and planar dynamics.
All physical/semantic assumptions are authored; no claim of universal anatomy."""
import numpy as np,math,json,trimesh
from ark_visual import safe,digest
from ark_deep21 import arr
def obj(root,name,verts,faces,uv=None):
 p=safe(root,name)
 if p.exists() or p.suffix.lower()!='.obj':raise ValueError('new OBJ required')
 with p.open('x',encoding='utf8') as f:
  for v in verts:f.write('v '+' '.join(f'{x:.9g}' for x in v)+'\n')
  if uv is not None:
   for q in uv:f.write('vt '+' '.join(f'{x:.9g}' for x in q)+'\n')
  for face in faces:
   f.write('f '+' '.join(str(int(i)+1) if uv is None else f'{int(i)+1}/{int(i)+1}' for i in face)+'\n')
 return {'file':name,'sha256':digest(p),'vertices':len(verts),'faces':len(faces)}
def anatomical_loops(root,source,sections,output,segments=32,joint_loops=None,max_radial_gap=.05):
 """Radial plane intersections of a source surface along authored anatomical centerline.
 Structured quad rings, named joint loop indices; no semantic discovery/branching."""
 m=trimesh.load(safe(root,source),force='mesh',process=False)
 if not 3<=len(sections)<=128 or not 12<=segments<=96 or len(m.faces)>300000:raise ValueError('budget')
 c=arr([x['center'] for x in sections]);t=arr([x['axis'] for x in sections],c.shape);t/=np.linalg.norm(t,axis=1)[:,None]
 if not np.isfinite(t).all():raise ValueError('axis')
 v=[];f=[];uv=[];gaps=[];u=np.array([1.,0,0]);angs=np.arange(segments)*2*np.pi/segments
 for k,(p,n) in enumerate(zip(c,t)):
  u-=np.dot(u,n)*n
  if np.linalg.norm(u)<1e-5:u=np.eye(3)[np.argmin(abs(n))];u-=np.dot(u,n)*n
  u/=np.linalg.norm(u);w=np.cross(n,u)
  line=trimesh.intersections.mesh_plane(m,n,p)
  if not len(line):raise ValueError('empty cross section '+str(k))
  xy=np.stack([(line-p)@u,(line-p)@w],axis=-1);a=xy[:,0];d=xy[:,1]-a
  for i,theta in enumerate(angs):
   r=np.array([math.cos(theta),math.sin(theta)]);cross=lambda x,y:x[...,0]*y[...,1]-x[...,1]*y[...,0]
   den=cross(r,d);ok=abs(den)>1e-10
   rho=np.full(len(a),-1.);q=np.full(len(a),-1.);rho[ok]=cross(a[ok],d[ok])/den[ok];q[ok]=cross(a[ok],r)/den[ok]
   hits=rho[(rho>0)&(q>=-1e-6)&(q<=1+1e-6)]
   if not len(hits):raise ValueError('radial ray missing')
   rr=float(hits.min());gaps.append(float(hits.max()-rr));v.append(p+rr*(r[0]*u+r[1]*w));uv.append([i/segments,k/(len(c)-1)])
 for k in range(len(c)-1):
  for i in range(segments):
   a=k*segments+i;b=k*segments+(i+1)%segments;f.append((a,b,b+segments,a+segments))
 jl=joint_loops or {}
 if any(not 1<=int(k)<len(c)-1 for k in jl.values()):raise ValueError('joint loop index')
 # Open ends are deliberate for a sleeve/limb patch. UV seam needs per-corner seam duplication in downstream unwrapping.
 out=obj(root,output,v,f)
 return {'pass':max(gaps)<=max_radial_gap,'mesh':out,'source_sha256':digest(safe(root,source)),'quad_faces':len(f),'joint_loops':{n:list(range(int(k)*segments,(int(k)+1)*segments)) for n,k in jl.items()},'max_radial_ambiguity_m':max(gaps),'boundary_edges':2*segments,'scope':'authored single nonbranching anatomical limb topology, open end rings; no face/hand/body template automation'}
def sew_patterns(root,panels,seams,colliders,output,steps=48,iterations=14,dt=1/48,gravity=(0,0,-9.81),seam_tolerance=.006):
 """Explicit flat 2D patterns and 3D initial placement. Position-based stretch/seam, ellipsoid collision.
 Output separate sewn panels with per-panel UVs, seam pairs retained in report."""
 if not 2<=len(panels)<=12 or not 1<=steps<=150 or not 2<=iterations<=30 or not 0<dt<=.05:raise ValueError('budget')
 V=[];UV=[];F=[];edges=[];rest=[];pins=[];offset={}
 for p in panels:
  a=arr(p['pattern']);x=arr(p['initial'],(len(a),3));faces=np.asarray(p['faces'],int)
  if a.ndim!=2 or a.shape[1]!=2 or faces.ndim!=2 or faces.shape[1]!=3 or np.any(faces<0) or np.any(faces>=len(a)) or p['id'] in offset:raise ValueError('panel')
  off=len(V);offset[p['id']]=(off,len(a));V.extend(x);UV.extend(a);F.extend(faces+off)
  E=set(tuple(sorted([int(f[i]),int(f[(i+1)%3])])) for f in faces for i in range(3))
  for i,j in E:edges.append((off+i,off+j));rest.append(np.linalg.norm(a[i]-a[j]))
  # Check each original local index before shifting it into the combined mesh.
  local=p.get('pins',())
  if isinstance(local,(str,bytes,dict)):raise ValueError('panel pins')
  try:local=iter(local)
  except TypeError:raise ValueError('panel pins') from None
  for i in local:
   if isinstance(i,(bool,np.timedelta64)) or not isinstance(i,(int,np.integer)) or not 0<=i<len(a):raise ValueError('panel pin index')
   pins.append(off+int(i))
 if len(V)>2500 or len(set(pins))!=len(pins) or min(rest)<=1e-7 or any(i<0 or i>=len(V) for i in pins):raise ValueError('pattern budget')
 x=np.asarray(V,float);orig=x.copy();vel=np.zeros_like(x);inv=np.ones(len(x));inv[pins]=0
 pairs=[]
 for q in seams:
  a,n=offset[q['a']];b,m=offset[q['b']]
  for i,j in q['pairs']:
   if not 0<=i<n or not 0<=j<m:raise ValueError('seam index')
   pairs.append((a+i,b+j))
 if not pairs:raise ValueError('seams required')
 E=np.asarray(edges,int);L=np.asarray(rest);S=np.asarray(pairs,int)
 g=arr(gravity,(3,));cs=[(arr(q['center'],(3,)),arr(q['radii'],(3,)),float(q.get('clearance',.003))) for q in colliders]
 if any(np.any(r<=0) or m<0 for c,r,m in cs):raise ValueError('collider')
 def project_pairs(e,l,weight):
  a,b=e.T;delta=x[b]-x[a];length=np.linalg.norm(delta,axis=1);den=inv[a]+inv[b];ok=(den>0)&(length>1e-10)
  corr=np.zeros_like(delta);corr[ok]=delta[ok]*((length[ok]-l[ok])/length[ok]/den[ok])[:,None]
  move=np.zeros_like(x);count=np.zeros(len(x));np.add.at(move,a,corr*inv[a,None]);np.add.at(move,b,-corr*inv[b,None]);np.add.at(count,a,inv[a]);np.add.at(count,b,inv[b]);x[:]+=weight*move/np.maximum(count[:,None],1)
 def collision():
  for c,r,margin in cs:
   rad=r+margin;d=x-c;q=np.linalg.norm(d/rad,axis=1);bad=(q<1)&(inv>0)
   if np.any(q[bad]<1e-9):raise ValueError('collider center')
   x[bad]=c+d[bad]/q[bad,None]
 for _ in range(steps):
  prev=x.copy();vel=.94*vel+g*dt;x+=vel*dt*inv[:,None]
  for it in range(iterations):
   project_pairs(E,L,.9);project_pairs(S,np.zeros(len(S)),1.0);collision();x[pins]=orig[pins]
  vel=(x-prev)/dt
 seam=np.linalg.norm(x[S[:,0]]-x[S[:,1]],axis=1);strain=np.linalg.norm(x[E[:,0]]-x[E[:,1]],axis=1)/L
 penetration=max([float(np.maximum(0,1-np.linalg.norm((x-c)/(r+m),axis=1)).max()) for c,r,m in cs] or [0.])
 res=obj(root,output,x,F,UV)
 return {'pass':bool(np.isfinite(x).all() and seam.max()<=seam_tolerance and penetration<=1e-4 and strain.max()<=1.4 and strain.min()>=.6),'mesh':res,'panels':list(offset),'seam_pairs':S.tolist(),'max_seam_gap_m':float(seam.max()),'strain_range':[float(strain.min()),float(strain.max())],'max_normalized_penetration':penetration,'scope':'authored triangulated panels, PBD stretch/seam, analytic ellipsoid collision; no self-collision, bending calibration, welded garment or arbitrary tailoring'}
def inverse_dynamics_planar(angles,lengths,masses,com_fraction,inertia,root_xy,external_forces,fps=24,gravity=9.81):
 """Planar serial chain Newton-Euler net joint moments, known kinematics and distal external force.
 Coordinates x,z; angles relative from +x, N and N*m."""
 q=arr(angles);n=q.shape[1] if q.ndim==2 else 0
 L=arr(lengths,(n,));m=arr(masses,(n,));c=arr(com_fraction,(n,));I=arr(inertia,(n,));r=arr(root_xy,(len(q),2));F=arr(external_forces,(len(q),2))
 if not 3<=len(q)<=10000 or not 1<=n<=20 or np.any(L<=0) or np.any(m<=0) or np.any(I<0) or np.any((c<0)|(c>1)) or not 1<=fps<=240:raise ValueError('dynamics inputs')
 a=np.cumsum(q,axis=1);direc=np.stack([np.cos(a),np.sin(a)],axis=-1);joint=np.concatenate([r[:,None,:],r[:,None,:]+np.cumsum(direc*L[None,:,None],axis=1)],axis=1)
 cm=joint[:,:n]+direc*(L*c)[None,:,None]
 acc=np.gradient(np.gradient(cm,1/fps,axis=0,edge_order=2),1/fps,axis=0,edge_order=2);alpha=np.gradient(np.gradient(a,1/fps,axis=0,edge_order=2),1/fps,axis=0,edge_order=2)
 force=m[None,:,None]*(acc-np.array([0,-gravity]));torque=np.zeros((len(q),n));cross=lambda x,y:x[...,0]*y[...,1]-x[...,1]*y[...,0]
 for i in range(n):
  torque[:,i]=np.sum(I[None,i:]*alpha[:,i:]+cross(cm[:,i:]-joint[:,i,None],force[:,i:]),axis=1)-cross(joint[:,-1]-joint[:,i],F)
 reaction=force.sum(axis=1)-F;com=(cm*m[None,:,None]).sum(axis=1)/m.sum()
 return {'pass':bool(np.isfinite(torque).all()),'torques_Nm':torque.tolist(),'root_reaction_N':reaction.tolist(),'com_xz_m':com.tolist(),'scope':'planar net inverse dynamics with supplied external forces; not muscle forces, full body or validated human gait'}
def bounded_repair(root,reference,candidate,regions,output,steps=8,min_iou=.95,max_mean_delta=5):
 """Explicit per-region appearance correction with bounded color gain; independent holdout excluded.
 Does not mutate source or approve artistic quality."""
 import cv2
 from ark_quality3 import read_rgba,foreground_mask,image_lab,_channel_max
 a=read_rgba(root,reference);b=read_rgba(root,candidate)
 if a.shape!=b.shape or not 1<=steps<=12 or not regions:raise ValueError('input')
 train=[r for r in regions if not r.get('holdout')];held=[r for r in regions if r.get('holdout')]
 if not train or not held:raise ValueError('train and holdout required')
 def metric(im,rs):
  out=[]
  for r in rs:
   x,y,w,h=map(int,r['rect']);aa=a[y:y+h,x:x+w];bb=im[y:y+h,x:x+w];am=foreground_mask(aa);bm=foreground_mask(bb);mask=am&bm
   if not mask.any():raise ValueError('empty overlap')
   de=float(np.linalg.norm(image_lab(aa)[mask]-image_lab(bb)[mask],axis=1).mean());out.append({'id':r['id'],'mean_delta_e':de,'iou':float(mask.sum()/(am|bm).sum())})
  return out
 base=metric(b,train);best=b.copy();score=np.mean([x['mean_delta_e'] for x in base]);history=[]
 # Global RGB channel gain fitted only on training pixels; no painted replacement or reference copying.
 X=[];Y=[]
 for r in train:
  x,y,w,h=map(int,r['rect']);aa=a[y:y+h,x:x+w];bb=b[y:y+h,x:x+w];mask=foreground_mask(aa)&foreground_mask(bb);X.append(bb[mask,:3]);Y.append(aa[mask,:3])
 # Fit in 8-bit-equivalent units so the denominator floor is independent of PNG depth.
 limit=_channel_max(b)
 X=np.concatenate(X).astype(float)/(limit/255);Y=np.concatenate(Y).astype(float)/(_channel_max(a)/255);gain=np.clip((X*Y).sum(0)/np.maximum((X*X).sum(0),1),.5,2.)
 for t in np.linspace(0,1,steps+1)[1:]:
  im=b.copy();im[:,:,:3]=np.clip(b[:,:,:3]*(1+t*(gain-1)),0,limit).astype(b.dtype);s=float(np.mean([r['mean_delta_e'] for r in metric(im,train)]));history.append(s)
  if s<score:score=s;best=im
 out=safe(root,output)
 if out.exists() or out.suffix!='.png':raise ValueError('new output')
 ok,data=cv2.imencode('.png',best)
 with out.open('xb') as f:f.write(data.tobytes())
 after=metric(best,regions);return {'pass':bool(all(r['iou']>=min_iou and r['mean_delta_e']<=max_mean_delta for r in after)),'before':metric(b,regions),'after':after,'candidate_scores':history,'output':{'file':output,'sha256':digest(out)},'scope':'bounded image-level diagnostic color correction with independent held-out ROI; NOT 3D semantic repair'}
