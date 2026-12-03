"""Explicit compatibility adapters, not another CLI or fallback dispatcher."""
import inspect
from pathlib import Path
import ark_v6 as v6
from ark_visual import safe,digest
old=v6.legacy.old
PURE={**v6.PURE,**v6.legacy.adaptive.OPERATIONS,**v6.legacy.q.OPERATIONS}
PURE['knowledge_search']=lambda records,query,limit=10:{'pass':True,'results':v6.research.knowledge_search(records,query,limit)}
ROOT=dict(v6.ROOT)
INFO={'profile','reference','calibrate','triangulate','spring','material_sample','uv','profile_v4'}

def collision_candidates(bounds,max_pairs=200000,margin=0):
    r=v6.legacy.adaptive.broadphase(bounds,max_pairs,margin)
    return {**r,'pass':r['complete'] is True}
PURE['collision_candidates']=collision_candidates
def root_adapter(fn,params):
    fn.__signature__=inspect.Signature([inspect.Parameter('root',inspect.Parameter.POSITIONAL_OR_KEYWORD)]+params)
    return fn
def param(n,default=inspect.Parameter.empty):
    return inspect.Parameter(n,inspect.Parameter.KEYWORD_ONLY,default=default)
def mesh_adapter(fn,kind):
    def call(root,**a):
        if kind=='read':return fn(v6.mesh(root,a.pop('mesh')),**a)
        name=a.pop('mesh_output')
        if kind=='generate':
            m=fn(**a)
            if not m.is_volume:raise ValueError('generated mesh invalid')
            return {'pass':True,'mesh':v6.export(root,name,m),'scope':'legacy parametric geometry; not engineering certification'}
        m,r=fn(v6.mesh(root,a.pop('mesh')),**a) if kind=='repair' else fn(**a)
        if r['pass']:r['mesh']=v6.export(root,name,m)
        return r
    params=list(inspect.signature(fn).parameters.values())
    if kind in ('read','repair'):params=params[1:]
    return root_adapter(call,[param('mesh')]*(kind in ('read','repair'))+[param('mesh_output')]*(kind!='read')+[param(p.name,p.default) for p in params])
for n,f in v6.MESH.items():ROOT[n]=mesh_adapter(f,'read')
for n,f in v6.GEN.items():ROOT[n]=mesh_adapter(f,'generate')
for n,f in v6.REPAIR.items():ROOT[n]=mesh_adapter(f,'repair')
ROOT['surface_reconstruct']=mesh_adapter(v6.geo.surface_reconstruct,'surface')
for n,f in v6.legacy.g.GENERATORS.items():ROOT[n]=mesh_adapter(f,'generate')
def cylinder_assembly(root,mesh_outputs,**a):
    if set(mesh_outputs)!={'barrel','rod','cap'}:raise ValueError('component output names')
    return {'pass':True,'parts':{k:v6.export(root,mesh_outputs[k],m) for k,m in v6.geo.cylinder_assembly(**a).items()},'scope':'rigid visual prototype'}
ROOT['cylinder_assembly']=root_adapter(cylinder_assembly,[param('mesh_outputs')]+[param(p.name,p.default) for p in inspect.signature(v6.geo.cylinder_assembly).parameters.values()])
def receipt(root,files):return {'pass':True,'hashes':v6.legacy.q.receipt(root,files)}
def verify_receipt(root,hashes):return v6.legacy.q.verify(root,hashes)
def bound_review(root,asset,technical_report,required_views,views):
    return v6.legacy.ark_review.review(root,dict(asset=asset,technical_report=technical_report,required_views=required_views,views=views))
def generate(root,kind,parameters,mesh_output):
    m=old.generate(kind,parameters);r=old.topology(m)
    if r['pass']:r['mesh']=v6.export(root,mesh_output,m)
    return {'pass':r['pass'],'topology':r,'scope':'legacy generator, explicit artifact'}
def legacy_visual_hull(root,masks,projections,bounds,step,mesh_output):
    m=old.visual_hull([old.mask(safe(root,n)) for n in masks],projections,bounds,step)
    r=old.topology(m)
    if r['pass']:r['mesh']=v6.export(root,mesh_output,m)
    return {'pass':r['pass'],'topology':r}
def detail(root,mesh,amplitude,frequency,mesh_output):
    m=old.detail(old.load_mesh(safe(root,mesh)),amplitude,frequency);r=old.topology(m)
    if r['pass']:r['mesh']=v6.export(root,mesh_output,m)
    return {'pass':r['pass'],'topology':r}
def uv(root,mesh,mesh_output):
    m=old.uv_atlas(old.load_mesh(safe(root,mesh)))
    return {'mesh':v6.export(root,mesh_output,m),'vertices':len(m.vertices)}
def reference(root,mask):return old.reference_info(old.mask(safe(root,mask)))
def fidelity(root,reference,candidate,threshold=.95):return old.fidelity(old.mask(safe(root,reference)),old.mask(safe(root,candidate)),threshold)
def surface_distance(root,reference,candidate,count=10000,tolerance=.01):return old.surface_distance(old.load_mesh(safe(root,reference)),old.load_mesh(safe(root,candidate)),count,tolerance)
def topology(root,mesh,closed=True):return old.topology(old.load_mesh(safe(root,mesh)),closed=closed)
def continuity(root,mesh,limit_deg=35):return old.continuity(old.load_mesh(safe(root,mesh)),limit_deg)
def collision(root,a,b):return old.collision(old.load_mesh(safe(root,a)),old.load_mesh(safe(root,b)))
def material_sample(root,image,mask):
    im=old.cv2.imread(str(safe(root,image)))
    if im is None:raise ValueError('unreadable image')
    return old.material_sample(old.cv2.cvtColor(im,old.cv2.COLOR_BGR2RGB),old.mask(safe(root,mask)))
def optimize_mask(root,reference,candidate,radius=12):return old.optimize_mask(old.mask(safe(root,reference)),old.mask(safe(root,candidate)),radius)
def refine_loft(root,reference,candidates,mesh_output,samples=3000,tolerance=.01,max_attempts=8):
    target=old.load_mesh(safe(root,reference))
    def evaluate(c):
        m=old.loft(**c);t=old.topology(m);d=old.surface_distance(target,m,count=samples,tolerance=tolerance)
        return {'pass':t['pass'] and d['pass'],'score':-d['p95'],'distance':d,'topology':t}
    r=old.refine(candidates,evaluate,max_attempts)
    if r['pass']:r['mesh']=v6.export(root,mesh_output,old.loft(**r['selected']['candidate']))
    return r
def profile():return old.PROFILE.copy()
def triangulate(projections,observations):return {'positions':old.triangulate(projections,observations).tolist()}
def spring(target,fps=30,frequency=3,damping=.85):return {'positions':old.spring(target,fps,frequency,damping).tolist()}
PURE.update({n:f for n,f in [('profile',profile),('calibrate',old.calibrate),('triangulate',triangulate),('spring',spring),('animation_qa',old.animation_qa),('completeness',old.completeness),('accept',old.accept)]})
ROOT.update({f.__name__:f for f in [receipt,verify_receipt,bound_review,generate,legacy_visual_hull,detail,uv,reference,fidelity,surface_distance,topology,continuity,collision,material_sample,optimize_mask,refine_loft]})
