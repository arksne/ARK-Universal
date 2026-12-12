"""Explicit visual measurements, no semantic recognition or neural model."""
import cv2,numpy as np,hashlib
from pathlib import Path
def safe(root,name):
 p=(Path(root)/name).resolve()
 if not p.is_relative_to(Path(root).resolve()):raise ValueError('path outside job root')
 return p
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def image(root,n,gray=False):
 p=safe(root,n)
 a=cv2.imdecode(np.fromfile(p,dtype=np.uint8),cv2.IMREAD_GRAYSCALE if gray else cv2.IMREAD_COLOR)
 if a is None or a.shape[0]*a.shape[1]>8_000_000:raise ValueError('image invalid or over budget')
 return a
def write_png(root,n,a):
 p=safe(root,n)
 if p.suffix.lower()!='.png' or p.exists():raise ValueError('new png required')
 ok,data=cv2.imencode('.png',a)
 if not ok:raise ValueError('encoding failed')
 with p.open('xb') as f:f.write(data.tobytes())
 return {'file':n,'sha256':digest(p)}
def reference_segment(root,source,rect,mask_output,iterations=4,foreground=None,background=None):
 a=image(root,source);h,w=a.shape[:2]
 x,y,rw,rh=map(int,rect)
 if not (0<=x<x+rw<=w and 0<=y<y+rh<=h and rw*rh<w*h and 1<=iterations<=10):raise ValueError('invalid ROI')
 m=np.zeros((h,w),np.uint8);m[y:y+rh,x:x+rw]=cv2.GC_PR_FGD
 for pts,label in [(foreground or [],cv2.GC_FGD),(background or [],cv2.GC_BGD)]:
  for px,py in pts:
   if not 0<=px<w or not 0<=py<h:raise ValueError('seed outside')
   cv2.circle(m,(px,py),3,label,-1)
 cv2.grabCut(a,m,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),iterations,cv2.GC_INIT_WITH_MASK)
 b=(m==cv2.GC_FGD)|(m==cv2.GC_PR_FGD)
 return {'pass':bool(b.any() and not b.all()),'coverage':float(b.mean()),'mask':write_png(root,mask_output,b.astype(np.uint8)*255),'source_sha256':digest(safe(root,source)),'scope':'seeded GrabCut, not semantic segmentation'}
def masks(root,reference,candidate):
 a=image(root,reference,True)>127;b=image(root,candidate,True)>127
 if a.shape!=b.shape or not a.any() or not b.any():raise ValueError('nonempty aligned masks required')
 return a,b
def metric(a,b):
 def edge(x):return x&~cv2.erode(x.astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
 ea,eb=edge(a),edge(b)
 if not ea.any() or not eb.any():raise ValueError('mask edge empty')
 da=cv2.distanceTransform((~ea).astype(np.uint8),cv2.DIST_L2,5);db=cv2.distanceTransform((~eb).astype(np.uint8),cv2.DIST_L2,5)
 errors=np.r_[da[eb],db[ea]]
 return {'iou':float((a&b).sum()/(a|b).sum()),'edge_p95_px':float(np.percentile(errors,95)),'edge_mean_px':float(errors.mean()),'missing_pixels':int((a&~b).sum()),'extra_pixels':int((b&~a).sum())}
def compare_view(root,reference,candidate,min_iou=.90,max_edge_px=4,overlay=None):
 a,b=masks(root,reference,candidate);r=metric(a,b)
 r.update(pass_=r['iou']>=min_iou and r['edge_p95_px']<=max_edge_px);r['pass']=r.pop('pass_')
 r['reference_sha256']=digest(safe(root,reference));r['candidate_sha256']=digest(safe(root,candidate))
 if overlay:
  rgb=np.zeros((*a.shape,3),np.uint8);rgb[a&b]=(110,150,110);rgb[a&~b]=(20,40,230);rgb[b&~a]=(230,140,20)
  r['overlay']=write_png(root,overlay,rgb)
 return r
def compare_multiview(root,views,required,min_iou=.9,max_edge_px=4):
 ids=[v['id'] for v in views]
 if not required or len(set(ids))!=len(ids) or len(views)>20:raise ValueError('view ids')
 missing=sorted(set(required)-set(ids));r=[]
 for v in views:
  result=compare_view(root,v['reference'],v['candidate'],v.get('min_iou',min_iou),v.get('max_edge_px',max_edge_px),v.get('overlay'))
  r.append({'id':v['id'],**result})
 return {'pass':not missing and all(x['pass'] for x in r),'missing_views':missing,'views':r,'scope':'aligned binary masks; no semantic or artistic approval'}
def fit_ellipsoid_views(root,views,initial_axes,bounds,mesh_output,max_evaluations=100,min_iou=.9,max_edge_px=4):
 """Fit explicit orthographic masks from two or three perpendicular axes. No camera inference."""
 from scipy.optimize import differential_evolution
 import trimesh
 p=safe(root,mesh_output)
 if p.exists() or p.suffix.lower()!='.ply':raise ValueError('new ply required')
 axes=np.asarray(initial_axes,float);bounds=np.asarray(bounds,float)
 if axes.shape!=(3,) or bounds.shape!=(3,2) or np.any(bounds<=0) or np.any(bounds[:,1]<=bounds[:,0]) or np.any(axes<bounds[:,0]) or np.any(axes>bounds[:,1]) or not 20<=max_evaluations<=500:raise ValueError('fit bounds')
 pairs={'XY':(0,1),'XZ':(0,2),'YZ':(1,2)};data=[]
 for v in views:
  a=image(root,v['reference'],True)>127
  cx,cy=v['center_px'];scale=float(v['pixels_per_m'])
  if v['plane'] not in pairs or scale<=0 or not a.any() or a.size>1_000_000:raise ValueError('view calibration')
  y,x=np.ogrid[:a.shape[0],:a.shape[1]]
  data.append((v,a,(x-cx)/scale,(y-cy)/scale,pairs[v['plane']]))
 if len({v['plane'] for v,*_ in data})<2 or len(data)>6:raise ValueError('independent orthographic axes required')
 def mask_for(row,z):
  v,a,x,y,(i,j)=row
  return (x/z[i])**2+(y/z[j])**2<=1
 def cost(z):
  return float(np.mean([1-(a&mask_for(row,z)).sum()/(a|mask_for(row,z)).sum() for row in data for a in [row[1]]]))
 initial=cost(axes)
 # population size 5 => 15 evals per generation, bounded; no unbounded polish
 res=differential_evolution(cost,bounds.tolist(),seed=19,popsize=5,maxiter=max(0,max_evaluations//15-1),polish=False,x0=axes)
 best=res.x if res.fun<initial else axes
 reports=[]
 for row in data:
  v,a,*_=row;b=mask_for(row,best);r=metric(a,b);r['id']=v['plane'];r['pass']=r['iou']>=min_iou and r['edge_p95_px']<=max_edge_px
  if 'candidate_output' in v:r['candidate']=write_png(root,v['candidate_output'],b.astype(np.uint8)*255)
  reports.append(r)
 m=trimesh.creation.icosphere(subdivisions=4);m.vertices*=best
 with p.open('xb') as f:f.write(m.export(file_type='ply'))
 return {'pass':all(r['pass'] for r in reports),'before_mean_iou':1-initial,'after_mean_iou':1-cost(best),'axes_m':best.tolist(),'evaluations':int(res.nfev),'mesh':{'file':mesh_output,'sha256':digest(p)},'views':reports,'scope':'calibrated ellipsoid parameter search; not arbitrary semantic repair'}

def _render_foreground(rgba,threshold=127):
 """Compare alpha in 8-bit bins, preserving the caller's strict cutoff."""
 alpha=rgba[:,:,3]
 if alpha.dtype==np.uint16:alpha=alpha>>8
 elif alpha.dtype!=np.uint8:raise ValueError('render requires unsigned 8- or 16-bit channels')
 return alpha>threshold

def render_mask(root,source,mask_output,alpha_threshold=127):
 p=safe(root,source);a=cv2.imdecode(np.fromfile(p,dtype=np.uint8),cv2.IMREAD_UNCHANGED)
 if a is None or a.ndim!=3 or a.shape[2]!=4 or a.shape[0]*a.shape[1]>8_000_000 or not 1<=alpha_threshold<=254:raise ValueError('RGBA render required')
 m=_render_foreground(a,alpha_threshold)
 return {'pass':bool(m.any() and not m.all()),'source_sha256':digest(p),'mask':write_png(root,mask_output,m.astype(np.uint8)*255),'coverage':float(m.mean())}

def render_fidelity(root,asset,render_manifest,views,required,holdout,min_iou=.94,max_edge_px=4):
 """Validate exact saved asset and generated renders against external calibrated masks."""
 import json
 ap=safe(root,asset);h=digest(ap);manifest=json.loads(safe(root,render_manifest).read_text(encoding='utf-8-sig'))
 if manifest.get('pass') is not True or manifest.get('source_sha256')!=h:raise ValueError('unbound render manifest')
 records={}
 for record in manifest['views']:
  view_id=record['id']
  if view_id in records:raise ValueError(f'duplicate render manifest view id: {view_id}')
  records[view_id]=record
 ids=[x['id'] for x in views]
 if not required or not holdout or not set(holdout)<=set(required) or len(set(ids))!=len(ids) or not set(required)<=set(ids):raise ValueError('required views and declared holdout')
 rows=[]
 for v in views:
  rec=records[v['id']];p=safe(root,rec['file'])
  if digest(p)!=rec['sha256'] or rec.get('asset_sha256')!=h:raise ValueError('stale render')
  a=cv2.imdecode(np.fromfile(p,dtype=np.uint8),cv2.IMREAD_UNCHANGED)
  b=image(root,v['reference'],True)>127
  if a is None or a.ndim!=3 or a.shape[2]!=4 or a.shape[:2]!=b.shape:raise ValueError('aligned RGBA reference required')
  r=metric(b,_render_foreground(a));r.update(id=v['id'],holdout=v['id'] in holdout,render_sha256=rec['sha256'],reference_sha256=digest(safe(root,v['reference'])))
  r['pass']=r['iou']>=v.get('min_iou',min_iou) and r['edge_p95_px']<=v.get('max_edge_px',max_edge_px);rows.append(r)
 return {'pass':all(r['pass'] for r in rows),'source_sha256':h,'views':rows,'scope':'exact render hash and aligned masks; caller-declared holdout, not automated camera or provenance verification'}
