"""Read-only input inventory and checks on citations. No model or network required."""
import csv, hashlib, io, json, re, shutil, subprocess, unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for chunk in iter(lambda:f.read(262144),b''):
            h.update(chunk)
    return h.hexdigest()

def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def save(p,v):
    Path(p).parent.mkdir(parents=True,exist_ok=True)
    Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def inside(root,key):
    root=Path(root).resolve()
    p=(root/key).resolve()
    p.relative_to(root)
    if not p.is_file():
        raise FileNotFoundError(str(key))
    return p

def pdf_pages(f):
    try:
        import fitz
        with fitz.open(f) as pdf:
            return [p.get_text(sort=True) for p in pdf]
    except Exception:
        s=subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(f),'-'],stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE,check=True,timeout=65).stdout.decode()
        return s.rstrip('\f').split('\f')

def table(path):
    data=path.read_text(encoding='utf-8-sig')
    return list(csv.DictReader(io.StringIO(data),delimiter='\t' if path.suffix.lower()=='.tsv' else ','))

def fields(contract):
    if isinstance(contract,str):
        return [contract] if re.fullmatch(r'[\w.-]+',contract) else []
    if isinstance(contract,list):
        return list(dict.fromkeys(k for x in contract for k in (
            [x.get('name') or x.get('key') or x.get('field')] if isinstance(x,dict) else fields(x)) if k))
    if not isinstance(contract,dict): return []
    if isinstance(contract.get('properties'),dict):
        return list(contract['properties'])
    for key in ('required_fields','fields','required','keys'):
        if isinstance(contract.get(key),(list,dict)):
            return list(dict.fromkeys(fields(contract[key])+fields(contract.get('optional_fields',[]))))
    return list(contract)

def inspect(root,work):
    work.mkdir(parents=True,exist_ok=True)
    case=read(root/'case.json')
    inventory=[]
    for p in sorted(root.rglob('*')):
        if not p.is_file() or p.is_symlink() or work.resolve() in p.resolve().parents: continue
        name=p.relative_to(root).as_posix()
        rec={'file':name,'bytes':p.stat().st_size,'sha256':sha(p)}
        inventory.append(rec)
        try:
            ext=p.suffix.lower()
            if ext=='.pdf':
                pages=pdf_pages(p)
                rec['page_chars']=[len(t.strip()) for t in pages]
                rec['check_scan_or_image']=[i+1 for i,t in enumerate(pages) if len(t.strip())<75]
                (work/(str(len(inventory))+'-pages.txt')).write_text(
                    ''.join('\n\n--- p.%d ---\n%s'%(i+1,t) for i,t in enumerate(pages)),encoding='utf-8')
                rec['text']=str(len(inventory))+'-pages.txt'
            elif ext=='.svg':
                tree=ET.parse(p)
                rec['viewBox']=tree.getroot().get('viewBox')
                parts=[dict(tag=e.tag.split('}')[-1],id=e.get('id'),text=''.join(e.itertext())[:300]
                       if e.tag.split('}')[-1] in ('text','tspan','title') else '',attrs=e.attrib)
                       for e in tree.iter() if e.get('id') or e.tag.split('}')[-1] in ('text','tspan')]
                rec['structure']=str(len(inventory))+'-svg.json'
                save(work/rec['structure'],parts)
            elif ext in ('.csv','.tsv'):
                rows=table(p)
                rec.update(records=len(rows),sample=rows[:2])
            elif ext in ('.md','.txt','.json'):
                rec['excerpt']=p.read_text(encoding='utf-8-sig')[:300]
        except Exception as e: rec['read_problem']=str(e)
    contract=case.get('output_contract',{})
    summary=dict(case_id=case.get('case_id'),contract=contract,detected_fields=fields(contract),files=inventory)
    save(work/'inventory.json',summary)
    print(json.dumps(summary,ensure_ascii=False)[:6500])
    print('Read full case, task and originals. Inventory:',work/'inventory.json')

def norm(t):
    return ''.join(unicodedata.normalize('NFKC',str(t)).replace('\xad','').split())

def check_sources(root,refs,issues):
    cache={}; evidence={}
    for key,src in refs.items():
        r={**src,'state':'unverified'}
        evidence[key]=r
        try:
            path=inside(root,src['file'])
            r['sha256']=sha(path)
            if not src.get('loc'):
                raise ValueError('missing loc')
            ext=path.suffix.lower()
            if ext=='.pdf':
                if path not in cache: cache[path]=pdf_pages(path)
                page=int(src['page'])
                if not 1<=page<=len(cache[path]): raise ValueError('bad 1-based PDF page')
                body=cache[path][page-1]
            elif ext=='.svg':
                node=ET.parse(path).getroot()
                if 'element' in src:
                    hits=[e for e in node.iter() if e.get('id')==src['element']]
                    if len(hits)!=1: raise ValueError('SVG id absent or ambiguous')
                    node=hits[0]; r['state']='id_located'
                body=''.join(node.itertext())+'\n'+ET.tostring(node,encoding='unicode')
            elif ext in ('.json','.csv','.tsv','.md','.txt','.xml','.tex','.html'):
                body=path.read_text(encoding='utf-8-sig')
                if ext=='.json': body+='\n'+json.dumps(read(path),ensure_ascii=False)
                if 'lines' in src:
                    a,b=src['lines']
                    if a<1 or a>b or b>len(body.splitlines()): raise ValueError('bad line interval')
                    body='\n'.join(body.splitlines()[a-1:b])
            else: body=''
            if src.get('quote'):
                if norm(src['quote']) not in norm(body):
                    raise ValueError('quote not located in selected text')
                r['state']='quote_located'
            elif src.get('visual'):
                r['state']='visual_record_only'
            elif r['state']=='unverified':
                raise ValueError('add quote, element or a real visual observation')
        except Exception as e:
            r['problem']=str(e)
            issues.append(('missing_material' if isinstance(e,FileNotFoundError) else 'unverified')+
                          ' / '+key+' / '+str(e))
    return evidence

def bind(links,key,record,refs,issues):
    ref=record.get('ref',[])
    if isinstance(ref,str): ref=[ref]
    if not ref or any(x not in refs for x in ref): issues.append('unbound evidence / '+key)
    if key in links: raise ValueError('duplicate element '+key)
    links[key]={**record,'ref':ref}
    return ' '.join(ref)
