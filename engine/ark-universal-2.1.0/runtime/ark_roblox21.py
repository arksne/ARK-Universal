"""Roblox-native backend: numerical ARK geometry -> persistent source -> EditableMesh.
No upload, no cloud publication, no dependency on Blender. Explicit scoped QA."""
from pathlib import Path
import json,math,hashlib,subprocess,threading,queue,time,os,xml.etree.ElementTree as ET
import numpy as np
from ark_character21 import safe,digest,tooth_mesh,dental_arch,joint_fold_mesh,orbital_patch,anatomical_loft
from ark_sculpt21 import sculpt
HERE=Path(__file__).resolve().parent
PROFILE={'max_meshes':64,'max_vertices':50000,'max_triangles':80000,'per_mesh_triangles':12000,'max_source_bytes':6000000}
def write(p,data):
 with p.open('x',encoding='utf8') as f:json.dump(data,f,indent=2,allow_nan=False)
def triangles(v,faces):
 v=np.asarray(v,float)
 if v.ndim!=2 or v.shape[1]!=3 or not len(v) or not np.isfinite(v).all():raise ValueError('finite vertices required')
 out=[]
 for f in faces:
  if len(f)<3 or any(isinstance(x,(bool,np.bool_)) or not isinstance(x,(int,np.integer)) for x in f):raise ValueError('integer face indices required')
  for k in range(1,len(f)-1):out.append((int(f[0]),int(f[k]),int(f[k+1])))
 if not out:raise ValueError('empty triangles')
 t=np.asarray(out,int)
 if t.min()<0 or t.max()>=len(v):raise ValueError('triangle indices')
 cross=np.cross(v[t[:,1]]-v[t[:,0]],v[t[:,2]]-v[t[:,0]])
 if np.any(np.linalg.norm(cross,axis=1)<1e-12):raise ValueError('degenerate triangle')
 edges=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1)
 _,counts=np.unique(edges,axis=0,return_counts=True)
 if counts.max()>2:raise ValueError('non-manifold triangles')
 closed=bool(np.all(counts==2))
 if closed and np.sum(np.einsum('ij,ij->i',v[t[:,0]],np.cross(v[t[:,1]],v[t[:,2]])))<0:t=t[:,[0,2,1]]
 return t,{'boundary_edges':int(np.sum(counts==1)),'closed':closed}
def _rotate(a):
 x,y,z=a;cx,sx=np.cos(x),np.sin(x);cy,sy=np.cos(y),np.sin(y);cz,sz=np.cos(z),np.sin(z)
 return np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])@np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]])@np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])
def mesh_package(root,features,package,studs_per_meter=3.57142857,budget=None):
 if not 1<=len(features)<=64 or not 1<=studs_per_meter<=100:raise ValueError('feature/scale budget')
 budget={**PROFILE,**(budget or {})}
 if set(budget)!=set(PROFILE) or any(not isinstance(x,int) or not 1<=x<=PROFILE[k] for k,x in budget.items()):raise ValueError('budget cannot exceed profile')
 meshes=[];seen=set()
 def add(spec,v,f,meta):
  name=spec['name']
  if not isinstance(name,str) or not 1<=len(name)<=100 or name in seen:raise ValueError('unique mesh name')
  seen.add(name);v=np.asarray(v,float);t,top=triangles(v,f)
  if spec.get('strokes'):
   n=np.zeros_like(v);cross=np.cross(v[t[:,1]]-v[t[:,0]],v[t[:,2]]-v[t[:,0]])
   for i in range(3):np.add.at(n,t[:,i],cross)
   e=np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),axis=1),axis=0)
   v,sr=sculpt(v,n,e,spec['strokes'],max_displacement=spec.get('max_displacement',.004))
   if not sr['pass']:raise ValueError('sculpt failed')
   t,top=triangles(v,f);meta={**meta,'sculpt':sr}
  # Source is right-handed X right, Z up, -Y front; Roblox X right, Y up, -Z front.
  # Mapping (x,z,-y) is a proper rotation. Source front maps +Z; rotate 180 around Y
  # for Roblox forward -Z, preserving orientation: (-x,z,y).
  pos=np.asarray(spec.get('position',[0,0,0]),float)
  if pos.shape!=(3,) or not np.isfinite(pos).all() or np.max(abs(pos))>10000:raise ValueError('position')
  color=spec.get('color',[190,183,164])
  if len(color)!=3 or any(not isinstance(x,int) or not 0<=x<=255 for x in color):raise ValueError('color')
  v=v[:,[0,2,1]]*np.array([-1,1,1])*studs_per_meter
  center=(v.min(0)+v.max(0))*.5;v-=center
  if len(t)>budget['per_mesh_triangles']:raise ValueError('per mesh triangle budget')
  meshes.append({'name':name,'kind':spec['kind'],'vertices':np.round(v,7).tolist(),'triangles':(t+1).tolist(),'position':(pos+center).tolist(),'size':np.ptp(v,axis=0).tolist(),'color':color,'meta':{**meta,**top}})
 for s in features:
  k=s['kind'];p=s.get('parameters',{})
  if k=='tooth':v,f=tooth_mesh(**p);add(s,v,f,{'tooth_class':p['kind']})
  elif k=='orbital_patch':v,f=orbital_patch(**p);add(s,v,f,{})
  elif k=='joint_fold':v,f,m=joint_fold_mesh(**p);add(s,v,f,m)
  elif k=='anatomical_loft':v,f=anatomical_loft(**p);add(s,v,f,{})
  elif k=='dental_arch':
   vs=[];fs=[];classes={}
   for tooth in dental_arch(**p):
    v=np.array(tooth['vertices'])@_rotate(tooth['rotation']).T+np.array(tooth['location']);off=len(vs);vs.extend(v.tolist());fs.extend([[x+off for x in f] for f in tooth['faces']]);c=tooth['tooth_class'];classes[c]=classes.get(c,0)+1
   add(s,vs,fs,{'tooth_classes':classes,'teeth':sum(classes.values())})
  else:raise ValueError('unsupported feature '+str(k))
 nv=sum(len(m['vertices']) for m in meshes);nt=sum(len(m['triangles']) for m in meshes)
 if len(meshes)>budget['max_meshes'] or nv>budget['max_vertices'] or nt>budget['max_triangles']:raise ValueError('aggregate geometry budget')
 data={'schema':'ARK_ROBLOX_MESH_1','units':'studs','meshes':meshes,'budget':budget}
 p=safe(root,package);raw=json.dumps(data,separators=(',',':'),allow_nan=False).encode()
 if len(raw)>budget['max_source_bytes']:raise ValueError('source budget')
 with p.open('xb') as f:f.write(raw)
 return {'pass':True,'package':{'file':package,'sha256':digest(p)},'meshes':[{'name':m['name'],'vertices':len(m['vertices']),'triangles':len(m['triangles']),**m['meta']} for m in meshes],'vertices':nv,'triangles':nt,'scope':'actual ARK numerical geometry; no visual likeness acceptance'}
class Studio:
 def __init__(self,exe,timeout=45):
  self.timeout=timeout;self.q=queue.Queue();self.i=0
  self.p=subprocess.Popen([str(exe)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf8',errors='replace')
  def read():
   for line in self.p.stdout:
    try:self.q.put(json.loads(line))
    except json.JSONDecodeError:pass
  threading.Thread(target=read,daemon=True).start()
 def __enter__(self):
  try:
   self.request('initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'ARK Universal Roblox','version':'2.1.0'}})
   self.send({'jsonrpc':'2.0','method':'notifications/initialized'})
   return self
  except Exception:self.__exit__();raise
 def __exit__(self,*args):
  self.p.terminate()
  try:self.p.wait(timeout=5)
  except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
 def send(self,x):
  self.p.stdin.write(json.dumps(x)+'\n');self.p.stdin.flush()
 def request(self,method,params=None):
  self.i+=1;self.send({'jsonrpc':'2.0','id':self.i,'method':method,'params':params or {}});end=time.monotonic()+self.timeout
  while True:
   try:x=self.q.get(timeout=max(.01,end-time.monotonic()))
   except queue.Empty:raise TimeoutError(method)
   if x.get('id')==self.i:
    if 'error' in x:raise RuntimeError(str(x['error']))
    return x['result']
 def call(self,name,args):
  r=self.request('tools/call',{'name':name,'arguments':args})
  if r.get('isError'):raise RuntimeError(str(r))
  return r.get('content',[])
 def value(self,name,args):
  rows=self.call(name,args)
  for x in reversed(rows):
   if x.get('type')=='text':
    try:return json.loads(x['text'])
    except (ValueError,KeyError):continue
  raise RuntimeError(str(rows))
 def target(self,place,mode=None):
  for _ in range(12):
   rows=self.value('list_roblox_studios',{}).get('studios',[])
   candidates=[x for x in rows if Path(x.get('file','')).name.casefold()==place.name.casefold()]
   if len(candidates)==1:
    s=candidates[0]
    if s.get('persistedToCloud') or mode and s.get('mode')!=mode:raise ValueError('local place/mode required')
    return s['id']
   if len(candidates)>1:raise ValueError('ambiguous Studio target')
   time.sleep(1)
  raise ValueError('target local place not open')
 def execute(self,id,code,mode='Edit'):
  return self.value('execute_luau',{'studio_id':id,'datamodel_type':mode,'code':code})
def studio_exe():
 p=os.environ.get('ARK_STUDIO_MCP_EXE')
 if p and Path(p).is_file():return Path(p)
 base=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Roblox'/'Versions'
 files=list(base.glob('*/StudioMCP.exe'))
 if not files:raise FileNotFoundError('StudioMCP.exe; configure ARK_STUDIO_MCP_EXE')
 return max(files,key=lambda x:x.stat().st_mtime)
def literal(s):
 n=0
 while (s+']'+('='*n)+']').find(']'+('='*n)+']')!=len(s):n+=1
 return '['+'='*n+'['+s+']'+'='*n+']'
def _place(root,place):
 p=safe(root,place)
 if p.suffix.lower()!='.rbxlx' or not p.is_file():raise ValueError('existing local rbxlx copy required')
 return p
def _package(root,package):
 p=safe(root,package['file'])
 if digest(p)!=package['sha256']:raise ValueError('stale geometry package')
 d=json.loads(p.read_text(encoding='utf8'))
 if d.get('schema')!='ARK_ROBLOX_MESH_1':raise ValueError('schema')
 return d
def install(root,place,package,timeout=60):
 p=_place(root,place);d=_package(root,package);before=digest(p)
 # Each mesh lives in a persistent ModuleScript; editable objects themselves do not serialize.
 src=(HERE/'ark_roblox_mesh21.lua').read_text(encoding='utf8')
 client=(HERE/'ark_roblox_client21.lua').read_text(encoding='utf8')
 with Studio(studio_exe(),timeout) as s:
  i=s.target(p,'Edit')
  # Validate actual local save path before mutation, not just Studio's basename.
  receipt=s.value('save_place',{'studio_id':i})
  if Path(receipt['filePath']).resolve()!=p.resolve():raise ValueError('Studio save path mismatch')
  result=s.execute(i,'local r=game:GetService("ReplicatedStorage");if r:FindFirstChild("ARKGeometry") then return {ok=false,reason="already installed"} end;local f=Instance.new("Folder");f.Name="ARKGeometry";f:SetAttribute("PackageSHA",'+literal(package['sha256'])+');f.Parent=r;local m=Instance.new("ModuleScript");m.Name="Builder";m.Source='+literal(src)+';m.Parent=f;return {ok=true}')
  if not result.get('ok'):raise ValueError(str(result))
  for n,m in enumerate(d['meshes']):
   raw=json.dumps(m,separators=(',',':'),allow_nan=False)
   # Chunk large sources, each ModuleScript returns a string, concatenate on client.
   chunks=[raw[k:k+100000] for k in range(0,len(raw),100000)]
   gname='Mesh_%03d'%n
   s.execute(i,'local g=Instance.new("Folder");g.Name="'+gname+'";g.Parent=game.ReplicatedStorage.ARKGeometry;return {ok=true}')
   for j,c in enumerate(chunks):
    code='local g=game.ReplicatedStorage.ARKGeometry.'+gname+';local s=Instance.new("ModuleScript");s.Name="Chunk_%04d";s.Source=%s;s.Parent=g;return {ok=true}'%(j,literal('return '+literal(c)))
    s.execute(i,code)
  result=s.execute(i,'local p=game:GetService("StarterPlayer").StarterPlayerScripts;local s=Instance.new("LocalScript");s.Name="ARKGeometryRuntime";s.Source='+literal(client)+';s.Parent=p;return {ok=true,packages=#game.ReplicatedStorage.ARKGeometry:GetChildren()-1}')
  saved=s.value('save_place',{'studio_id':i})
  if Path(saved['filePath']).resolve()!=p.resolve():raise ValueError('wrong save path')
 audit=saved_audit(root,place,package)
 return {'pass':audit['pass'],'place':place,'before_sha256':before,'after_sha256':digest(p),'studio_install':result,'saved':audit,'scope':'persistent source packages, local runtime reconstruction; MeshPart object references are not serialized'}
def saved_audit(root,place,package):
 p=_place(root,place);d=_package(root,package);tree=ET.parse(p);items=tree.getroot()
 def prop(x,name):
  z=x.find(f'./Properties/*[@name="{name}"]');return z.text if z is not None else None
 def named(x,name):return next((q for q in x.findall('./Item') if prop(q,'Name')==name),None)
 rs=next((x for x in items.findall('./Item') if x.get('class')=='ReplicatedStorage'),None)
 f=named(rs,'ARKGeometry') if rs is not None else None
 errors=[];found=[]
 if f is None:errors.append('ARKGeometry absent')
 else:
  for n,m in enumerate(d['meshes']):
   g=named(f,'Mesh_%03d'%n)
   if g is None:errors.append('missing mesh %d'%n);continue
   chunks=[]
   for q in sorted(g.findall('./Item'),key=lambda x:prop(x,'Name') or ''):
    src=prop(q,'Source') or ''
    import re
    match=re.fullmatch(r'return \[(=*)\[(.*)\]\1\]',src,re.S)
    if not match:errors.append('invalid serialized source');continue
    chunks.append(match.group(2))
   try:
    actual=json.loads(''.join(chunks))
    if actual!=m:errors.append('mesh data mismatch '+m['name'])
    else:found.append(m['name'])
   except ValueError:errors.append('mesh source decode '+m['name'])
  if named(f,'Builder') is None:errors.append('builder absent')
 sp=next((x for x in items.findall('./Item') if x.get('class')=='StarterPlayer'),None)
 sps=named(sp,'StarterPlayerScripts') if sp is not None else None
 if sps is None or named(sps,'ARKGeometryRuntime') is None:errors.append('runtime LocalScript absent')
 return {'pass':not errors,'source_sha256':digest(p),'meshes':found,'errors':errors,'keyframe_sequences':len(items.findall('.//Item[@class="KeyframeSequence"]')),'scope':'independent XML read of saved place, exact numerical data roundtrip'}
def play_audit(root,place,package,timeout=60):
 p=_place(root,place);d=_package(root,package)
 with Studio(studio_exe(),timeout) as s:
  i=s.target(p,'Edit')
  s.call('start_stop_play',{'studio_id':i,'is_start':True})
  try:
   code='task.wait(2);local p=game.Players.LocalPlayer;local f=workspace:WaitForChild("ARK_RuntimeGeometry",20);if not f then return {status="missing",meshes={},errors="runtime folder missing"} end;local deadline=os.clock()+20;while f:GetAttribute("Status")=="building" and os.clock()<deadline do task.wait(.1) end;local rows={};for _,o in ipairs(f:GetChildren()) do if o:IsA("MeshPart") then rows[#rows+1]={name=o.Name,vertices=o:GetAttribute("ARK_Vertices"),triangles=o:GetAttribute("ARK_Triangles"),size={o.Size.X,o.Size.Y,o.Size.Z}} end end;return {status=f:GetAttribute("Status"),errors=f:GetAttribute("Errors"),meshes=rows,player=p.Character~=nil}'
   actual=s.execute(i,code,'Client')
   motion=s.execute(i,(HERE/'ark_roblox_motionqa21.lua').read_text(encoding='utf8'),'Client')
   logs=s.call('get_console_output',{'studio_id':i})
  finally:s.call('start_stop_play',{'studio_id':i,'is_start':False})
 expected={m['name']:m for m in d['meshes']};seen=set();errors=[]
 for row in (actual['meshes'].values() if isinstance(actual['meshes'],dict) else actual['meshes']):
  m=expected.get(row['name'])
  if not m or row['name'] in seen or row['vertices']!=len(m['vertices']) or row['triangles']!=len(m['triangles']) or max(abs(float(x)-y) for x,y in zip((row['size'][str(i)] for i in range(1,4)) if isinstance(row['size'],dict) else row['size'],m['size']))>.025:errors.append('mesh mismatch '+row['name'])
  seen.add(row['name'])
 if actual.get('status')!='ready' or seen!=set(expected):errors.append('runtime reconstruction incomplete')
 return {'pass':not errors and motion.get('pass') is True,'geometry_pass':not errors,'source_sha256':digest(p),'package_sha256':package['sha256'],'geometry':actual,'motion_audit':motion,'console':logs,'errors':errors,'scope':'actual client EditableMesh regeneration and scoped clip sampling; artistic approval and full gameplay separate'}


def native_build(root,place,spec,timeout=60):
 """Persist native Roblox instances from explicit authored rig/FX/constraint specification."""
 import re
 p=_place(root,place);f=safe(root,spec['file'])
 if digest(f)!=spec['sha256']:raise ValueError('stale native spec')
 d=json.loads(f.read_text(encoding='utf8'))
 def name(x):
  if not isinstance(x,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',x):raise ValueError('name')
  return x
 def vec(x,lo=-10000,hi=10000):
  if not isinstance(x,list) or len(x)!=3 or not all(isinstance(v,(int,float)) and math.isfinite(v) and lo<=v<=hi for v in x):raise ValueError('vector')
 def scalar(x,lo,hi):
  if not isinstance(x,(int,float)) or not math.isfinite(x) or not lo<=x<=hi:raise ValueError('scalar')
 name(d['name'])
 if not d['name'].startswith('ARK'):raise ValueError('ARK namespace required')
 if not 2<=len(d['parts'])<=64 or len(d['joints'])!=len(d['parts'])-1:raise ValueError('rig budget')
 names=set()
 for q in d['parts']:
  n=name(q['name'])
  if n in names:raise ValueError('duplicate part')
  names.add(n);vec(q['position']);vec(q['size'],.05,100);vec(q['color'],0,255)
  if q.get('shape','block') not in ('block','cylinder','ball'):raise ValueError('shape')
 if d['root'] not in names:raise ValueError('root')
 child={};joints=set()
 for q in d['joints']:
  n=name(q['name'])
  if n in joints or q['parent'] not in names or q['child'] not in names or q['child'] in child or q['child']==d['root']:raise ValueError('joint graph')
  joints.add(n);child[q['child']]=q['parent'];vec(q['pivot'])
 for n in names:
  seen=set()
  while n!=d['root']:
   if n in seen or n not in child:raise ValueError('disconnected/cyclic graph')
   seen.add(n);n=child[n]
 clips=set()
 if not 1<=len(d['clips'])<=40 or len(d['fx'])>16 or len(d['wheels'])>8:raise ValueError('clip/fx/physics budget')
 for c in d['clips']:
  n=name(c['name'])
  if n in clips:raise ValueError('duplicate clip')
  clips.add(n);last=-1
  if not 2<=len(c['frames'])<=240 or c['frames'][0]['time']!=0 or not isinstance(c['loop'],bool):raise ValueError('keyframes')
  for fr in c['frames']:
   scalar(fr['time'],0,60)
   if fr['time']<=last or not set(fr['rot'])<=joints:raise ValueError('keyframe order/joint')
   last=fr['time']
   for v in fr['rot'].values():vec(v,-180,180)
  if c['loop'] and c['frames'][0]['rot']!=c['frames'][-1]['rot']:raise ValueError('loop endpoints differ')
 fxnames=set()
 for q in d['fx']:
  n=name(q['name'])
  if n in fxnames or q['part'] not in names:raise ValueError('fx name/part')
  fxnames.add(n);vec(q['offset'],-100,100);vec(q['color'],0,255)
  for k,lo,hi in [('rate',0,100),('size',.01,5),('brightness',0,8),('range',0,40)]:scalar(q[k],lo,hi)
 wn=set()
 for q in d['wheels']:
  n=name(q['name'])
  if n in wn or n in names:raise ValueError('wheel name')
  wn.add(n);vec(q['position'])
  for k,lo,hi in [('radius',.2,10),('width',.1,5),('angular_velocity',-30,30),('torque',1,100000)]:scalar(q[k],lo,hi)
 code='local SPEC_JSON='+literal(json.dumps(d,separators=(',',':')))+';local SPEC_SHA='+literal(spec['sha256'])+';if workspace:FindFirstChild('+literal(d['name'])+') then return {ok=false,reason="already exists"} end\n'+(HERE/'ark_roblox_native21.lua').read_text(encoding='utf8')
 with Studio(studio_exe(),timeout) as s:
  i=s.target(p,'Edit');receipt=s.value('save_place',{'studio_id':i})
  if Path(receipt['filePath']).resolve()!=p.resolve():raise ValueError('wrong save target')
  result=s.execute(i,code)
  if not result.get('ok'):raise ValueError(str(result))
  receipt=s.value('save_place',{'studio_id':i})
  if Path(receipt['filePath']).resolve()!=p.resolve():raise ValueError('wrong save target')
 return {'pass':result.get('joints')==len(joints) and result.get('clips')==len(clips),'place':place,'source_sha256':digest(p),'spec_sha256':spec['sha256'],'native':result,'scope':'persistent Motor6D rig, native KeyframeSequences, particle/light and hinge motor; not a completed character'}
def native_play_audit(root,place,model,timeout=60):
 import re
 p=_place(root,place)
 if not re.fullmatch(r'ARK[A-Za-z0-9_]{1,61}',model):raise ValueError('model')
 with Studio(studio_exe(),timeout) as s:
  i=s.target(p,'Edit');s.call('start_stop_play',{'studio_id':i,'is_start':True})
  try:
   code='local NAME='+literal(model)+';'+(HERE/'ark_roblox_nativeqa21.lua').read_text(encoding='utf8')
   result=s.execute(i,code,'Server')
  finally:s.call('start_stop_play',{'studio_id':i,'is_start':False})
 return {'pass':result.get('pass') is True,'native':result,'place':place,'source_sha256':digest(p),'scope':'live native motion pose and motor response; scoped fixture, not full vehicle physics or humanoid IK'}
