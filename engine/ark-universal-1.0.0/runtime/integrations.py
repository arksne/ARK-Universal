"""Optional external integrations. No imports or downloads on probe."""
import importlib.util
def probe():
 names={'duckdb':'duckdb','z3':'z3','tree_sitter':'tree_sitter','tree_sitter_python':'tree_sitter_python','hypothesis':'hypothesis','mujoco':'mujoco','mediapipe':'mediapipe','pxr':'pxr','optuna':'optuna','torch':'torch','build123d':'build123d'}
 return {k:importlib.util.find_spec(v) is not None for k,v in names.items()}
def tabular_summary(rows,column):
 import duckdb
 if not rows or len(rows)>100000:raise ValueError('row budget')
 values=[float(r[column]) for r in rows]
 c=duckdb.connect(':memory:',config={'enable_external_access':'false'})
 try:
  c.execute('create table vals(v double)');c.executemany('insert into vals values (?)',[(v,) for v in values])
  r=c.execute('select count(*),min(v),max(v),avg(v) from vals').fetchone()
  return {'pass':True,'count':r[0],'min':r[1],'max':r[2],'mean':r[3]}
 finally:c.close()
def linear_constraints(variables,constraints):
 import z3
 if not 1<=len(variables)<=64 or len(set(variables))!=len(variables) or len(constraints)>256:raise ValueError('constraint bounds')
 vs={n:z3.Real(n) for n in variables};s=z3.Solver();s.set(timeout=2000)
 for c in constraints:
  ex=sum(z3.RealVal(str(w))*vs[n] for n,w in c['terms'].items());rhs=z3.RealVal(str(c['rhs']))
  s.add({'eq':ex==rhs,'le':ex<=rhs,'ge':ex>=rhs}[c['op']])
 r=s.check();return {'pass':r==z3.sat,'status':str(r),'model':{n:str(s.model().eval(v,model_completion=True)) for n,v in vs.items()} if r==z3.sat else {}}
def python_structure(source):
 from tree_sitter import Language,Parser
 import tree_sitter_python
 if len(source)>1000000:raise ValueError('source budget')
 parser=Parser(Language(tree_sitter_python.language()));t=parser.parse(source.encode())
 stack=[t.root_node];out=[]
 while stack:
  n=stack.pop()
  if n.type in ('function_definition','class_definition'):
   name=n.child_by_field_name('name');out.append({'type':n.type,'name':name.text.decode(),'line':n.start_point.row+1})
  stack.extend(reversed(n.named_children))
 return {'pass':not t.root_node.has_error,'symbols':out}
