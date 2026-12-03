"""Deterministic execution graph, bounded candidate selection, local receipts."""
import hashlib,json,networkx as nx,time,math
from pathlib import Path
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def safe(root,n):
 p=(root/n).resolve()
 if not p.is_relative_to(root.resolve()):raise ValueError('path escape')
 return p
def plan(tasks):
 if len(tasks)>1000:raise ValueError('task budget')
 ids=[t['id'] for t in tasks]
 if len(set(ids))!=len(ids):raise ValueError('duplicate ids')
 g=nx.DiGraph();g.add_nodes_from(ids)
 for t in tasks:
  for d in t.get('depends',[]):
   if d not in ids:raise ValueError('unknown dependency')
   g.add_edge(d,t['id'])
 if not nx.is_directed_acyclic_graph(g):raise ValueError('cyclic dependency')
 return {'pass':True,'waves':[sorted(w) for w in nx.topological_generations(g)]}
def artifact_verify(root,artifacts):
 rows=[]
 for a in artifacts:
  p=safe(root,a['file']);h=digest(p) if p.is_file() else None
  rows.append({'file':a['file'],'actual':h,'pass':h==a['sha256'] and h is not None})
 return {'pass':bool(rows) and all(r['pass'] for r in rows),'artifacts':rows}
def execute_graph(root,tasks,dispatch,max_tasks=64):
 if not 1<=len(tasks)<=max_tasks<=256:raise ValueError('bounded tasks')
 waves=plan(tasks)['waves'];by={t['id']:t for t in tasks};results={}
 for wave in waves:
  for id in wave:
   t=by[id]
   if any(not results[d]['pass'] for d in t.get('depends',[])):
    results[id]={'pass':False,'status':'blocked'};continue
   try:
    r=dispatch(t['operation'],dict(t.get('args',{})),root,allow_graph=False)
    results[id]={'pass':bool(r.get('pass',False)),'status':'completed','result':r}
   except Exception as e:results[id]={'pass':False,'status':'failed','error':str(e)}
 return {'pass':all(r['pass'] for r in results.values()),'results':results}
def candidate_select(candidates,criteria):
 if not candidates or not criteria:raise ValueError('empty candidates/criteria')
 if len({c['id'] for c in candidates})!=len(candidates):raise ValueError('duplicate candidate IDs')
 accepted=[]
 for c in candidates:
  if c.get('pass') is not True:continue
  score=0;ok=True
  for k in criteria:
   v=c['metrics'][k['key']];direction=k['direction'];limit=k['threshold'];w=k.get('weight',1)
   if direction not in ('min','max') or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in (v,limit,w)) or w<0:raise ValueError('invalid/nonfinite criterion or metric')
   if (direction=='min' and v>limit) or (direction=='max' and v<limit):ok=False
   score+=w*(v if direction=='max' else -v)
  if not math.isfinite(score):raise ValueError('nonfinite score')
  if ok:accepted.append((score,c['id']))
 accepted.sort(key=lambda x:(-x[0],x[1]))
 return {'pass':bool(accepted),'ranked':[{'id':i,'score':s} for s,i in accepted]}
