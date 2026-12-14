"""Conservative SVG patching with unique selectors and protected-tree comparison."""
import hashlib, json, re
from materials import inside,sha,bind
try:
    from lxml import etree as ET
    LXML=True
except ImportError:
    import xml.etree.ElementTree as ET
    LXML=False
    for k,v in (('','http://www.w3.org/2000/svg'),('xlink','http://www.w3.org/1999/xlink'),('inkscape','http://www.inkscape.org/namespaces/inkscape')):
        ET.register_namespace(k,v)

def parse(text):
    if re.search(r'<!ENTITY',text,re.I): raise ValueError('entities not supported')
    parser=ET.XMLParser(resolve_entities=False,no_network=True) if LXML else ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.fromstring(text.encode('utf-8'),parser)

def clean(root):
    if str(root.tag).split('}')[-1]!='svg': raise ValueError('expected svg root')
    ids=set()
    for el in root.iter():
        if not isinstance(el.tag,str): continue
        tag=el.tag.split('}')[-1].lower()
        if tag in ('script','foreignobject','iframe','animate','set','animatetransform','animatemotion'):
            raise ValueError('active element / '+tag)
        if el.get('id'):
            if el.get('id') in ids: raise ValueError('duplicate id / '+el.get('id'))
            ids.add(el.get('id'))
        for k,v in el.attrib.items():
            key=k.split('}')[-1].lower()
            if key.startswith('on') or (key in ('href','src','base') and not v.startswith(('#','data:image/png','data:image/jpeg'))):
                raise ValueError('external or active reference / '+k)
        css=' '.join(el.attrib.values())+' '+(el.text or '' if tag=='style' else '')
        if re.search(r'@import|javascript:|url\(\s*["\x27]?(?![#"\x27\s]|data:)',css,re.I):
            raise ValueError('non-local style dependency')
    return ids

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def signature(e,skip,attrs,texts):
    if e in skip: return None
    return [e.tag if isinstance(e.tag,str) else '#comment',
            sorted((k,v) for k,v in e.attrib.items() if k not in attrs.get(e,set())),
            e.text if e not in texts else None,e.tail,
            [signature(c,skip,attrs,texts) for c in e if c not in skip]]

def select(root,op):
    if op.get('id')=='@root': return root
    if 'id' in op: hits=[el for el in root.iter() if el.get('id')==op['id']]
    elif 'match' in op:
        hits=[el for el in root.iter() if str(el.tag).split('}')[-1] in ('text','tspan') and el.text==op['match']]
    else: raise ValueError('need id or exact leaf match')
    if len(hits)!=1: raise ValueError('selector matches %d objects / %s'%(len(hits),op.get('id',op.get('match'))))
    return hits[0]

def revise(p,root,work,links,issues):
    custom=p['mode']=='custom'
    f=inside(work,p['file']) if custom else inside(root,p['file'])
    tree=parse(f.read_text(encoding='utf-8-sig'))
    ids=clean(tree)
    for rec in p.get('elements',[]):
        if rec['id'] not in ids: issues.append('unlocated id / '+rec['id'])
        bind(links,rec['id'],rec,p['refs'],issues)
    if custom and not links: issues.append('map custom figure element ids to refs')
    ops=p.get('ops',[])
    if not custom and not ops: raise ValueError('no edits requested')
    skip=set(); attrs={}; texts=set(); targets=[]; report=[]
    for i,op in enumerate(ops):
        el=select(tree,op); targets.append(el)
        a=attrs.setdefault(el,set())
        a.update(op.get('set',{}))
        if 'style' in op: a.add('style')
        if 'move' in op: a.add('transform')
        if 'text' in op:
            if len(el): raise ValueError('select a leaf tspan to preserve styled runs')
            texts.add(el)
        if op.get('remove'): skip.add(el)
    before=digest(signature(tree,skip,attrs,texts))
    for i,(op,el) in enumerate(zip(ops,targets),1):
        key='edit-'+str(i)
        bind(links,key,op,p['refs'],issues)
        if not op.get('reason'): issues.append('no rationale / '+key)
        old=ET.tostring(el,encoding='unicode')
        if not any(x is el for x in tree.iter()): raise ValueError('detached target / '+key)
        if 'was' in op and op['was']!=el.text: raise ValueError('text precondition / '+key)
        for k,v in op.get('expect',{}).items():
            if el.get(k)!=v: raise ValueError('attribute precondition / '+key+' / '+k)
        oldattrs=dict(el.attrib); oldtext=el.text
        if 'text' in op: el.text=str(op['text'])
        for k,v in op.get('set',{}).items():
            if v is None: el.attrib.pop(k,None)
            else: el.set(k,str(v))
        if 'style' in op:
            styles=dict(x.split(':',1) for x in el.get('style','').split(';') if ':' in x)
            styles={k.strip():v.strip() for k,v in styles.items()}
            styles.update(op['style'])
            el.set('style',';'.join(k+':'+str(v) for k,v in styles.items() if v is not None))
        if 'move' in op:
            x,y=op['move']
            el.set('transform',f'translate({x} {y}) '+el.get('transform',''))
        added=[]
        if 'add' in op:
            frag=parse('<svg xmlns="http://www.w3.org/2000/svg">'+op['add']+'</svg>')
            clean(frag)
            for child in list(frag):
                if not child.get('id'): raise ValueError('give inserted objects stable ids')
                added.append(child.get('id')); skip.add(child); el.append(child)
        if op.get('remove'):
            parent=next(x for x in tree.iter() if el in list(x))
            parent.remove(el)
        new='' if op.get('remove') else ET.tostring(el,encoding='unicode')
        if new==old: issues.append('unchanged operation / '+key)
        report.append(dict(op=key,target=op.get('id',op.get('match')),reason=op.get('reason'),
                           ref=op.get('ref'),text_before=oldtext,text_after=el.text,added=added,
                           attrs_before=oldattrs,attrs_after=dict(el.attrib),
                           before_sha256=digest(old),after_sha256=digest(new)))
    after=digest(signature(tree,skip,attrs,texts))
    if before!=after: raise ValueError('unrequested structural change')
    clean(tree)
    text=ET.tostring(tree,encoding='unicode')
    if digest(signature(parse(text),set(),{},set()))!=digest(signature(tree,set(),{},set())):
        raise ValueError('serialization changed structure')
    return text,dict(base=p['file'],base_sha256=sha(f),edits=report,protected_before=before,
                     protected_after=after,parser='lxml' if LXML else 'ElementTree')
