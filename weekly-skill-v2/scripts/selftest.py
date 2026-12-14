"""Offline regression probes on the fictional example, with controlled one-fault variants."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import json
from materials import read,check_sources,fields,sha
from diagram import diagram
from charts import chart
from revise import revise,parse
from run import contract_checks

home=Path(__file__).resolve().parents[1]/'examples'
p=read(home/'plan.json')
probes={}
def check(name,test):
    if not test: raise AssertionError(name)
    probes[name]='ok'

def draw(q,issues):
    links={}
    check_sources(home/'input',q['refs'],issues)
    svg,_=diagram(q,links,issues)
    return svg,links

issues=[]
s,links=draw(p,issues)
check('valid inputs',not issues and len(links)==12)
check('repeatable layout',s==draw(p,[])[0])
check('true return',links['r']['points'][-1]==(148,372))
for test,trigger in [('reverse','missing or reversed'),('bad quote','quote not located'),
                     ('unknown ref','unbound evidence'),('overlap','overlap'),('missing edge','missing or reversed')]:
    q=deepcopy(p)
    if test=='reverse': q['edges'][0].update(src='P1',dst='T1')
    if test=='bad quote': q['refs']['loop']['quote']='fictitious'
    if test=='unknown ref': q['nodes'][0]['ref']='none'
    if test=='overlap': q['nodes'][1]['at']=[.42,1]
    if test=='missing edge': q['edges'].pop(1)
    errors=[]; draw(q,errors)
    check(test,any(trigger in t for t in errors))
check('fields',fields({'properties':{'abc':{}},'required':['abc']})==['abc'])
check('nested missing',bool(contract_checks({'properties':{'x':{'required':['y']}}},{'x':{}})))
with TemporaryDirectory() as temp:
    root=Path(temp); f=root/'old.svg'
    f.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="60"><g id="g"><text id="t">A</text><text id="k">A</text></g></svg>',encoding='utf-8')
    h=sha(f)
    q=dict(mode='edit',file='old.svg',refs=p['refs'],ops=[dict(id='t',was='A',text='B',ref='loop',reason='exercise patch')])
    text,report=revise(q,root,root,{},[])
    check('source protected',sha(f)==h and report['protected_before']==report['protected_after'])
    check('targeted edit',[e.text for e in parse(text).iter() if e.get('id') in ('t','k')]==['B','A'])
    q['ops']=[dict(match='A',text='B')]
    try: revise(q,root,root,{},[])
    except ValueError as e: check('ambiguous target','matches 2' in str(e))
    else: raise AssertionError('nonunique selection accepted')
    (root/'demo.csv').write_text('x,y,err\n1,3.2,0.3\n3,4.7,0.1\n',encoding='utf-8')
    q=dict(file='demo.csv',x='x',xlabel='x',ylabel='y',title='Example',caption='Demo',refs=p['refs'],
           series=[dict(y='y',error='err',ref='loop')])
    links={}; chart(q,root,links,[])
    check('raw columns',links['s1-r2']['y']=='4.7' and links['s1-r1']['error']=='0.3')
    q['ylim']=[3,5]
    try: chart(q,root,{},[])
    except ValueError: check('clipped error bar',True)
    else: raise AssertionError('clipping accepted')
print(json.dumps(probes,indent=2))
