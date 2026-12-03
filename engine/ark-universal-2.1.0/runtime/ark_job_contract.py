"""Shared strict JSON job boundary. Operation-specific numerical checks stay in kernels."""
import inspect,json,os,re,tempfile,hashlib
from pathlib import Path
from contextvars import ContextVar
from ark_visual import safe
ACTIVE_REPORTS=ContextVar('active_reports',default=())
GRAPHS={'execute_graph','execute_pipeline','cached_pipeline'}
OUTPUT_KEYS={'output','mesh_output','mask_output','overlay','mesh_outputs','heatmap','report_output','image_output','overlay_output','depth_output','landmarks_output','fit_data','usd_output','material_output','output_dir'}
def reject_pairs(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('duplicate JSON key: '+k)
        d[k]=v
    return d
def reject_constant(s):raise ValueError('nonfinite JSON constant: '+s)
def load_json(p,max_bytes=1024*1024,expected_sha256=None):
    p=Path(p)
    if not p.is_file() or p.stat().st_size>max_bytes:raise ValueError('JSON file required within byte budget')
    with p.open('rb') as f:data=f.read(max_bytes+1)
    if len(data)>max_bytes:raise ValueError('JSON byte budget')
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest()!=expected_sha256:raise ValueError('job changed since approval/preflight')
    return json.loads(data.decode('utf-8-sig'),object_pairs_hook=reject_pairs,parse_constant=reject_constant)
def local(root,name):
    if not isinstance(name,str) or not name or '\x00' in name or ':' in name or Path(name).is_absolute() or Path(name).drive or '..' in Path(name).parts:raise ValueError('project-relative path required')
    p=safe(root,name)
    if p==Path(root).resolve():raise ValueError('file path required')
    return p
def new_path(root,name,protected=()):
    p=local(root,name)
    if any(q is not None and (p==q or q.is_relative_to(p)) for q in protected) or p.exists() or p.is_symlink():raise ValueError('new distinct output required: '+name)
    return p
def write_report(p,r):
    # Serialize before touching destination; same-directory hardlink is exclusive,
    # atomic publication on the supported NTFS filesystem. No replace fallback.
    data=json.dumps(r,indent=2,allow_nan=False).encode('utf8')
    fd,name=tempfile.mkstemp(prefix='.ark-report-',suffix='.tmp',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.link(name,p)
    finally:Path(name).unlink(missing_ok=True)
def bind(sig,args):
    try:sig.bind(**args)
    except TypeError as exc:raise ValueError('operation arguments: '+str(exc)) from exc
def output_paths(root,args,protected,keys=OUTPUT_KEYS):
    paths=[]
    for k in keys:
        value=args.get(k)
        if value is None:continue
        names=list(value.values()) if isinstance(value,dict) else value if isinstance(value,list) else [value]
        for name in names:paths.append(new_path(root,name,protected))
    if len(set(paths))!=len(paths):raise ValueError('duplicate output paths')
    return paths
def signature(fn,hidden=()):
    return inspect.signature(fn).replace(parameters=[p for p in inspect.signature(fn).parameters.values() if p.name not in hidden])
def contract(op,fn,origin,kind='pure',hidden=(),info=False):
    return {'operation':op,'fn':fn,'signature':signature(fn,hidden),'origin':origin,'kind':kind,'info':info}
def validate_job(job,root,registry,allow_graph=True,check_files=True):
    if not isinstance(job,dict) or set(job)-{'operation','args','output'} or not isinstance(job.get('operation'),str) or not isinstance(job.get('args',{}),dict) or not isinstance(job.get('output'),str):raise ValueError('job keys: operation, args, output')
    json.dumps(job,allow_nan=False)
    op=job['operation'];a=job.get('args',{})
    if op not in registry:raise ValueError('unknown operation: '+op)
    if not allow_graph and op in GRAPHS:raise ValueError('nested graph disallowed')
    out=local(root,job['output'])
    if out.suffix.lower()!='.json':raise ValueError('report output must be JSON')
    if out.exists():raise FileExistsError(out)
    if not out.parent.is_dir():raise ValueError('report parent must exist')
    bind(registry[op]['signature'],a)
    if check_files and registry[op]['kind']=='root':
        keys=OUTPUT_KEYS-({'fit_data'} if op not in ('fit_body_photo','fit_head_photo') else set())
        output_paths(root,a,(out,*ACTIVE_REPORTS.get()),keys)
        if op=='roblox_mesh_package':new_path(root,a['package'],(out,*ACTIVE_REPORTS.get()))
    return op,a,out
def graph_rows(tasks,registry,kind):
    if not isinstance(tasks,list) or not 1<=len(tasks)<=40:raise ValueError('task budget')
    ids=[]
    allowed={'id','operation','args','depends'}|({'output'} if kind=='pipeline' else {'inputs','artifacts'} if kind=='cached' else set())
    for t in tasks:
        if not isinstance(t,dict) or set(t)-allowed or not isinstance(t.get('id'),str) or not re.fullmatch('[A-Za-z0-9_-]{1,80}',t['id']):raise ValueError('task identity/fields')
        ids.append(t['id'])
        deps=t.get('depends',[])
        if not isinstance(deps,list) or any(not isinstance(x,str) for x in deps) or len(set(deps))!=len(deps):raise ValueError('task dependencies')
        op=t.get('operation')
        if not isinstance(op,str) or op not in registry or op in GRAPHS:raise ValueError('unknown/nested task operation')
        a=t.get('args',{})
        if not isinstance(a,dict):raise ValueError('task args')
        bind(registry[op]['signature'],a)
        if kind=='inline' and (registry[op]['kind']!='pure' or op=='capabilities'):raise ValueError('inline legacy graph is pure-only; use execute_pipeline')
    if len(set(ids))!=len(ids):raise ValueError('duplicate task IDs')
    if any(set(t.get('depends',[]))-set(ids) for t in tasks):raise ValueError('unknown dependency')
    pending={t['id']:set(t.get('depends',[])) for t in tasks};done=set()
    while pending:
        ready={k for k,d in pending.items() if d<=done}
        if not ready:raise ValueError('cyclic dependencies')
        for k in ready:del pending[k]
        done|=ready
def normalize(r,entry):
    if not isinstance(r,dict):raise ValueError('operation must return an object')
    if 'pass' not in r:
        if not entry['info']:raise ValueError('operation lacks explicit verdict')
        r={**r,'pass':True,'verdict_scope':'execution_only'}
    if type(r['pass']) is not bool:raise ValueError('operation verdict must be boolean')
    json.dumps(r,allow_nan=False)
    return r
