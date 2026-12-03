import sys,unittest,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from ark_deep_knowledge import knowledge_snapshot,knowledge_retrieve,dimension_conflicts,experiment_select
from ark_quality import sha
class Knowledge(unittest.TestCase):
 def test_receipt(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'data').write_text('verified test')
   s=knowledge_snapshot(p,[dict(id='x',text='wheel diameter',tags=['truck'],status='experiment',artifacts=['data'])]);(p/'kb.json').write_text(json.dumps(s))
   self.assertEqual(knowledge_retrieve(p,'kb.json','wheel')['results'][0]['id'],'x')
   (p/'data').write_text('changed');r=knowledge_retrieve(p,'kb.json','wheel');self.assertFalse(r['pass']);self.assertEqual(r['stale'],['x'])
 def test_dimension(self):
  m=[dict(part='cab',dimension='width',source='a',meters=2.5,uncertainty_m=.05),dict(part='cab',dimension='width',source='b',meters=2.7,uncertainty_m=.05)]
  self.assertFalse(dimension_conflicts(m)['pass'])
 def test_experiment(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);cand=[]
   for id,v in [('a',.8),('b',.95)]:
    (p/id).write_text(id);(p/(id+'.json')).write_text(json.dumps({'pass':True,'artifact_sha256':sha(p/id),'metrics':{'quality':v}}));cand.append({'id':id,'artifact':id,'report':id+'.json'})
   self.assertEqual(experiment_select(p,[{'metric':'quality','direction':'max','threshold':.9,'weight':1}],cand)['selected'],'b')
   (p/'b').write_text('changed')
   with self.assertRaises(ValueError):experiment_select(p,[{'metric':'quality','direction':'max','threshold':.9,'weight':1}],cand)
