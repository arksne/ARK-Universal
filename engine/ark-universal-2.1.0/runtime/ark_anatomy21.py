"""Pinned local neural landmarks and photo-conditioned anatomical mesh fitting.
Single view: estimated shape, not metric scan or identity recognition."""
from pathlib import Path
import sys,json,time,math
import numpy as np,cv2
from scipy.spatial.transform import Rotation
from scipy.sparse import coo_matrix,diags
from ark_visual import safe,digest
from ark_complete21 import obj
ROOT=Path(__file__).resolve().parents[1]
PINS={'pose_landmarker_full.task':'5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1','face_landmarker.task':'64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff','canonical_face_model.obj':'8bac80443397e113f41a8b565ea72c59390bc031d9defab289dbA7bc0c54e618'.lower()}
NAMES=['nose','left_eye_inner','left_eye','left_eye_outer','right_eye_inner','right_eye','right_eye_outer','left_ear','right_ear','mouth_left','mouth_right','left_shoulder','right_shoulder','left_elbow','right_elbow','left_wrist','right_wrist','left_pinky','right_pinky','left_index','right_index','left_thumb','right_thumb','left_hip','right_hip','left_knee','right_knee','left_ankle','right_ankle','left_heel','right_heel','left_foot_index','right_foot_index']
CONN=[(11,12),(11,13),(13,15),(12,14),(14,16),(11,23),(12,24),(23,24),(23,25),(25,27),(24,26),(26,28),(27,29),(29,31),(28,30),(30,32),(15,19),(16,20),(0,7),(0,8)]
def model(n):
 p=ROOT/'models'/n
 if digest(p)!=PINS[n]:raise ValueError('model hash mismatch '+n)
 return p
def modules():
 sys.path.append(str(ROOT/'vendor_anatomy'))
 import mediapipe as mp
 from mediapipe.tasks.python import vision,BaseOptions
 return mp,vision,BaseOptions
def image(root,n):
 a=cv2.imdecode(np.fromfile(safe(root,n),dtype=np.uint8),cv2.IMREAD_COLOR)
 if a is None or a.size>24_000_000:raise ValueError('image')
 return a
def png(root,n,a):
 p=safe(root,n)
 if p.exists() or p.suffix!='.png':raise ValueError('new png')
 ok,d=cv2.imencode('.png',a)
 if not ok:raise ValueError('encode')
 with p.open('xb') as f:f.write(d.tobytes())
 return {'file':n,'sha256':digest(p)}
def pose(a):
 mp,v,B=modules();t=time.perf_counter()
 op=v.PoseLandmarkerOptions(base_options=B(model_asset_path=str(model('pose_landmarker_full.task'))),num_poses=1,output_segmentation_masks=True,min_pose_detection_confidence=.6,min_pose_presence_confidence=.6)
 with v.PoseLandmarker.create_from_options(op) as d:r=d.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=cv2.cvtColor(a,cv2.COLOR_BGR2RGB)))
 if len(r.pose_landmarks)!=1 or len(r.segmentation_masks)!=1:raise ValueError('one confident person required')
 conv=lambda k:np.array([[x.x,x.y,x.z,x.visibility,x.presence] for x in k])
 l=conv(r.pose_landmarks[0]);w=conv(r.pose_world_landmarks[0]);mask=np.squeeze(r.segmentation_masks[0].numpy_view().copy())>.5
 if l.shape!=(33,5) or w.shape!=(33,5) or not np.isfinite(l).all() or not np.isfinite(w).all() or min(l[[11,12,13,14,15,16,23,24,25,26,27,28],3].min(),l[[11,12,13,14,15,16,23,24,25,26,27,28],4].min())<.65:raise ValueError('low confidence major joints')
 return l,w,mask,time.perf_counter()-t
def anatomy_detect(root,photo,mask_output,overlay_output):
 a=image(root,photo);l,w,mask,t=pose(a);h,ww=a.shape[:2];xy=l[:,:2]*[ww,h];im=a.copy()
 for i,j in CONN:cv2.line(im,tuple(np.rint(xy[i]).astype(int)),tuple(np.rint(xy[j]).astype(int)),(0,220,120),2,cv2.LINE_AA)
 for i,q in enumerate(xy):
  if l[i,3]>.65:cv2.circle(im,tuple(np.rint(q).astype(int)),3,(0,100,255),-1)
 return {'pass':True,'photo_sha256':digest(safe(root,photo)),'model_sha256':PINS['pose_landmarker_full.task'],'seconds':t,'landmarks':{n:{'pixel':xy[i].tolist(),'world_estimate_m':w[i,:3].tolist(),'visibility':float(l[i,3]),'presence':float(l[i,4])} for i,n in enumerate(NAMES)},'mask':png(root,mask_output,np.uint8(mask)*255),'overlay':png(root,overlay_output,im),'scope':'learned 33 body landmarks and visible person mask, no internal muscle/bone imaging'}
def face_sculpt(root,photo,output,overlay_output,landmarks_output,face_width_m=.145):
 if not .08<=face_width_m<=.22:raise ValueError('authored face width range')
 a=image(root,photo);h,w=a.shape[:2];mp,v,B=modules();t=time.perf_counter()
 opt=v.FaceLandmarkerOptions(base_options=B(model_asset_path=str(model('face_landmarker.task'))),num_faces=1,min_face_detection_confidence=.65,min_face_presence_confidence=.65,output_face_blendshapes=True)
 with v.FaceLandmarker.create_from_options(opt) as detector:r=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=cv2.cvtColor(a,cv2.COLOR_BGR2RGB)))
 if len(r.face_landmarks)!=1:raise ValueError('one confident visible face required')
 l=np.array([[x.x*w,x.y*h,x.z*w] for x in r.face_landmarks[0]],float)
 if l.shape!=(478,3) or not np.isfinite(l).all():raise ValueError('face inference')
 # Use official canonical connectivity, omit iris vertices (not part of canonical surface).
 f=[];vc=0
 for line in model('canonical_face_model.obj').read_text(encoding='utf8').splitlines():
  if line.startswith('v '):vc+=1
  if line.startswith('f '):f.append(tuple(int(x.split('/')[0])-1 for x in line.split()[1:]))
 if vc!=468 or max(max(x) for x in f)>=468:raise ValueError('canonical topology')
 face=l[:468];mid=(face[234]+face[454])/2;span=np.linalg.norm(face[234,:2]-face[454,:2]);scale=face_width_m/span
 # Camera looking from -Y; network negative depth closer to camera. X horizontal; Z up.
 verts=(face-mid)*[scale,-scale,scale];verts=verts[:,[0,2,1]]
 # Fix winding based on front normals, preserve canonical connectivity.
 F=np.array(f,int);p=verts[F];normal=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])
 if np.median(normal[:,1])>0:F=F[:,::-1]
 uv=np.c_[face[:,0]/w,1-face[:,1]/h];mesh=obj(root,output,verts,F,uv)
 im=a.copy()
 for tri in F:cv2.polylines(im,[np.rint(face[tri,:2]).astype(np.int32)],True,(0,210,140),1,cv2.LINE_AA)
 path=safe(root,landmarks_output)
 with path.open('x',encoding='utf8') as ff:json.dump({'points_px_depth':l.tolist(),'blendshapes':{x.category_name:x.score for x in r.face_blendshapes[0]}},ff,indent=2)
 return {'pass':True,'photo_sha256':digest(safe(root,photo)),'model_sha256':PINS['face_landmarker.task'],'landmarks':len(l),'surface_vertices':468,'triangles':len(F),'mesh':mesh,'overlay':png(root,overlay_output,im),'landmark_file':{'file':landmarks_output,'sha256':digest(path)},'estimated_width_m':face_width_m,'seconds':time.perf_counter()-t,'scope':'visible facial surface with canonical topology and photo UVs, approximate relative depth and authored scale; no complete head, ears, internal anatomy or identity matching'}
def unit(x):return x/max(np.linalg.norm(x),1e-9)
def fit_body_photo(root,photo,template_image,template_geometry,output,fit_data,mask_output,overlay_output,template_ortho_scale=1.95,template_aim_z=.86):
 a=image(root,photo);b=image(root,template_image);l,w,mask,t=pose(a);s,sw,sm,st=pose(b)
 h,ww=a.shape[:2];xy=l[:,:2]*[ww,h];sx=s[:,:2]*b.shape[1::-1];g=json.loads(safe(root,template_geometry).read_text(encoding='utf8'));V=np.array(g['vertices'],float);F=g['faces']
 if len(V)>100000 or not len(F):raise ValueError('template budget')
 # Source 2D projected landmarks map into known orthographic template coordinates.
 if b.shape[0]!=b.shape[1]:raise ValueError('square calibrated template render required')
 S=np.c_[(s[:,0]-.5)*template_ortho_scale,np.zeros(33),template_aim_z+(.5-s[:,1])*template_ortho_scale]
 # Source depth is an anatomical prior, not unreliable monocular template depth.
 S[0,1]=-.08;S[[31,32],1]=-.07
 S[[15,16,17,18,19,20,21,22],1]=-.015
 S[[29,30],1]=.025
 # Estimate pixels/metre from torso; target image position kept independent of inferred depth.
 torso=lambda q:(q[11]+q[12]-q[23]-q[24])/2
 ppm=np.linalg.norm(torso(xy))/np.linalg.norm(torso(S));origin=(xy[23]+xy[24])/2
 T=np.c_[(xy[:,0]-origin[0])/ppm,(w[:,2]-np.mean(w[[23,24],2]))*.6,-(xy[:,1]-origin[1])/ppm]
 # Fit pose & segment lengths. Named skeleton, automatically inferred target joints.
 def augment(x):
  hips=(x[23]+x[24])/2;shoulders=(x[11]+x[12])/2;ears=(x[7]+x[8])/2
  neck=shoulders+.18*(ears-shoulders);head=ears+.2*(ears-neck)
  palmL=(x[17]+x[19]+x[21])/3;palmR=(x[18]+x[20]+x[22])/3
  return np.vstack([x,hips,shoulders,neck,head,palmL,palmR])
 S=augment(S);T=augment(T)
 bones=[('pelvis',33,34),('neck',34,35),('head',35,36),('clavicle.L',34,11),('clavicle.R',34,12),('hip.L',33,23),('hip.R',33,24),('upper_arm.L',11,13),('forearm.L',13,15),('hand.L',15,37),('upper_arm.R',12,14),('forearm.R',14,16),('hand.R',16,38),('thigh.L',23,25),('shin.L',25,27),('foot.L',27,31),('thigh.R',24,26),('shin.R',26,28),('foot.R',28,32)]
 edges=np.unique(np.array([tuple(sorted((f[i],f[(i+1)%len(f)]))) for f in F for i in range(len(f))],int),axis=0)
 # Geodesic-ish weights: distances to source segments, top 3, then graph diffusion. Preserve original topology.
 distances=[];trans=[];widths=[]
 def rot(a,b):
  a=unit(a);b=unit(b);c=np.cross(a,b);sn=np.linalg.norm(c);co=np.clip(a@b,-1,1)
  if sn<1e-7:
   if co>0:return np.eye(3)
   axis=unit(np.cross(a,np.eye(3)[np.argmin(abs(a))]));return Rotation.from_rotvec(axis*np.pi).as_matrix()
  return Rotation.from_rotvec(c/sn*np.arctan2(sn,co)).as_matrix()
 for name,i,k in bones:
  A=S[i];B=S[k];C=T[i];D=T[k];u=unit(B-A);v=unit(D-C);ll=np.linalg.norm(B-A);tl=np.linalg.norm(D-C)
  if min(ll,tl)<.005:raise ValueError('degenerate '+name)
  q=V-A;f=np.clip(q@u/ll,0,1);distance=np.linalg.norm(q-f[:,None]*(B-A),axis=1)
  if name=='head':
   distance=np.where(V[:,2]>S[35,2],distance*.35,distance+np.maximum(0,S[35,2]-V[:,2]))
  distances.append(distance)
  along=(q@u)[:,None]*u;rad=q-along;R=rot(u,v)
  # Preserve the head as a rigid anatomical region; infer orientation from ears and nose.
  if name=='head':
   def frame(x):
    right=unit(x[7]-x[8]);forward=x[0]-(x[7]+x[8])/2;forward=unit(forward-right*(forward@right))
    up=unit(np.cross(forward,right))
    if up[2]<0:up=-up
    forward=unit(np.cross(right,up))
    return np.stack([right,forward,up],axis=1)
   # Source forward is known from calibrated template front view.
   rt=frame(T);rs=np.array([[1.,0,0],[0,-1,0],[0,0,1.]])
   # Both frames must share handedness; use a proper rotation.
   if np.linalg.det(rt)*np.linalg.det(rs)<0:rt[:,1]*=-1
   R=rt@rs.T
   trans.append(((V-(S[7]+S[8])/2)@R.T+(T[7]+T[8])/2,np.zeros_like(V),name))
  elif name=='pelvis':
   sh=unit(S[11]-S[12]);th=unit(T[11]-T[12]);su=unit(S[34]-S[33]);tu=unit(T[34]-T[33])
   def torso_frame(x,z):
    x=unit(x-z*(x@z));y=unit(np.cross(z,x));return np.stack([x,y,z],axis=1)
   U=torso_frame(sh,su);Q=torso_frame(th,tu);local=(V-S[33])@U
   shoulder_scale=np.linalg.norm(T[11]-T[12])/np.linalg.norm(S[11]-S[12]);hip_scale=np.linalg.norm(T[23]-T[24])/np.linalg.norm(S[23]-S[24])
   t0=np.clip(local[:,2]/ll,0,1);local[:,0]*=np.clip(hip_scale+(shoulder_scale-hip_scale)*t0,.65,1.35);local[:,1]*=.9;local[:,2]*=tl/ll
   trans.append((T[33]+local@Q.T,np.zeros_like(V),name))
  elif name.startswith(('hand','foot')):
   # Keep hand pose rigid relative to forearm; fingertip landmarks are not sufficient to articulate fingers.
   if name.startswith('hand'):
    prev=13 if name.endswith('.L') else 14
    R=rot(S[i]-S[prev],T[i]-T[prev])
   trans.append((C+q@R.T,np.zeros_like(V),name))
  else:trans.append((C+(along*(tl/ll)+rad)@R.T,(rad@R.T),name))
 D=np.array(distances).T;W=np.zeros_like(D)
 # Source anatomical region gates. These are template-local and do not follow target pose.
 def smooth(t):
  t=np.clip(t,0,1);return t*t*(3-2*t)
 x=V[:,0];z=V[:,2];hip=S[33,2];shoulder=S[34,2];neck=S[35,2]
 # At hip height hands are far lateral; do not classify outer hips as arms.
 torso_width=np.interp(z,[hip-.18,hip,hip+.20,shoulder-.12,shoulder,shoulder+.10],[.32,.29,.225,.165,.14,.18])
 arm=smooth((abs(x)-torso_width)/.075)*smooth((shoulder+.10-z)/.075)*smooth((z-(hip-.18))/.055)
 leg=smooth((hip+.055-z)/.15)*(1-arm)
 head=smooth((z-(neck+.015))/.085)*(1-arm)*(1-leg)
 neckw=smooth((z-(shoulder-.025))/.09)*(1-head)*(1-arm)*(1-leg)
 torso=np.maximum(0,1-arm-leg-head-neckw)
 index={n:i for i,(n,_,_) in enumerate(bones)}
 W[:,index['pelvis']]=torso
 W[:,index['neck']]=neckw
 W[:,index['head']]=head
 for side,sign in [('L',1),('R',-1)]:
  sidew=smooth((sign*x+.012)/.024)
  for total,parts in [(arm,['upper_arm','forearm','hand']),(leg,['thigh','shin','foot'])]:
   ids=[index[n+'.'+side] for n in parts];localw=1/np.maximum(D[:,ids],.018)**5;localw/=localw.sum(axis=1,keepdims=True)
   W[:,ids]=localw*(total*sidew)[:,None]
 W/=np.maximum(W.sum(axis=1,keepdims=True),1e-9)
 ii,jj=edges.T;A=coo_matrix((np.ones(len(ii)*2),(np.r_[ii,jj],np.r_[jj,ii])),shape=(len(V),len(V))).tocsr();degree=np.asarray(A.sum(axis=1)).ravel()
 for _ in range(3):W=.8*W+.2*(A@W)/np.maximum(degree[:,None],1)
 W/=W.sum(axis=1,keepdims=True)
 # infer local silhouette radius from cross-sections perpendicular to target segment, only for exposed limb middle.
 def width(name,i,k):
  if not any(x in name for x in ['upper_arm','forearm','thigh','shin']):return 1.
  r=[]
  for t0 in [.35,.5,.65]:
   a=(1-t0)*S[i]+t0*S[k];u=unit(S[k]-S[i]);normal=unit(np.cross([0,1,0],u))
   near=abs((V-a)@u)<.025
   if near.sum()<4:continue
   vals=(V[near]-a)@normal;source_rad=np.percentile(abs(vals[abs(vals)<.13]),85) if np.any(abs(vals)<.13) else 0
   p=(1-t0)*xy[i]+t0*xy[k];perp=unit(np.array([-(xy[k]-xy[i])[1],(xy[k]-xy[i])[0]]))
   if source_rad<.005:continue
   lens=[]
   for sign in [-1,1]:
    end=0
    for step in range(1,100):
     q=np.rint(p+perp*step*sign).astype(int)
     if not (0<=q[0]<ww and 0<=q[1]<h and mask[q[1],q[0]]):break
     end=step
    lens.append(end)
   if min(lens)>1 and max(lens)/min(lens)<3:r.append((sum(lens)/2/ppm)/source_rad)
  return float(np.clip(np.median(r),.65,1.35)) if r else 1.
 width_factors=[width(n,i,k) for n,i,k in bones]
 # Render 2D masks from geometry, fit width candidates, keep target silhouette only as training evidence.
 def proj(v):return np.c_[v[:,0]*ppm+origin[0],origin[1]-v[:,2]*ppm]
 def raster(v):
  u=np.rint(proj(v)).astype(np.int32);m=np.zeros((h,ww),np.uint8)
  for f in F:cv2.fillConvexPoly(m,u[f],1)
  return m.astype(bool)
 def score(m):return float((m&mask).sum()/max(1,(m|mask).sum()))
 def candidate(strength):
  return sum(W[:,i,None]*(tr[0]+tr[1]*(width_factors[i]-1)*strength) for i,tr in enumerate(trans))
 posed=candidate(0);base_iou=score(raster(posed));best=posed;best_iou=base_iou;trials=[]
 for amount in [.35,.7,1.0]:
  v=candidate(amount);iou=score(raster(v));trials.append({'width_strength':amount,'iou':iou})
  if iou>best_iou:best_iou=iou;best=v
 # Conservative Laplacian silhouette refinement on boundary-near vertices, bounded 12mm.
 current=best.copy();boundary=cv2.findContours(np.uint8(mask),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0];boundary=np.concatenate(boundary).reshape(-1,2)
 from scipy.spatial import cKDTree
 tree=cKDTree(boundary);best_start=best.copy()
 for step in range(4):
  rm=raster(current);bd=cv2.findContours(np.uint8(rm),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0]
  if not bd:break
  bt=cKDTree(np.concatenate(bd).reshape(-1,2));px=proj(current);dist,_=bt.query(px);near=dist<2.5;dd,idx=tree.query(px)
  delta=np.zeros_like(current);vec=(boundary[idx]-px)/ppm;vec=np.clip(vec,-.012,.012);delta[near,0]=vec[near,0];delta[near,2]=-vec[near,1]
  for _ in range(3):delta=.6*delta+.4*(A@delta)/np.maximum(degree[:,None],1)
  trial=current+.5*delta;offset=trial-best_start;ll=np.linalg.norm(offset,axis=1);trial=best_start+offset*np.minimum(1,.025/np.maximum(ll,1e-9))[:,None]
  iou=score(raster(trial));trials.append({'refine':step,'iou':iou})
  if iou>best_iou:best_iou=iou;current=trial
  else:break
 # As-rigid-as-possible shape regularization: preserve local anatomical surface, not only outline.
 from scipy.sparse.linalg import factorized
 rest=V[ii]-V[jj];el=np.linalg.norm(rest,axis=1);ew=np.clip(np.median(el)/np.maximum(el,.0005),.25,5)
 L=coo_matrix((np.r_[ew,ew,-ew,-ew],(np.r_[ii,jj,ii,jj],np.r_[ii,jj,jj,ii])),shape=(len(V),len(V))).tocsr()
 def arap(target,lam,iterations=12):
  weight=lam*np.maximum(np.asarray(L.diagonal()),1)
  solve=factorized((L+diags(weight)).tocsc());x=target.copy()
  for k in range(iterations):
   e=x[ii]-x[jj];cov=np.zeros((len(V),3,3));outer=e[:,:,None]*rest[:,None,:]*ew[:,None,None]
   np.add.at(cov,ii,outer);np.add.at(cov,jj,outer)
   U,_,VT=np.linalg.svd(cov);sign=np.linalg.det(U@VT);U[:,:,2]*=sign[:,None];R=U@VT
   d=np.einsum('nij,nj->ni',(R[ii]+R[jj])*.5,rest)*ew[:,None]
   rhs=weight[:,None]*target;np.add.at(rhs,ii,d);np.add.at(rhs,jj,-d)
   x=np.column_stack([solve(rhs[:,axis]) for axis in range(3)])
  return x
 def quality(x):
  er=np.linalg.norm(x[ii]-x[jj],axis=1)/np.maximum(el,1e-8)
  return float(np.percentile(er,1)),float(np.percentile(er,99))
 choices=[]
 for lam in [.06,.15,.35]:
  candidate_v=arap(current,lam);iou=score(raster(candidate_v));lo,hi=quality(candidate_v)
  trials.append({'arap_lambda':lam,'iou':iou,'edge_p01_p99':[lo,hi]})
  if lo>.25 and hi<2.8 and iou>=.65:choices.append((iou,candidate_v))
 best_iou,best=max(choices,key=lambda x:x[0]-.035*np.log(quality(x[1])[1]/quality(x[1])[0])) if choices else (best_iou,current)
 rm=raster(best);im=a.copy();contours=cv2.findContours(np.uint8(rm),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0];cv2.drawContours(im,contours,-1,(0,220,255),2)
 for i,k in CONN:cv2.line(im,tuple(np.rint(xy[i]).astype(int)),tuple(np.rint(xy[k]).astype(int)),(40,200,80),2)
 ratio=np.linalg.norm(best[ii]-best[jj],axis=1)/np.maximum(np.linalg.norm(V[ii]-V[jj],axis=1),1e-8);mesh=obj(root,output,best,F)
 fp=safe(root,fit_data)
 with fp.open('x',encoding='utf8') as f:json.dump({'vertices':best.tolist(),'source_vertices':V.tolist(),'faces':F,'weights':W.tolist(),'bones':[{'name':n,'head':T[i].tolist(),'tail':T[k].tolist(),'source_head':S[i].tolist(),'source_tail':S[k].tolist()} for n,i,k in bones],'camera':{'pixels_per_m':float(ppm),'origin_px':origin.tolist(),'image_size':[ww,h]},'template_geometry_sha256':digest(safe(root,template_geometry))},f)
 return {'pass':bool(np.isfinite(best).all() and best_iou>=.65 and np.percentile(ratio,99)<2.8 and np.percentile(ratio,1)>.25),'photo_sha256':digest(safe(root,photo)),'template_sha256':digest(safe(root,template_geometry)),'model_sha256':PINS['pose_landmarker_full.task'],'landmarks':33,'bones':len(bones),'vertices':len(best),'faces':len(F),'base_pose_iou':base_iou,'final_iou':best_iou,'width_factors':dict(zip([b[0] for b in bones],width_factors)),'candidates':trials,'edge_ratio_p01_p99':[float(np.percentile(ratio,1)),float(np.percentile(ratio,99))],'mesh':mesh,'fit_data':{'file':fit_data,'sha256':digest(fp)},'mask':png(root,mask_output,np.uint8(mask)*255),'overlay':png(root,overlay_output,im),'scope':'single-view learned landmarks + template pose and bounded silhouette-driven sculpt; inferred hidden shape, no independent view or exact anatomy guarantee'}

def fit_head_photo(root,photo,template_image,template_geometry,output,fit_data,overlay_output,template_ortho_scale=1.95,template_aim_z=.86):
 """Photo-driven complete template head with bounded graph deformation.
 Neural landmark correspondence, front ray intersections, smooth sparse least squares.
 Posterior skull remains the CC0 anatomical prior."""
 import trimesh
 from scipy.sparse.linalg import spsolve
 a=image(root,photo);b=image(root,template_image);h,ww=a.shape[:2];bh,bw=b.shape[:2]
 if bh!=bw:raise ValueError('square template calibration required')
 g=json.loads(safe(root,template_geometry).read_text(encoding='utf8'));V=np.array(g['vertices'],float);F=g['faces'];sel=(V[:,2]>1.39)
 head_faces=[f for f in F if all(sel[i] for i in f)]
 idx=np.unique(np.concatenate(head_faces));H=V[idx].copy();rev={int(i):k for k,i in enumerate(idx)};HF=[[rev[i] for i in f] for f in head_faces]
 tris=np.array([(f[0],f[k],f[k+1]) for f in HF for k in range(1,len(f)-1)],int)
 mesh=trimesh.Trimesh(H,tris,process=False)
 mp,v,B=modules()
 op=v.FaceLandmarkerOptions(base_options=B(model_asset_path=str(model('face_landmarker.task'))),num_faces=1,min_face_detection_confidence=.55,min_face_presence_confidence=.55)
 def infer(det,im):
  rr=det.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)))
  if len(rr.face_landmarks)!=1:raise ValueError('face detection failed')
  hh,w0=im.shape[:2];return np.array([[x.x*w0,x.y*hh,x.z*w0] for x in rr.face_landmarks[0]],float)[:468]
 # Automatic crop of template head, enlarged for detector.
 px=np.c_[(H[:,0]/template_ortho_scale+.5)*bw,(.5-(H[:,2]-template_aim_z)/template_ortho_scale)*bh]
 x0,y0=np.maximum(np.floor(px.min(0)-15).astype(int),0);x1,y1=np.minimum(np.ceil(px.max(0)+15).astype(int),[bw,bh])
 crop=b[y0:y1,x0:x1];zoom=512/max(crop.shape[:2]);crop=cv2.resize(crop,None,fx=zoom,fy=zoom,interpolation=cv2.INTER_CUBIC)
 with v.FaceLandmarker.create_from_options(op) as d:
  target=infer(d,a);source=infer(d,crop)/zoom;source[:,:2]+=[x0,y0]
 # Align target via similarity from stable eye and cheek landmarks, not identity or arbitrary depth.
 stable=[33,263,133,362,234,454,168]
 X=target[stable,:2];Y=source[stable,:2];xm=X.mean(0);ym=Y.mean(0);U,sv,VT=np.linalg.svd((X-xm).T@(Y-ym));R=U@VT
 if np.linalg.det(R)<0:U[:,-1]*=-1;R=U@VT
 scale=float(np.trace(((X-xm)@R).T@(Y-ym))/np.sum((X-xm)**2))
 aligned=(target[:,:2]-xm)@R*scale+ym
 # Exact front ray intersections on template, barycentric surface constraints.
 origin=np.c_[(source[:,0]/bw-.5)*template_ortho_scale,np.full(468,-1.),template_aim_z+(.5-source[:,1]/bh)*template_ortho_scale]
 loc,ray,tri=mesh.ray.intersects_location(origin,np.tile([0.,1.,0.],(468,1)),multiple_hits=False)
 if len(ray)<350:raise ValueError('insufficient face correspondence')
 bary=trimesh.triangles.points_to_barycentric(H[tris[tri]],loc)
 delta=np.c_[(aligned[ray,0]-source[ray,0])*template_ortho_scale/bw,np.zeros(len(ray)),-(aligned[ray,1]-source[ray,1])*template_ortho_scale/bh]
 # Relative neural depth delta, conservative because unknown camera and head anatomy.
 sy=source[:,2]-np.median(source[stable,2]);ty=(target[:,2]-np.median(target[stable,2]))*scale
 delta[:,1]=np.clip((ty[ray]-sy[ray])*template_ortho_scale/bw*.45,-.012,.012)
 delta=np.clip(delta,-.025,.025)
 edges=np.unique(np.array([tuple(sorted((f[i],f[(i+1)%len(f)]))) for f in HF for i in range(len(f))],int),axis=0)
 i,k=edges.T;ew=1/np.maximum(np.linalg.norm(H[i]-H[k],axis=1),.002);ew/=np.median(ew)
 L=coo_matrix((np.r_[ew,ew,-ew,-ew],(np.r_[i,k,i,k],np.r_[i,k,k,i])),shape=(len(H),len(H))).tocsr()
 C=coo_matrix((bary.ravel(),(np.repeat(np.arange(len(ray)),3),tris[tri].ravel())),shape=(len(ray),len(H))).tocsr()
 # Protect neck and back; posterior is not inferred from the frontal photo.
 protection=np.where((H[:,1]>.015)|(H[:,2]<1.43),20.,.12)
 lhs=(L.T@L+.7*L+diags(protection)+15*C.T@C).tocsc();rhs=15*C.T@delta
 disp=np.column_stack([spsolve(lhs,rhs[:,i]) for i in range(3)])
 ll=np.linalg.norm(disp,axis=1);disp*=np.minimum(1,.025/np.maximum(ll,1e-9))[:,None];Q=H+disp
 before=float(np.sqrt(np.mean(np.sum(delta**2,axis=1))));after=float(np.sqrt(np.mean(np.sum((C@disp-delta)**2,axis=1))))
 ratio=np.linalg.norm(Q[i]-Q[k],axis=1)/np.maximum(np.linalg.norm(H[i]-H[k],axis=1),1e-8)
 out=obj(root,output,Q,HF);fp=safe(root,fit_data)
 with fp.open('x',encoding='utf8') as f:json.dump({'vertex_ids':idx.tolist(),'vertices':Q.tolist(),'source_vertices':H.tolist(),'faces':HF,'template_geometry_sha256':digest(safe(root,template_geometry))},f)
 # Show target neural landmarks and corresponding source calibration crop without photo texture baked.
 ov=a.copy()
 for p in target:cv2.circle(ov,tuple(np.rint(p[:2]).astype(int)),1,(0,200,160),-1)
 return {'pass':bool(np.isfinite(Q).all() and after<before*.7 and np.percentile(ratio,1)>.5 and np.percentile(ratio,99)<1.8),'photo_sha256':digest(safe(root,photo)),'template_sha256':digest(safe(root,template_geometry)),'correspondences':len(ray),'vertices':len(Q),'faces':len(HF),'anchor_rms_before_m':before,'anchor_rms_after_m':after,'max_displacement_m':float(np.linalg.norm(disp,axis=1).max()),'edge_ratio_p01_p99':[float(np.percentile(ratio,1)),float(np.percentile(ratio,99))],'mesh':out,'fit_data':{'file':fit_data,'sha256':digest(fp)},'overlay':png(root,overlay_output,ov),'scope':'neural face correspondence, full template head including prior posterior cranium and ears; open neck, unknown rear, not measured likeness or complete scan'}
