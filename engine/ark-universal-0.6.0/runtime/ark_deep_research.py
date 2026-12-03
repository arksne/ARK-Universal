"""Structured research records, dependency plans and local retrieval. No invented search or evidence."""
import re, math, collections, json, ast, os
from urllib.parse import urlsplit
from ark_quality import req, ids, path, sha
import networkx as nx

def evidence_audit(sources,claims,min_independent=2):
    req(type(min_independent) is int and 1<=min_independent<=20,'source threshold')
    req(len(sources)<=5000 and len(claims)<=5000,'research budget')
    if sources:ids([s['id'] for s in sources])
    ids([c['id'] for c in claims])
    by={s['id']:s for s in sources}
    for s in sources:
        req(all(isinstance(s[k],str) and s[k].strip() for k in ('origin','locator','source_type')),'source provenance')
        req(s['source_type'] in ('primary','secondary','experiment','local'),'source category')
    rows=[]
    for c in claims:
        req(isinstance(c['text'],str) and c['text'].strip() and type(c['required']) is bool,'claim schema')
        support=set();conflict=[];primary=False
        for e in c['evidence']:
            req(e['source'] in by and e['stance'] in ('support','contradict','context') and isinstance(e['excerpt'],str) and e['excerpt'].strip(),'evidence link')
            s=by[e['source']]
            if e['stance']=='support':
                support.add(s['origin']);primary|=s['source_type'] in ('primary','experiment','local')
            if e['stance']=='contradict':conflict.append(s['id'])
        status='conflict' if conflict else 'supported' if len(support)>=min_independent and primary else 'insufficient'
        rows.append({'id':c['id'],'text':c['text'],'status':status,'independent_origins':sorted(support),'contradictions':conflict,'required':c['required']})
    return {'pass':all(not c['required'] or c['status']=='supported' for c in rows),'claims':rows,'gaps':[c['id'] for c in rows if c['status']!='supported'],'scope':'authored evidence graph, origin independence and contradiction gate; does not establish factual truth or fetch sources'}

def dependency_plan(tasks):
    req(isinstance(tasks,list) and len(tasks)<=5000,'task budget');names=ids([t['id'] for t in tasks]);g=nx.DiGraph();g.add_nodes_from(sorted(names))
    for t in tasks:
        req(isinstance(t['depends'],list) and len(t['depends'])==len(set(t['depends'])) and set(t['depends'])<=names,'missing or duplicate dependency')
        g.add_edges_from((d,t['id']) for d in t['depends'])
    if not nx.is_directed_acyclic_graph(g):return {'pass':False,'cycle':[list(e) for e in nx.find_cycle(g)]}
    return {'pass':True,'waves':[sorted(w) for w in nx.topological_generations(g)],'dependencies':[[a,b] for a,b in sorted(g.edges)],'scope':'dependency schedule, not parallel execution authorization'}

def tokens(s):return re.findall(r'[\w]+',s.casefold(),re.UNICODE)
def knowledge_search(records,query,limit=10):
    req(type(limit) is int and 1<=limit<=100 and isinstance(query,str) and query.strip(),'query')
    req(len(records)<=20000,'record budget')
    if not records:return []
    ids([r['id'] for r in records])
    docs=[collections.Counter(tokens(r['text']+' '+' '.join(r.get('tags',[])))) for r in records];df=collections.Counter()
    for d in docs:df.update(d.keys())
    q=set(tokens(query));scores=[];avg=sum(sum(d.values()) for d in docs)/len(docs)
    for r,d in zip(records,docs):
        length=sum(d.values());score=0
        for term in q:
            f=d[term]
            if f:score+=math.log(1+(len(docs)-df[term]+.5)/(df[term]+.5))*f*2.2/(f+1.2*(.25+.75*length/max(avg,1)))
        if score>0:scores.append({'id':r['id'],'score':score,'text':r['text'][:2000],'tags':r.get('tags',[])})
    return sorted(scores,key=lambda r:(-r['score'],r['id']))[:limit]

def code_inspect(root,files):
    ids(files);req(len(files)<=1000,'file budget');rows=[]
    for name in files:
        p=path(root,name);req(p.suffix=='.py' and p.stat().st_size<=1000000,'Python source only / size budget')
        tree=ast.parse(p.read_text(encoding='utf-8-sig'),filename=name)
        symbols=[];imports=[]
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):symbols.append({'name':node.name,'kind':type(node).__name__,'line':node.lineno,'end':node.end_lineno})
            elif isinstance(node,ast.Import):imports.extend(x.name for x in node.names)
            elif isinstance(node,ast.ImportFrom):imports.append('.'*node.level+(node.module or ''))
        rows.append({'file':name,'sha256':sha(p),'symbols':sorted(symbols,key=lambda x:x['line']),'imports':sorted(set(imports))})
    return {'pass':True,'files':rows,'scope':'Python AST structure, not general program semantics or execution'}

def impact_analysis(edges,changed):
    req(len(edges)<=100000 and isinstance(changed,list),'graph budget');g=nx.DiGraph()
    for edge in edges:
        req(isinstance(edge,list) and len(edge)==2 and all(isinstance(n,str) and n for n in edge),'dependency edge')
        g.add_edge(*edge)
    g.add_nodes_from(changed);return {'pass':True,'affected':sorted(set(changed).union(*(nx.descendants(g,n) for n in changed))),'scope':'declared dependency->dependent edges, not inferred causality'}

def resource_snapshot():
    import psutil,shutil,sys,importlib.util
    m=psutil.virtual_memory()
    deps=['cv2','open3d','trimesh','fcl','scipy','networkx','sympy','pycolmap','tree_sitter','pxr','mujoco','z3','qdrant_client','playwright','pywinauto','opentelemetry']
    return {'pass':True,'python':sys.version,'cpu_logical':psutil.cpu_count(),'ram_total_bytes':m.total,'ram_available_bytes':m.available,'modules':{n:bool(importlib.util.find_spec(n)) for n in deps},'executables':{n:shutil.which(n) for n in ('colmap','codeql','nvidia-smi','blender')},'scope':'availability probe, not verified integration or GPU/VRAM measurement'}

def research_plan(question,depth='R3'):
    req(isinstance(question,str) and question.strip() and depth in ('R1','R2','R3','R4','R5'),'research request')
    steps=['define scope, date, acceptance and uncertainty','query primary sources and record locators','cross-check claims and trace shared origins','compare alternatives and record contradictions','run bounded reproducible experiments and independent checks']
    n=int(depth[1]);return {'pass':True,'question':question,'depth':depth,'steps':steps[:max(3,n)],'target_independent_sources':[1,2,3,3,4][n-1],'search_round_budget':[1,2,4,6,8][n-1],'experiment_budget':[0,0,1,3,6][n-1],'scope':'planning targets for agent, not mandatory source count or web retrieval by this CPU operation'}

def symbolic_check(expression,variables):
    # Deliberately no sympify/eval of arbitrary code. Polynomial coefficient equality only.
    import sympy as s
    ids(variables);req(len(variables)<=8 and len(expression)<=1000,'symbolic budget')
    xs=s.symbols(variables);lookup=dict(zip(variables,xs))
    def walk(n):
        if isinstance(n,ast.Constant) and type(n.value) is int and abs(n.value)<=1000000:return s.Integer(n.value)
        if isinstance(n,ast.Name) and n.id in lookup:return lookup[n.id]
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub):return -walk(n.operand)
        if isinstance(n,ast.BinOp):
            if isinstance(n.op,ast.Pow):
                req(isinstance(n.right,ast.Constant) and type(n.right.value) is int and 0<=n.right.value<=8,'bounded power');return walk(n.left)**n.right.value
            if isinstance(n.op,ast.Add):return walk(n.left)+walk(n.right)
            if isinstance(n.op,ast.Sub):return walk(n.left)-walk(n.right)
            if isinstance(n.op,ast.Mult):return walk(n.left)*walk(n.right)
        raise ValueError('unsupported symbolic syntax')
    tree=ast.parse(expression,mode='eval');req(len(list(ast.walk(tree)))<=100,'expression complexity')
    # Nested powers and products could cause exponential expansions. Restrict degree before expansion.
    def degree(n):
        if isinstance(n,ast.Constant):return 1
        if isinstance(n,ast.Name):return 1
        if isinstance(n,ast.UnaryOp):return degree(n.operand)
        if isinstance(n,ast.BinOp):
            if isinstance(n.op,ast.Pow):
                req(isinstance(n.right,ast.Constant) and type(n.right.value) is int and 0<=n.right.value<=8,'bounded power');return degree(n.left)*n.right.value
            return degree(n.left)+degree(n.right) if isinstance(n.op,ast.Mult) else max(degree(n.left),degree(n.right))
        raise ValueError('unsupported expression')
    req(degree(tree.body)<=8,'degree budget');p=s.Poly(walk(tree.body),*xs)
    return {'pass':bool(p.is_zero),'polynomial':str(p.as_expr()),'scope':'exact polynomial identity equals zero'}
