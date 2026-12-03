"""Read-only structural audit of current owned files and runtime registration.
Not a claim of semantic review or functional coverage. No vendor traversal."""
import ast,collections,hashlib,importlib.metadata as md,inspect,json,re,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[2]
runtime=root/'engine/ark-universal-2.1.0/runtime'
sys.path.insert(0,str(runtime))
import ark_v20 as ark
def run(*args):return subprocess.check_output(args,cwd=root).decode('utf8').strip()
names=set(run('git','ls-files','--cached','--others','--exclude-standard','-z').split('\0'))
files=[];test_text={};dupes=collections.defaultdict(list)
for n in sorted(names):
 p=root/n
 if not n.startswith(('engine/','mcp/','plugin/','docs/')) or n.startswith('docs/audit/') or p.suffix.lower() not in ('.py','.js','.mjs','.lua','.ps1','.md','.json','.html'):continue
 if not p.is_file() or not p.resolve().is_relative_to(root):continue
 raw=p.read_bytes();sha=hashlib.sha256(raw).hexdigest();dupes[sha].append(n)
 row={'path':n,'sha256':sha,'bytes':len(raw),'status':'STRUCTURAL_ONLY'}
 try:
  s=raw.decode('utf-8-sig');row['lines']=len(s.splitlines())
  if p.suffix=='.py':
   t=ast.parse(s);row['syntax']='PASS';row['imports']=sorted({a.name for x in ast.walk(t) if isinstance(x,ast.Import) for a in x.names}|{x.module or '' for x in ast.walk(t) if isinstance(x,ast.ImportFrom)})
  elif p.suffix in ('.js','.mjs'):
   r=subprocess.run(['node','--check',str(p)],capture_output=True,timeout=10)
   row['syntax']='PASS' if r.returncode==0 else 'FAIL'
  if '/tests/' in n and p.suffix in ('.py','.mjs','.js','.ps1'):test_text[n]=s
 except (SyntaxError,UnicodeError,subprocess.TimeoutExpired) as e:row['syntax']='FAIL';row['error']=type(e).__name__
 files.append(row)
reg=ark.operation_registry();ops=[]
for n,e in sorted(reg.items()):
 sig=e['signature'];required=[x.name for x in sig.parameters.values() if x.default is inspect.Parameter.empty]
 refs=[p for p,s in test_text.items() if re.search(r'(?<![\w])'+re.escape(n)+r'(?![\w])',s)]
 fn=e['fn'];src=inspect.getsourcefile(fn);line=inspect.getsourcelines(fn)[1]
 ops.append({'operation':n,'signature':str(sig),'required':required,'origin':e['origin'],'kind':e['kind'],'source':str(Path(src).resolve().relative_to(root)).replace('\\','/'),'line':line,'test_reference_candidates':refs,'structural_extra_parameter_test':'PASS in test_broad_audit (when executed)','semantic_coverage':'NOT_CERTIFIED'})
workers=[{'name':n,'file':str(p.relative_to(root)).replace('\\','/'),'exists':p.is_file(),'mode':m,'requires_source':s,'functional_coverage':'NOT_CERTIFIED'} for n,(p,m,s) in ark.WORKERS.items()]
npm=json.loads((root/'mcp/package-lock.json').read_text(encoding='utf8'))
licenses=[{'name':n,'version':v.get('version'),'declared_license':v.get('license'),'dev':v.get('dev',False)} for n,v in npm['packages'].items() if n]
core=[]
for line in (root/'requirements-core.txt').read_text().splitlines():
 if line and not line.startswith('#'):
  n,version=line.split('==');rec={'name':n,'pinned':version}
  try:
   d=md.distribution(n);rec.update(installed=d.version,declared_expression=d.metadata.get('License-Expression'),license_classifiers=[v for v in d.metadata.get_all('Classifier',[]) if v.startswith('License ::')])
  except md.PackageNotFoundError:rec['installed']=None
  core.append(rec)
out={'baseline':run('git','rev-parse','HEAD'),'scope':'current tracked/untracked owned structural files; candidate test references are lexical, not proof; no vendor/assets/state traversal; licenses declared metadata, not rights audit','files':files,'identical_groups':[v for v in dupes.values() if len(v)>1],'operations':ops,'workers':workers,'dependency_license_inventory':{'npm_lock_packages':licenses,'python_core':core}}
path=root/'docs/audit/CURRENT_INVENTORY.json'
path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps({'files':len(files),'unique':len(dupes),'syntax':dict(collections.Counter(x.get('syntax','NOT_CHECKED') for x in files)),'operations':len(ops),'required_operations':sum(bool(x['required']) for x in ops),'operation_test_reference_candidates':sum(bool(x['test_reference_candidates']) for x in ops),'workers':len(workers),'worker_scripts_present':sum(x['exists'] for x in workers),'npm_packages':len(licenses),'npm_missing_license_metadata':sum(not x['declared_license'] for x in licenses),'python_core':len(core)},indent=2))
