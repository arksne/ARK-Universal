"""Reference-first character production. No learned model; authored evidence is mandatory."""
from pathlib import Path
import hashlib,json,math
import numpy as np
def safe(root,name):
 p=(Path(root)/name).resolve()
 if not p.is_relative_to(Path(root).resolve()):raise ValueError('path outside job root')
 return p
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
# Required feature inventory and views are engine-owned, not caller-removable.
PROFILES={
 'skeletal_biker':{
 'orbit':('front','three_quarter','side'),'supraorbital':('front','three_quarter'),
 'zygoma':('front','three_quarter','side'),'nasal_aperture':('front','three_quarter'),
 'mandible':('front','three_quarter','side'),'incisors':('front','three_quarter'),
 'canines':('front','three_quarter'),'premolars':('three_quarter','side'),'molars':('three_quarter','side'),
 'jacket_cut':('front','three_quarter','rear'),'elbow_folds':('three_quarter','side'),
 'knee_folds':('front','three_quarter','side'),'seams':('front','rear'),
 'shoulder_fit':('front','three_quarter','rear')},
 'humanoid_character':{'head_silhouette':('front','three_quarter','side'),'face_anatomy':('front','three_quarter'),
 'body_proportions':('front','side','rear'),'joint_forms':('front','side'),'hands':('front','three_quarter'),
 'costume_cut':('front','three_quarter','rear'),'joint_folds':('three_quarter','side'),'seams':('front','rear')}}
def _file(root,rec):
 p=safe(root,rec['file'])
 if not p.is_file() or p.stat().st_size==0 or digest(p)!=rec['sha256']:raise ValueError('missing/stale file: '+rec['file'])
 return p
def _image(root,rec):
 import cv2
 p=_file(root,rec);a=cv2.imdecode(np.fromfile(p,dtype=np.uint8),cv2.IMREAD_COLOR)
 if a is None or min(a.shape[:2])<128:raise ValueError('invalid or undersized image '+str(p))
 return p
def reference_plan(root,profile,references,features,mode='production'):
 """Validate reference inventory before geometry is started; not an image interpreter."""
 if profile not in PROFILES or mode not in ('production','fixture'):raise ValueError('profile/mode')
 refs={};errors=[]
 for q in references:
  try:
   if q['id'] in refs or q['view'] not in ('front','three_quarter','side','rear'):raise ValueError('duplicate ID/unknown view')
   if q['kind'] not in ('film_frame','photo','approved_concept','synthetic_fixture'):raise ValueError('reference kind')
   if mode=='production' and q['kind']=='synthetic_fixture':raise ValueError('synthetic reference disallowed in production')
   if not str(q.get('provenance','')).strip():raise ValueError('reference provenance required')
   _image(root,q);refs[q['id']]=q
  except (ValueError,KeyError,TypeError) as e:errors.append(str(e))
 if len({q['sha256'] for q in refs.values()})!=len(refs):errors.append('duplicate reference content')
 rows=[];seen=set()
 for q in features:
  try:
   key=q['id']
   if key in seen or key not in PROFILES[profile]:raise ValueError('duplicate or unknown feature '+key)
   seen.add(key)
   if not str(q.get('shape_intent','')).strip() or q.get('detail_level') not in (3,4,5):raise ValueError('explicit form intent/L3-L5 required '+key)
   if q.get('method') in (None,'ellipsoid_only','oval_sections_only','shader_only','generic_duplicate'):raise ValueError('insufficient form method '+key)
   if q.get('method') not in ('authored_contour','anatomical_mesh','sculpt','custom_loft','pattern_and_sculpt','tooth_classes','joint_fold_field','template_fit'):raise ValueError('unknown geometry method '+key)
   mapping=q['reference_regions'];need=PROFILES[profile][key];rr=[]
   for view in need:
    a=mapping[view];ref=refs[a['reference']];box=a['roi']
    if ref['view']!=view or len(box)!=4 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in box) or not 0<=box[0]<box[2]<=1 or not 0<=box[1]<box[3]<=1:raise ValueError('reference ROI '+key+' '+view)
    rr.append({'view':view,**a})
   rows.append({'id':key,'method':q['method'],'shape_intent':q['shape_intent'],'detail_level':q['detail_level'],'regions':rr})
  except (ValueError,KeyError,TypeError) as e:errors.append(str(e))
 missing=sorted(set(PROFILES[profile])-seen)
 if missing:errors.append('missing required features: '+', '.join(missing))
 return {'pass':not errors,'profile':profile,'mode':mode,'references':list(refs.values()),'features':rows,'errors':errors,'scope':'authored reference and ROI contract, not semantic or calibration proof'}
def character_shape_gate(root,plan,asset,render_manifest,reviews):
 """Exact asset, image and plan binding; explicit per-feature independent review."""
 errors=[];p=_file(root,plan);a=_file(root,asset);m=_file(root,render_manifest)
 pr=json.loads(p.read_text(encoding='utf-8-sig'));rr=json.loads(m.read_text(encoding='utf-8-sig'))
 if pr.get('pass') is not True or pr.get('mode')!='production' or pr.get('profile') not in PROFILES:errors.append('production reference plan not passed')
 profile=pr.get('profile');required=PROFILES.get(profile,{})
 if set(q.get('id') for q in pr.get('features',[]))!=set(required):errors.append('feature plan incomplete')
 for ref in pr.get('references',[]):
  try:_image(root,ref)
  except (ValueError,KeyError) as e:errors.append(str(e))
 if rr.get('pass') is not True or rr.get('source_sha256')!=asset['sha256'] or rr.get('mode')!='shape_review' or rr.get('plan_sha256')!=plan['sha256'] or rr.get('profile')!=profile:errors.append('wrong/stale shape render manifest')
 views={}
 for v in rr.get('views',[]):
  try:
   key=(v['feature'],v['view'])
   if key in views or v['style']!='clay_no_fx' or min(v['bbox_pixels'])<64:raise ValueError('duplicate/non-clay/undersized feature view')
   _image(root,v);views[key]=v
  except (KeyError,ValueError,TypeError) as e:errors.append(str(e))
 byhash={}
 for v in views.values():
  byhash.setdefault(v['sha256'],set()).add(v['view'])
 if any(len(a)>1 for a in byhash.values()):errors.append('duplicate render content across different angles')
 if any(x['sha256'] in {v['sha256'] for v in views.values()} for x in pr.get('references',[])):errors.append('reference copied into render evidence')
 if set(required) and not set((k,v) for k,vv in required.items() for v in vv)<=set(views):errors.append('missing required feature review angles')
 indexed={};rows=[]
 for q in reviews:
  k=(q.get('feature'),q.get('view'))
  if k in indexed:errors.append('duplicate review '+str(k))
  indexed[k]=q
 for feature,angles in required.items():
  for view in angles:
   q=indexed.get((feature,view),{})
   pfeat=next((x for x in pr.get('features',[]) if x['id']==feature),{})
   reg=next((x for x in pfeat.get('regions',[]) if x['view']==view),{})
   ref=next((x for x in pr.get('references',[]) if x['id']==reg.get('reference')), {})
   ok=q.get('status')=='accepted' and bool(str(q.get('reviewer','')).strip()) and len(str(q.get('observation','')).strip())>=20 and q.get('render_sha256')==views.get((feature,view),{}).get('sha256') and q.get('reference_sha256')==ref.get('sha256') and q.get('plan_sha256')==plan['sha256'] and q.get('asset_sha256')==asset['sha256']
   rows.append({'feature':feature,'view':view,'pass':bool(ok),'status':q.get('status','missing'),'observation':q.get('observation','')})
   if not ok:errors.append('unaccepted/stale '+feature+' / '+view)
 return {'pass':not errors,'profile':profile,'mode':'production','source_sha256':asset['sha256'],'plan':plan,'asset':asset,'render_manifest':render_manifest,'reviews':reviews,'rows':rows,'errors':errors,'scope':'per-feature human/agent authored comparison; no automatic visual understanding or proof of review'}
def character_advance(root,gate,asset,stage,worker_name,worker_job,worker,timeout=180,visual_gate=None):
 """Production stage wrapper. Raw legacy tools remain development-only."""
 allowed={'rig':{'rigify_human','rig'},'cloth':{'cloth_pattern'},'fx':{'fire'},'motion':{'author_motion'},'optimization':{'optimize_scene','adaptive_lod','dynamic_lod'},'final_review':{'shape_review'}}
 if stage not in allowed or worker_name not in allowed[stage]:raise ValueError('stage/worker pair')
 g=json.loads(_file(root,gate).read_text(encoding='utf-8-sig'));_file(root,asset)
 if g.get('source_sha256')!=asset['sha256'] or g.get('asset')!=asset or g.get('pass') is not True:return {'pass':False,'status':'blocked','reason':'missing or stale shape approval'}
 fresh=character_shape_gate(root,g['plan'],g['asset'],g['render_manifest'],g['reviews'])
 if not fresh['pass']:return {'pass':False,'status':'blocked','reason':'shape evidence no longer passes','errors':fresh['errors']}
 if stage=='final_review' and g['profile']=='skeletal_biker':
  if not visual_gate:return {'pass':False,'status':'blocked','reason':'required FULL_FX_EEVEE visual floor is missing'}
  from ark_look_gate21 import character_visual_gate
  vg=json.loads(_file(root,visual_gate).read_text(encoding='utf-8-sig'))
  if vg.get('asset')!=asset or vg.get('pass') is not True:return {'pass':False,'status':'blocked','reason':'stale or failed FULL_FX_EEVEE visual floor'}
  fresh_visual=character_visual_gate(root,asset,vg['render_manifest'],vg['reviews'])
  if not fresh_visual['pass']:return {'pass':False,'status':'blocked','reason':'visual regression evidence no longer passes','errors':fresh_visual['errors']}
 # no source-less worker can silently replace the approved asset; caller must integrate separate fixture as next version.
 src=asset['file'] if worker_name in ('author_motion','optimize_scene','adaptive_lod','dynamic_lod','shape_review') else None
 res=worker(root,worker_name,job=worker_job,source=src,timeout=timeout)
 return {'pass':res['pass'],'stage':stage,'approved_source_sha256':asset['sha256'],'worker_result':res,'scope':'gated worker; downstream new versions need their own evidence; no full pipeline acceptance'}
# Geometry functions use explicit asymmetric cross-sections and distinct anatomical crown shapes.
def _loft(rings):
 n=len(rings[0]);v=[tuple(map(float,p)) for ring in rings for p in ring];f=[]
 for j in range(len(rings)-1):
  for i in range(n):a=j*n+i;b=j*n+(i+1)%n;f.append((a,b,b+n,a+n))
 f.extend([tuple(reversed(range(n))),tuple((len(rings)-1)*n+i for i in range(n))]);return v,f
def tooth_mesh(kind,width,depth,height,root_length,segments=32):
 if kind not in ('incisor','lateral_incisor','canine','premolar','molar') or not 16<=segments<=96 or not all(.001<=x<=.08 for x in (width,depth,height,root_length)):raise ValueError('tooth parameters')
 # local z=0 cervical line, positive z=crown. Distinct crown sections and occlusal morphology.
 a=np.arange(segments)*2*np.pi/segments;ca=np.cos(a);sa=np.sin(a)
 def ring(z,wx,dy,power=1,shift=0,cusps=0):
  x=np.sign(ca)*abs(ca)**power*width*.5*wx;y=np.sign(sa)*abs(sa)**power*depth*.5*dy
  return np.c_[x,y+shift*depth,np.full(segments,z)+cusps]
 root=[ring(-root_length,.12,.14,1,.09),ring(-root_length*.72,.42,.55,1,.07),ring(-root_length*.25,.66,.74),ring(0,.80,.84)]
 if kind in ('incisor','lateral_incisor'):
  power=.55 if kind=='incisor' else .72
  crown=[ring(height*.18,.97,.96,power),ring(height*.65,1,.69,power),ring(height*.93,.98,.38,power,cusps=height*.04*np.cos(2*a)),ring(height,.92,.21,power,cusps=height*.03*np.cos(2*a))]
 elif kind=='canine':
  crown=[ring(height*.25,1,1,.92),ring(height*.58,.86,.82,.85,.015),ring(height*.85,.47,.46,.85,.02),ring(height,.095,.13,1,.025)]
 else:
  nc=2 if kind=='premolar' else 4
  crown=[ring(height*.23,1,1,.7),ring(height*.58,1,.99,.65),ring(height*.79,.91,.91,.7,cusps=height*.17*np.cos(nc*a)),ring(height*.82,.50,.57,.8,cusps=height*.09*np.cos(nc*a)),ring(height*.72,.15,.18,1)]
 return _loft(root+crown)
def joint_fold_mesh(length,radius_x,radius_y,folds,segments=96,rows=96,bend=0):
 """Elliptical underlying limb with spatially-localized crease/ridge fields and actual bent centerline."""
 if not .05<=length<=1.5 or not .01<=radius_x<=.35 or not .01<=radius_y<=.35 or not 32<=segments<=128 or not 32<=rows<=160 or not 0<=bend<=1.5 or not 1<=len(folds)<=24:raise ValueError('fold geometry bounds')
 rings=[];peak=0;min_r=1e9
 for k in range(rows):
  t=k/(rows-1);z=length*(t-.5);theta=bend*(t-.5);c=np.array([length*(1-math.cos(theta))/max(bend,1e-9),0,length*math.sin(theta)/max(bend,1e-9)]) if bend else np.array([0,0,z])
  ring=[]
  for i in range(segments):
   a=2*math.pi*i/segments;d=0.
   for f in folds:
    amp=float(f['depth']);w=float(f['width']);position=float(f['position']);angle=float(f['angle']);spread=float(f['spread']);slope=float(f.get('slope',0))
    if not 0<amp<=min(radius_x,radius_y)*.24 or not .006<=w<=.16 or not .06<=position<=.94 or not .15<=spread<=3 or abs(slope)>.25:raise ValueError('fold parameters')
    angular=math.atan2(math.sin(a-angle),math.cos(a-angle));u=(t-position-slope*math.sin(angular))/w
    env=math.exp(-.5*(angular/spread)**2);d+=amp*env*(.90*math.exp(-.5*((u-1.15)/.80)**2)-math.exp(-.5*u*u))
   peak=max(peak,abs(d));rx=radius_x*(.94+.06*math.sin(math.pi*t))+d;ry=radius_y*(.94+.06*math.sin(math.pi*t))+d;min_r=min(min_r,rx,ry)
   if min(rx,ry)<min(radius_x,radius_y)*.40:raise ValueError('fold collapse')
   ring.append(c+np.array([rx*math.cos(a)*math.cos(theta),ry*math.sin(a),-rx*math.cos(a)*math.sin(theta)]))
  rings.append(ring)
 v,f=_loft(rings);return v,f,{'max_relief_m':peak,'min_radius_m':min_r,'folds':len(folds)}
def orbital_patch(contour,depth,segments_per_edge=5):
 """Authored irregular orbital rim, thickened ridge and recessed inner wall. Open facial patch, not entire skull."""
 c=np.asarray(contour,float)
 if c.ndim!=2 or c.shape[1]!=3 or not 6<=len(c)<=32 or not np.isfinite(c).all() or not .008<=depth<=.09 or not 2<=segments_per_edge<=10:raise ValueError('orbital contour')
 # periodic Catmull-Rom interpolates authored anatomical points.
 ring=[]
 for i in range(len(c)):
  p0,p1,p2,p3=[c[(i+j)%len(c)] for j in (-1,0,1,2)]
  for k in range(segments_per_edge):
   t=k/segments_per_edge;ring.append(.5*((2*p1)+(-p0+p2)*t+(2*p0-5*p1+4*p2-p3)*t*t+(-p0+3*p1-3*p2+p3)*t*t*t))
 q=np.array(ring);center=q.mean(axis=0);N=len(q);rings=[]
 for scale,y in [(1.26,.005),(1.12,-.002),(1.04,-.001),(1,0),(.94,.006),(.87,depth*.53),(.66,depth*.84),(.43,depth*.96),(.20,depth),(.075,depth*1.008)]:
  v=center+(q-center)*scale;v[:,1]+=y;rings.append(v)
 v=[tuple(map(float,p)) for r in rings for p in r];f=[]
 for j in range(len(rings)-1):
  for i in range(N):
   a=j*N+i;b=j*N+(i+1)%N;f.append((a,b,b+N,a+N))
 pole=len(v);v.append(tuple(center+np.array([0,depth*1.01,0])))
 for i in range(N):f.append(((len(rings)-1)*N+i,(len(rings)-1)*N+(i+1)%N,pole))
 return v,f

def dental_arch(width=.068,depth=.052,upper_z=.014,lower_z=-.014,segments=40):
 """28 anatomically classed adult teeth, excluding third molars; caller-authored arch dimensions.
 Local front=-Y. Positions at cervical line, upper crowns descend, lower crowns rise.
 Approximate layout; not scan-derived occlusion, root anatomy or film fidelity."""
 if not .045<=width<=.10 or not .025<=depth<=.075 or not .009<=upper_z<=.025 or not -.025<=lower_z<=-.009 or not 24<=segments<=64:raise ValueError('dental arch dimensions')
 specs=[('incisor',.0085,.0065,.010,.012),('lateral_incisor',.0067,.006,.009,.012),('canine',.0075,.008,.0115,.015),('premolar',.0075,.0085,.008,.013),('premolar',.0076,.009,.0078,.013),('molar',.010,.0105,.0072,.012),('molar',.0096,.0105,.007,.011)]
 # elliptical arch centerline with variable spacing by arc length, not uniform angle
 t=np.linspace(0,1.42,2001);x=width*.5*np.sin(t);y=-depth*np.cos(t);dist=np.r_[0,np.cumsum(np.hypot(np.diff(x),np.diff(y)))];rows=[]
 wscale=width/.068
 for row,z,rs in [('upper',upper_z,1.),('lower',lower_z,.93)]:
  for side,sg in [('L',1),('R',-1)]:
   offset=0.
   for i,(kind,w,d,h,rl) in enumerate(specs):
    w*=wscale*rs;d*=wscale*rs;h*=rs;rl*=rs
    target=offset+w*.5
    # preserve class order and distribute to full available arch length
    total=sum(q[1] for q in specs)*wscale*rs
    if total>dist[-1]*rs*1.05:raise ValueError('arch too short for crowns')
    pos=float(np.interp(target/total*dist[-1],dist,t))
    offset+=w
    px=sg*width*.5*math.sin(pos)*rs;py=-depth*math.cos(pos)*rs
    ang=math.atan2(sg*depth*math.sin(pos),width*.5*math.cos(pos))
    v,f=tooth_mesh(kind,w,d,h,rl,segments=segments)
    feature={'incisor':'incisors','lateral_incisor':'incisors','canine':'canines','premolar':'premolars','molar':'molars'}[kind]
    rows.append({'name':row+'_'+side+'_'+str(i+1)+'_'+kind,'feature':feature,'tooth_class':kind,'location':[px,py,z],'rotation':[math.pi if row=='upper' else 0,0,ang],'vertices':v,'faces':f})
 return rows
def anatomical_loft(sections):
 """Arbitrary authored cross-section contours in 3D, e.g. jaw ramus, zygoma, brow.
 No ellipse assumption. Caller supplies consistent cyclic vertex correspondence."""
 x=np.asarray(sections,float)
 if x.ndim!=3 or x.shape[2]!=3 or not 3<=x.shape[0]<=128 or not 8<=x.shape[1]<=96 or not np.isfinite(x).all():raise ValueError('authored sections')
 if np.min(np.linalg.norm(x-np.roll(x,1,axis=1),axis=2))<1e-5:raise ValueError('collapsed contour')
 if np.min(np.linalg.norm(np.diff(x,axis=0),axis=2))<1e-5:raise ValueError('collapsed axial edge')
 return _loft(x)
def character_project_init(root,profile):
 """Opt-in once; all subsequent dispatcher calls in this project enforce character workflow."""
 if profile not in PROFILES:raise ValueError('unknown character profile')
 p=safe(root,'ARK_CHARACTER.json')
 with p.open('x',encoding='utf8') as f:json.dump({'profile':profile,'mode':'production','contract':'reference_first_v1'},f,indent=2)
 return {'pass':True,'profile':profile,'project_marker':{'file':p.name,'sha256':digest(p)}}
def enforce_project(root,op,args):
 root=Path(root).resolve();p=next((d/'ARK_CHARACTER.json' for d in (root,*root.parents) if (d/'ARK_CHARACTER.json').is_file()),None)
 if p is None:return None
 marker=json.loads(p.read_text(encoding='utf-8-sig'));profile=marker.get('profile')
 if profile not in PROFILES or marker.get('contract')!='reference_first_v1' or marker.get('mode')!='production':raise ValueError('invalid character project contract')
 allowed={'capabilities','character_reference_plan','character_build_features','character_model','character_review','character_shape_gate','character_advance','character_visual_capture','character_visual_gate'}
 if op not in allowed:return {'pass':False,'status':'blocked','reason':'raw/unapproved operation in reference-first project','operation':op}
 if op=='character_reference_plan' and (args.get('profile')!=profile or args.get('mode','production')!='production'):return {'pass':False,'status':'blocked','reason':'project profile/mode mismatch'}
 if op in ('character_build_features','character_model','character_review','character_shape_gate'):
  plan=_checked_plan(root,args['plan'])
  if plan['profile']!=profile:return {'pass':False,'status':'blocked','reason':'project plan profile mismatch'}
 if op=='character_advance':
  g=json.loads(_file(root,args['gate']).read_text(encoding='utf-8-sig'))
  if g.get('profile')!=profile:return {'pass':False,'status':'blocked','reason':'project gate profile mismatch'}
 return None
def character_model(root,plan,worker_name,job,worker,asset=None,timeout=180):
 """Reference-first modeling worker; no rig, FX, motion or optimization permitted here."""
 _checked_plan(root,plan)
 allowed={'sculpt_layers':True,'human_template':False,'photo_sculpt_scene':False,'surface_review':False,'detail_region':True,'render_repair':True}
 if worker_name not in allowed or bool(asset)!=allowed[worker_name]:raise ValueError('modeling worker/source contract')
 if asset:_file(root,asset)
 res=worker(root,worker_name,job=job,source=asset['file'] if asset else None,timeout=timeout)
 return {'pass':res['pass'],'reference_plan_sha256':plan['sha256'],'worker_result':res,'scope':'authored modeling, not accepted shape'}
def _checked_plan(root,plan,production=True):
 p=json.loads(_file(root,plan).read_text(encoding='utf-8-sig'))
 if p.get('pass') is not True or p.get('profile') not in PROFILES or (production and p.get('mode')!='production'):raise ValueError('reference plan did not pass')
 if set(x['id'] for x in p['features'])!=set(PROFILES[p['profile']]):raise ValueError('incomplete plan')
 if not p.get('references'):raise ValueError('reference evidence required')
 features=[{**q,'reference_regions':{x['view']:{k:v for k,v in x.items() if k!='view'} for x in q['regions']}} for q in p['features']]
 check=reference_plan(root,p['profile'],p['references'],features,p['mode'])
 if check['pass'] is not True:raise ValueError('reference plan revalidation failed: '+str(check['errors']))
 return p
def character_build_features(root,plan,job,worker,timeout=180):
 """Run the feature library only after the reference plan has passed."""
 p=_checked_plan(root,plan,production=False);j=json.loads(safe(root,job).read_text(encoding='utf-8-sig'))
 if not j.get('features') or any((x.get('kind')=='dental_arch' and not {'incisors','canines','premolars','molars'}<=set(PROFILES[p['profile']])) or (x.get('kind')!='dental_arch' and x.get('feature') not in PROFILES[p['profile']]) for x in j['features']):raise ValueError('unplanned feature')
 # This worker is a partial geometry library. It is not full character production.
 res=worker(root,'character_features',job=job,timeout=timeout)
 return {'pass':res['pass'],'reference_plan_sha256':plan['sha256'],'mode':p['mode'],'worker_result':res,'scope':'bounded anatomical components only'}
def character_review(root,plan,asset,job,worker,timeout=180):
 p=_checked_plan(root,plan);_file(root,asset);j=json.loads(safe(root,job).read_text(encoding='utf-8-sig'))
 if j.get('profile')!=p['profile'] or j.get('plan_sha256')!=plan['sha256'] or j.get('fixture_scope'):raise ValueError('review job not bound to production reference plan')
 res=worker(root,'shape_review',job=job,source=asset['file'],timeout=timeout)
 return {'pass':res['pass'],'reference_plan_sha256':plan['sha256'],'source_sha256':asset['sha256'],'worker_result':res,'scope':'geometry-only multiangle render worker; not artistic acceptance'}
