"""Calibrated image metrics, not a semantic critic."""
import numpy as np,cv2
from pathlib import Path
def safe(root,name):
 p=(root/name).resolve()
 if not p.is_relative_to(root.resolve()):raise ValueError('outside job root')
 return p
def mask(root,name):
 p=safe(root,name);a=cv2.imread(str(p),cv2.IMREAD_GRAYSCALE)
 if a is None or a.size>16_000_000:raise ValueError('invalid mask')
 return a>127
def silhouette_compare(root,reference,candidate,min_iou=.9):
 a=mask(root,reference);b=mask(root,candidate)
 if a.shape!=b.shape or not (a|b).any():raise ValueError('aligned nonempty masks required')
 iou=float((a&b).sum()/(a|b).sum())
 return {'pass':iou>=min_iou,'iou':iou,'missing_pixels':int((a&~b).sum()),'extra_pixels':int((b&~a).sum()),'scope':'pre-aligned supplied binary masks'}
def landmark_compare(reference,candidate,scale,max_relative=.02):
 a=np.array(reference,float);b=np.array(candidate,float)
 if a.shape!=b.shape or a.ndim!=2 or len(a)==0 or not np.isfinite(a).all() or not np.isfinite(b).all() or scale<=0:raise ValueError('invalid landmarks')
 e=np.linalg.norm(a-b,axis=1)/scale
 return {'pass':bool(e.max()<=max_relative),'max_relative':float(e.max()),'rms_relative':float(np.sqrt(np.mean(e**2))),'errors':e.tolist()}
def depth_compare(reference,candidate,valid=None,max_rmse=.02,min_valid_fraction=.8):
 a=np.asarray(reference,float);b=np.asarray(candidate,float)
 if a.shape!=b.shape or a.size==0:raise ValueError('aligned depth arrays')
 m=np.isfinite(a)&np.isfinite(b)&(a>0)&(b>0)
 if valid is not None:
  v=np.asarray(valid,bool)
  if v.shape!=a.shape:raise ValueError('mask shape')
  m&=v
 if not m.any():raise ValueError('no valid depth')
 d=a[m]-b[m];r=float(np.sqrt(np.mean(d*d)))
 if not 0<min_valid_fraction<=1:raise ValueError('valid fraction threshold')
 return {'pass':r<=max_rmse and m.mean()>=min_valid_fraction,'rmse_m':r,'valid_fraction':float(m.mean()),'max_abs_m':float(np.abs(d).max())}
def optical_flow(root,first,second):
 a=cv2.imread(str(safe(root,first)),0);b=cv2.imread(str(safe(root,second)),0)
 if a is None or b is None or a.shape!=b.shape or a.size>4000000:raise ValueError('image shape/budget')
 flow=cv2.calcOpticalFlowFarneback(a,b,None,.5,3,15,3,5,1.2,0);mag=np.linalg.norm(flow,axis=2)
 return {'pass':True,'median_px':float(np.median(mag)),'p95_px':float(np.percentile(mag,95)),'scope':'2D optical flow, not skeletal pose'}
