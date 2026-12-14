"""Agent-facing entry point. First save the master, then render and verify the derivatives."""
import argparse, json, sys, time, re, platform, traceback
from pathlib import Path
sys.dont_write_bytecode=True
from materials import inspect,read,save,sha,inside,fields,check_sources
from diagram import diagram
from charts import chart
from revise import revise
from export import export
VERSION='2.0.0'
PENDING='review pending / inspect source, proof.png and PDF, then run review'

def missing(value):
    return value is None or (isinstance(value,str) and not value.strip())

def contract_checks(contract,response):
    """Only check structural conditions expressed unambiguously. No invented answers."""
    errors=[]
    def visit(spec,answer,where):
        if not isinstance(spec,dict): return
        typ=spec.get('type')
        types={'object':dict,'array':list,'string':str,'boolean':bool,'integer':int,'number':(int,float)}
        if isinstance(typ,str) and typ in types and not isinstance(answer,types[typ]):
            errors.append('type '+where+' needs '+typ)
        if 'enum' in spec and isinstance(spec['enum'],list) and answer not in spec['enum']:
            errors.append('value outside enum '+where)
        if isinstance(answer,dict):
            for k in spec.get('required',[]) if isinstance(spec.get('required'),list) else []:
                if isinstance(k,str) and missing(answer.get(k)): errors.append('required / '+where+'.'+k)
            for k,v in spec.get('properties',{}).items() if isinstance(spec.get('properties'),dict) else []:
                if k in answer: visit(v,answer[k],where+'.'+k)
        if isinstance(answer,list) and 'items' in spec:
            for i,v in enumerate(answer): visit(spec['items'],v,where+f'[{i}]')
    visit(contract,response,'result')
    return errors

def run(args):
    started=time.monotonic()
    root,work,out=args.input.resolve(),args.work.resolve(),args.out.resolve()
    for f in (work,out):
        if root==f or root in f.parents: raise ValueError('work and output must be outside input')
        f.mkdir(parents=True,exist_ok=True)
    if work==out: raise ValueError('use separate work and output directories')
    case=read(root/'case.json'); contract=case.get('output_contract',{})
    case_id=case.get('case_id')
    plan=read(args.plan)
    base=plan.get('stem','figure')
    if not re.fullmatch(r'[\w.-]+',base) or base.startswith('.') or base in ('result','audit','plan','history'):
        raise ValueError('bad stem')
    master=out/(base+'.svg')
    problems=[]; links={}; sources={}; mapping={}; checks={}; artifacts=[]
    target=out/'result.json'
    if target.exists():
        previous=read(target)
        if previous.get('case_id')!=case_id: raise ValueError('use a fresh output dir per case')
        # Archive only our own previously exported versions, never inputs or unrelated files.
        if previous.get('method_version')==VERSION:
            import shutil
            archive=work/('previous-'+str(time.time_ns()))
            archive.mkdir()
            for item in previous.get('artifacts',[]):
                if not isinstance(item,dict) or item.get('role') not in ('editable','export'): continue
                f=out/item['path']
                if f.is_file() and f.resolve().parent==out and sha(f)==item.get('sha256'):
                    shutil.move(str(f),str(archive/f.name))
    history=out/'history.json'
    changes=read(history) if history.is_file() else []
    answers=plan.get('answers',{})
    def checkpoint(status,extra=()):
        data=dict(case_id=case_id,status=status,main_result=plan.get('caption') or plan.get('title'),
                  editable_source=master.name if any(r['role']=='editable' for r in artifacts) else None,
                  exports=[r['path'] for r in artifacts if r['role']=='export'],artifacts=artifacts,
                  sources=sources,element_map=links,data_mapping=mapping,checks=checks,
                  uncertainties=plan.get('uncertainties',[]),changes=changes,review=plan.get('review',{}),
                  method_version=VERSION,run_seconds=round(time.monotonic()-started,3))
        for k,v in answers.items():
            if k in ('case_id','status','issues','unmapped_contract_fields'): continue
            data[k]=v
        missing_keys=[]
        for k in fields(contract):
            if k not in data: data[k]=None
            if missing(data[k]): missing_keys.append(k)
        data['unmapped_contract_fields']=missing_keys
        errors=contract_checks(contract,data)
        data['issues']=list(dict.fromkeys(problems+list(extra)+errors))
        if (data['issues'] or missing_keys) and status=='complete': data['status']='partial'
        save(target,data)
        return data
    def artifact(f,role):
        artifacts.append(dict(path=f.name,role=role,bytes=f.stat().st_size,sha256=sha(f)))
    save(out/'plan.json',plan)
    checkpoint('partial',['rendering in progress'])
    mode=plan.get('mode','graph')
    reason=plan.get('change','initial build' if not changes else '')
    try:
        if not reason: problems.append('describe revision in change')
        if case_id is None: problems.append('missing case_id')
        if 'case_id' in plan and plan['case_id']!=case_id: raise ValueError('wrong case_id')
        if not plan.get('refs'): problems.append('no source citations')
        sources=check_sources(root,plan.get('refs',{}),problems)
        if not plan.get('caption'): problems.append('missing caption')
        before=None
        if mode=='graph': text,mapping=diagram(plan,links,problems)
        elif mode=='chart': text,mapping=chart(plan,root,links,problems)
        elif mode in ('edit','custom'):
            text,mapping=revise(plan,root,work,links,problems)
            if mode=='edit': before=inside(root,plan['file']).read_text(encoding='utf-8-sig')
        else: raise ValueError('mode must be graph, chart, edit, custom')
        for key in plan.get('required_ids',[]):
            if key not in links: problems.append('missing required element / '+key)
        master.write_text(text,encoding='utf-8')
        artifact(master,'editable')
        entry=dict(revision=len(changes)+1,action=reason,source_ids=list(sources),master=sha(master),
                   plan=sha(out/'plan.json'),case_sha256=sha(root/'case.json'),mode=mode,
                   manual_confirmation=plan.get('manual_confirmation','not recorded'))
        if (root/'task.md').exists(): entry['task_sha256']=sha(root/'task.md')
        if changes: entry['previous_master']=changes[-1].get('master')
        changes.append(entry)
        save(history,changes)
        checkpoint('partial',['checking exports'])
        checks=export(master,plan,work,problems,before)
        for suffix in ('.png','.pdf'):
            f=master.with_suffix(suffix)
            if f.exists() and checks.get('engine') and not checks.get('render_error'): artifact(f,'export')
        if mode=='edit' and sha(inside(root,plan['file']))!=mapping['base_sha256']:
            problems.append('source changed')
        problems.append(PENDING)
        if plan.get('unresolved'): problems.append('unresolved / '+str(plan['unresolved']))
    except Exception as e:
        problems.append(type(e).__name__+' / '+str(e))
        (work/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
        print(traceback.format_exc()[-1300:],file=sys.stderr)
    save(out/'audit.json',dict(sources=sources,element_map=links,render=checks,mapping=mapping,
         changes=changes,case_id=case_id,contract=contract,version=VERSION,python=platform.python_version()))
    for filename in ('audit.json','plan.json','history.json'):
        if (out/filename).exists(): artifact(out/filename,'record')
    state='complete' if any(a['role']=='editable' for a in artifacts) else 'failed'
    result=checkpoint(state)
    print(json.dumps({k:result[k] for k in ('case_id','status','issues','unmapped_contract_fields')},ensure_ascii=False)[:3200])
    print('Files:',', '.join(a['path'] for a in artifacts),' | Preview:',work/'proof.png')
    return 0 if result['status']=='complete' else (1 if state=='failed' else 2)

def review(a):
    out=a.out.resolve()
    r=read(out/'result.json'); audit=read(out/'audit.json')
    if r['status']=='failed': raise ValueError('correct build failure first')
    if not a.evidence or not a.proof: raise ValueError('supply --evidence and --proof with actual observations')
    if not isinstance(r['artifacts'],list) or not r['artifacts']: raise ValueError('no artifact records')
    for rec in r['artifacts']:
        if sha(inside(out,rec['path']))!=rec['sha256']: raise ValueError('file changed since render / '+rec['path'])
    for rec in audit['sources'].values():
        if rec.get('sha256') and sha(inside(a.input,rec['file']))!=rec['sha256']:
            raise ValueError('source changed, rebuild / '+rec['file'])
    for file,key in [('case.json','case_sha256'),('task.md','task_sha256')]:
        if key in audit['changes'][-1] and sha(inside(a.input,file))!=audit['changes'][-1][key]:
            raise ValueError('changed input '+file)
    r['review']=dict(evidence=a.evidence,proof=a.proof,svg_sha256=audit['render'].get('svg_sha256'),
                     reviewer='agent',limitations=a.limit or [])
    r['issues']=[s for s in r['issues'] if s!=PENDING]+(a.limit or [])
    if len([rec for rec in r['artifacts'] if rec['role']=='export'])<2:
        r['issues'].append('missing derivatives')
    r['status']='partial' if r['issues'] or r['unmapped_contract_fields'] else 'complete'
    r['issues'].extend(contract_checks(audit['contract'],r))
    if r['issues']: r['status']='partial'
    save(out/'result.json',r)
    print(json.dumps({k:r[k] for k in ('status','issues','unmapped_contract_fields')},ensure_ascii=False))
    return 0 if r['status']=='complete' else 2

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['inspect','build','review'])
    parser.add_argument('--evidence')
    parser.add_argument('--proof')
    parser.add_argument('--limit',action='append')
    parser.add_argument('plan',type=Path,nargs='?')
    parser.add_argument('--input',type=Path,default=Path('/input'))
    parser.add_argument('--work',type=Path,default=Path('/app/work'))
    parser.add_argument('--out',type=Path,default=Path('/app/output'))
    a=parser.parse_args()
    if a.plan is None: a.plan=a.work/'plan.json'
    if a.action=='inspect': inspect(a.input,a.work)
    elif a.action=='review': sys.exit(review(a))
    else: sys.exit(run(a))
if __name__=='__main__': main()
