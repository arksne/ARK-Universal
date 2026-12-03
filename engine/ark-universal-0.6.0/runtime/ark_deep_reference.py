"""Calibrated image evidence, tracked points and sparse stereo reconstruction."""
import cv2,numpy as np
from ark_quality import req,arr,number,path,sha

def image(root,name):
    p=path(root,name);req(p.stat().st_size<=50_000_000,'image file budget')
    # Decode through numpy for Unicode Windows paths.
    from PIL import Image
    with Image.open(p) as im:
        w,h=im.size;req(16<=w<=8000 and 16<=h<=8000 and w*h<=24_000_000,'image pixel budget')
        im=im.convert('RGB');rgb=np.asarray(im)
    return rgb,p

def reference_scan(root,images):
    req(isinstance(images,list) and 1<=len(images)<=50,'reference count')
    result=[]
    for name in images:
        rgb,p=image(root,name);g=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
        orb=cv2.ORB_create(nfeatures=2500);keys=orb.detect(g,None)
        result.append({'file':name,'sha256':sha(p),'width':g.shape[1],'height':g.shape[0],'blur_metric_laplacian_variance':float(cv2.Laplacian(g,cv2.CV_64F).var()),'dark_fraction':float(np.mean(g<12)),'bright_fraction':float(np.mean(g>243)),'keypoints':len(keys),'median_rgb':np.median(rgb.reshape(-1,3),axis=0).tolist()})
    return {'pass':True,'images':result,'scope':'objective image diagnostics only; no automatic semantic understanding or scale inference'}

def triangulate_tracks(projections,tracks,max_error_px=2):
    ps=arr(projections);req(ps.ndim==3 and ps.shape[1:]==(3,4) and 2<=len(ps)<=20,'projection count/shape')
    req(isinstance(tracks,list) and 1<=len(tracks)<=50000,'track budget');tol=number(max_error_px,.01,50)
    points=[];errors=[];rejected=[]
    for i,track in enumerate(tracks):
        req(len(track)==len(ps),'track length');a=[];seen=[]
        for j,uv in enumerate(track):
            if uv is None:continue
            x,y=arr(uv,(2,));p=ps[j]
            a.extend([x*p[2]-p[0],y*p[2]-p[1]]);seen.append((p,np.array([x,y])))
        if len(seen)<2:rejected.append(i);continue
        mat=np.asarray(a);_,s,v=np.linalg.svd(mat,full_matrices=False)
        if s[-2]<1e-10 or abs(v[-1,3])<1e-10:rejected.append(i);continue
        X=v[-1]/v[-1,3];d=[]
        for p,uv in seen:
            q=p@X
            if q[2]<=1e-9:break
            d.append(float(np.linalg.norm(q[:2]/q[2]-uv)))
        if len(d)!=len(seen) or max(d)>tol:rejected.append(i);continue
        points.append(X[:3].tolist());errors.append(max(d))
    return {'pass':bool(points),'points':points,'accepted':len(points),'rejected_indices':rejected,'max_reprojection_error_px':max(errors,default=None),'scope':'known projection matrices, DLT and positive depth; only matched features, scale follows calibration'}

def stereo_reconstruct(root,left,right,projection_left,projection_right,max_error_px=2,max_features=5000,min_points=20):
    req(type(max_features) is int and 200<=max_features<=10000 and type(min_points) is int and 4<=min_points<=max_features,'feature budget')
    a,pa=image(root,left);b,pb=image(root,right);req(sha(pa)!=sha(pb),'duplicate reference image')
    orb=cv2.ORB_create(nfeatures=max_features)
    k1,d1=orb.detectAndCompute(cv2.cvtColor(a,cv2.COLOR_RGB2GRAY),None);k2,d2=orb.detectAndCompute(cv2.cvtColor(b,cv2.COLOR_RGB2GRAY),None)
    if d1 is None or d2 is None:return {'pass':False,'reason':'insufficient texture','accepted':0}
    bf=cv2.BFMatcher(cv2.NORM_HAMMING)
    def good(x,y):
        return {m.queryIdx:m.trainIdx for pair in bf.knnMatch(x,y,k=2) if len(pair)==2 for m,n in [pair] if m.distance<.75*n.distance}
    f=good(d1,d2);g=good(d2,d1);pairs=[(i,j) for i,j in f.items() if g.get(j)==i]
    if len(pairs)<min_points:return {'pass':False,'reason':'insufficient mutual feature matches','accepted':0,'matches':len(pairs)}
    ps=arr([projection_left,projection_right],(2,3,4))
    # Use known-camera epipolar constraint and reprojection, no pose invented.
    _,_,v=np.linalg.svd(ps[0]);c=v[-1];ep=ps[1]@c
    skew=np.array([[0,-ep[2],ep[1]],[ep[2],0,-ep[0]],[-ep[1],ep[0],0]])
    F=skew@ps[1]@np.linalg.pinv(ps[0]);req(np.linalg.norm(F)>1e-10,'camera baseline required');F/=np.linalg.norm(F)
    tracks=[]
    for i,j in pairs:
        u=np.r_[k1[i].pt,1.];v=np.r_[k2[j].pt,1.]
        l2=F@u;l1=F.T@v;den=l1[0]**2+l1[1]**2+l2[0]**2+l2[1]**2
        if den>1e-15 and abs(v@F@u)/np.sqrt(den)<=max_error_px:tracks.append([u[:2].tolist(),v[:2].tolist()])
    if not tracks:return {'pass':False,'reason':'epipolar gate failed','accepted':0,'matches':len(pairs)}
    r=triangulate_tracks(ps,tracks,max_error_px);r['pass']=r['accepted']>=min_points;r['matches']=len(pairs);r['epipolar_matches']=len(tracks);r['input_hashes']={left:sha(pa),right:sha(pb)};r['scope']='sparse calibrated ORB reconstruction; no dense mesh or automatic camera calibration';return r

def reference_coverage(parts,views):
    from ark_quality import ids
    ids(parts);ids([v['id'] for v in views]);req(len(parts)<=5000 and len(views)<=500,'coverage budget')
    result=[]
    for p in parts:
        found=[v['id'] for v in views if p in v.get('observed_parts',[])]
        result.append({'part':p,'observed_in':found,'status':'multi_view' if len(found)>=2 else 'single_view' if found else 'unobserved'})
    return {'pass':all(r['status']!='unobserved' for r in result),'parts':result,'gaps':[r['part'] for r in result if r['status']!='multi_view'],'scope':'agent-authored visibility inventory, not semantic segmentation'}

def crop_reference(root,image_path,box,output):
    from PIL import Image
    rgb,p=image(root,image_path);xy=arr(box,(4,));req(np.all(xy==np.floor(xy)),'integer crop box')
    x0,y0,x1,y1=map(int,xy);h,w=rgb.shape[:2];req(0<=x0<x1<=w and 0<=y0<y1<=h,'crop bounds')
    out=path(root,output);req(out.suffix.lower()=='.png' and not out.exists(),'new PNG required')
    with out.open('xb') as f:Image.fromarray(rgb[y0:y1,x0:x1]).save(f,format='PNG')
    return {'pass':True,'source_sha256':sha(p),'crop_sha256':sha(out),'box':list(map(int,xy)),'output':output}


def dense_stereo(root,left,right,focal_px,baseline_m,cx,cy,num_disparities=64,block_size=5,min_depth=.1,max_depth=100,stride=4):
    """Known parallel rectified cameras, positive horizontal disparity; no calibration recovery."""
    a,pa=image(root,left);b,pb=image(root,right);req(a.shape==b.shape and sha(pa)!=sha(pb),'distinct equally sized rectified images')
    h,w=a.shape[:2];req(h*w<=2_000_000,'dense pixel budget')
    f=number(focal_px,1,1e5);base=number(baseline_m,.0001,100);x0=number(cx,-w,w*2);y0=number(cy,-h,h*2)
    req(type(num_disparities) is int and num_disparities%16==0 and 16<=num_disparities<=256 and num_disparities<w//2,'disparity range')
    req(type(block_size) is int and 3<=block_size<=15 and block_size%2==1 and type(stride) is int and 2<=stride<=32,'stereo budget')
    near=number(min_depth,.0001,1e6);far=number(max_depth,near,1e6)
    g=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY);q=cv2.cvtColor(b,cv2.COLOR_RGB2GRAY)
    def matcher(md):
        return cv2.StereoSGBM_create(minDisparity=md,numDisparities=num_disparities,blockSize=block_size,P1=8*block_size**2,P2=32*block_size**2,disp12MaxDiff=1,uniquenessRatio=10,speckleWindowSize=50,speckleRange=2)
    disp=matcher(0).compute(g,q).astype(np.float32)/16;reverse=matcher(-num_disparities).compute(q,g).astype(np.float32)/16
    yy,xx=np.mgrid[0:h:stride,0:w:stride];d=disp[yy,xx];xr=np.rint(xx-d).astype(int);valid=(d>0)&(xr>=0)&(xr<w)
    rd=reverse[yy,np.clip(xr,0,w-1)];valid&=(rd<0)&(np.abs(d+rd)<=1)
    z=f*base/np.maximum(d,1e-8);valid&=(z>=near)&(z<=far)
    zz=z[valid];xx=xx[valid];yy=yy[valid]
    pts=np.c_[(xx-x0)*zz/f,(yy-y0)*zz/f,zz];req(len(pts)<=500000,'cloud budget')
    return {'pass':len(pts)>=100,'points':pts.tolist(),'colors_rgb':a[yy,xx].tolist(),'count':len(pts),'median_depth_m':float(np.median(zz)) if len(pts) else None,'input_hashes':{left:sha(pa),right:sha(pb)},'scope':'rectified calibrated stereo SGBM with left-right check; camera frame x right y down z forward, no uncalibrated SfM, occlusions and textureless regions remain missing'}
