"""Verify source-local quotes and directed connections against independently transcribed constraints."""
from pathlib import Path
from sd_common import load_material_text,quote_in_text

def audit(scene,items,issues):
    files={}; checks=[]; routes=[]; cache={}
    def error(code,element,message):
        issues.append(dict(code='E_'+code,severity='error',element=element,message=message))
    for m in scene.get('materials',[]):
        key=m.get('id')
        if not key or key in files or not m.get('path'):
            error('MATERIAL_ID',str(key),'missing path or invalid material ID')
            continue
        p=Path(m['path']).resolve()
        if p not in cache:cache[p]=load_material_text(p)
        f=files[key]=cache[p]
        if not f.get('sha256'):error('MISSING_SOURCE',key,f.get('warning') or 'missing')
        if m.get('sha256') and m['sha256']!=f.get('sha256'):error('CHANGED_SOURCE',key,'source SHA-256 changed')
    for kind,k,obj in items:
        src=obj.get('source') or {}
        key=src.get('material')
        f=files.get(key)
        row=dict(element=k,material=key,locator=src.get('locator'),state='unverified')
        checks.append(row)
        if not f:
            error('UNKNOWN_MATERIAL',k,'undeclared source material')
            continue
        quote=src.get('quote')
        if not quote:
            row['state']='visual review required'
            continue
        if not f['text']:
            error('SOURCE_TEXT',k,'text unavailable; record a visual observation instead of a quote')
            continue
        pages=f['text'].split('\f') if f['method'] in ('pdftotext','pymupdf') else [f['text']]
        if pages and not pages[-1].strip():pages.pop()
        hits=[i for i,text in enumerate(pages,1) if quote_in_text(quote,text)]
        row['hits']=hits
        if not hits or ('page' in src and src['page'] not in hits):
            error('LOCAL_QUOTE',k,'quote absent at cited source or physical page')
        else:row['state']='text located; check meaning'
    edges=scene['edges']
    ports={}
    for node in scene['nodes']:
        for port in node.get('ports',[]):
            key=node['id']+':'+port['id']
            if key in ports:error('DUPLICATE_PORT',key,'duplicate interface ID')
            ports[key]=port
    for e in edges:
        for name,role in [('from','out'),('to','in')]:
            port=ports.get(e.get(name),{})
            if port.get('role') not in (None,'both',role):
                error('PORT_DIRECTION',e['id'],'connection contradicts '+name+' interface direction')
            if port.get('flows') and e['flow'] not in port['flows']:
                error('PORT_MEDIUM',e['id'],'connection uses wrong flow type at '+name)
    for i,rule in enumerate(scene.get('route_checks',[])):
        name='route-'+str(i+1)
        way=rule.get('path',[])
        flow=rule.get('flow')
        if not isinstance(way,list) or len(way)<2 or flow not in [t['id'] for t in scene['flow_types']]:
            error('BAD_PATH',name,'specify a known flow and at least two stops')
            continue
        def match(raw,expected):
            return raw==expected if ':' in expected else raw.split(':')[0]==expected
        for a,b in zip(way,way[1:]):
            found=[e['id'] for e in edges if e['flow']==flow and match(e.get('from',''),a) and match(e.get('to',''),b)]
            routes.append(dict(rule=name,start=a,end=b,flow=flow,edges=found,forbidden=bool(rule.get('forbid'))))
            if bool(found)==bool(rule.get('forbid')):
                error('ROUTE',name,f'check {a} -> {b} via {flow}: {found}')
    return dict(sources={k:{x:v[x] for x in ('path','sha256','method','warning')} for k,v in files.items()},
                checks=checks,connections=routes)

if __name__=='__main__':
    import json,copy,tempfile
    from sd_validate import validate_scene
    s=json.loads(Path('examples/minimal/scene.example.json').read_text('utf8'))
    def codes(q):
        return {x['code'] for x in validate_scene(q,do_layout=False)['issues'] if x['severity']=='error'}
    assert not codes(s),codes(s)
    for field,value,expected in [('page',2,'E_LOCAL_QUOTE'),('material','missing','E_UNKNOWN_MATERIAL')]:
        t=copy.deepcopy(s);t['edges'][0]['source'][field]=value
        assert expected in codes(t)
    with tempfile.TemporaryDirectory() as d:
        other=Path(d)/'other.txt';other.write_text('unrelated')
        t=copy.deepcopy(s);t['materials'].append(dict(id='m2',path=str(other)))
        t['edges'][0]['source']['material']='m2'
        assert 'E_LOCAL_QUOTE' in codes(t)
    t=copy.deepcopy(s);t['edges'][0]['flow']='ft_energy'
    assert 'E_ROUTE' in codes(t)
    t=copy.deepcopy(s);e=t['edges'][0];e['from'],e['to']=e['to'],e['from']
    assert 'E_ROUTE' in codes(t)
    t=copy.deepcopy(s);t['nodes'][0]['ports']=[dict(id='inlet',role='in',side='e',flows=['ft_signal'])]
    t['edges'][0]['from']='p1:inlet'
    assert {'E_PORT_DIRECTION','E_PORT_MEDIUM'}<=codes(t)
    print('PASS source, wrong file, wrong page, missing reference, flow, direction and port faults')
