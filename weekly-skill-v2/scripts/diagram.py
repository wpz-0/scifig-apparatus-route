from collections import defaultdict
from materials import bind
from routing import route,overlaps,place_label,segment
from vector import *

def arrange(nodes,edges,plan):
    ahead={n['id']:set() for n in nodes}
    for e in edges:
        if e.get('kind','flow') not in ('return','link','control','possible'):
            ahead[e['dst'].split(':')[0]].add(e['src'].split(':')[0])
    rank={}; pending=list(ahead)
    while pending:
        ready=[k for k in pending if ahead[k]<=rank.keys()]
        if not ready:
            if all('at' in n or 'xy' in n for n in nodes): break
            raise ValueError('layout cycle: classify feedback or set explicit at for every node')
        for k in ready:
            rank[k]=max([rank[v]+1 for v in ahead[k]] or [0]); pending.remove(k)
    ranks=defaultdict(list)
    for k,v in rank.items(): ranks[v].append(k)
    max_rows=max(map(len,ranks.values()),default=1)
    cell,band=plan.get('pitch',[306,166])
    boxes={}; placed={}
    for n in nodes:
        key=n['id']; w,h=n.get('size',[206,90])
        if 'xy' in n: x,y=n['xy']
        else:
            if 'at' in n: col,row=n['at']
            else:
                col=rank[key]; lane=ranks[col]; row=lane.index(key)+(max_rows-len(lane))/2
                if plan.get('vertical'): col,row=row,col
            x=148+cell*col; y=161+band*row
        boxes[key]=(x-w/2,y-h/2,x+w/2,y+h/2)
        placed[key]=(x,y,w,h)
    return boxes,placed

def render_node(n,pt,refs,issues):
    x,y,w,h=pt; l=x-w/2; t=y-h/2
    kind=n.get('symbol'); accent=n.get('color',TEAL); key=n['id']
    bg=n.get('fill','#f4f9f9')
    body=rect(l,t,w,h,bg,accent,8,stroke_width=1.6)
    if n.get('step') is not None:
        s=str(n['step'])
        sw=max(34,width(s,14)+12)
        body+=rect(l+10,t-12,sw,23,accent,rx=4)+label(l+10+sw/2,t+5,s,14,'white','middle',700)
    if kind:
        d=n.get('glyph') or SYMBOLS[kind]
        body+=path(d,accent,2.6,transform=f'translate({l+12} {y-21}) scale(.81)',stroke_linecap='round')
    center=x+(25 if kind else 0)
    maxwidth=w-(70 if kind else 16)
    lines=[(line,n.get('font_size',18),700,INK) for line in n['label'].split('\n')]
    if n.get('detail'):
        lines.extend((s,n.get('detail_size',15),400,MUTE) for s in n['detail'].split('\n'))
    ht=sum(z+5 for _,z,*_ in lines)
    if ht>h-(22 if 'step'in n else 8): issues.append('too many lines / '+key)
    baseline=y-ht/2+(3 if 'step' in n else 0)
    for line,size,weight,color in lines:
        baseline+=size
        if width(line,size)>maxwidth+5: issues.append('check width / '+key+' / '+line)
        body+=label(center,baseline,line,size,color,'middle',weight,data_box=key)
        baseline+=5
    return group(key,body,data_refs=refs,data_role='node',data_bounds=' '.join(str(k) for k in [l,t,w,h]))

def diagram(p,links,issues):
    nodes=p['nodes']; edges=p.get('edges',[]); refs=p['refs']
    if not nodes: raise ValueError('empty diagram')
    boxes,placed=arrange(nodes,edges,p)
    W,H=p.get('canvas',[max(540,max(b[2] for b in boxes.values())+52),max(b[3] for b in boxes.values())+151])
    frame=(22,76,W-22,H-68)
    body=label(32,43,p['title'],26,INK,weight=700)+path(f'M32 63 H{W-32}',RULE,1)
    node_layer=''; line_layer=''; notes=''; legend=''; back=''; used=[]; routed=[]; kinds=[]
    for panel in p.get('panels',[]):
        x,y,w,h=panel['box']
        ref=bind(links,panel['id'],panel,refs,issues)
        back+=group(panel['id'],rect(x,y,w,h,panel.get('fill','#ecf2f6'),rx=8)+
                    label(x+15,y+25,panel['label'],16,BLUE,weight=700),data_refs=ref)
    for n in nodes:
        key=n['id']; box=boxes[key]
        if box[0]<frame[0] or box[2]>frame[2] or box[1]<frame[1] or box[3]>frame[3]:
            issues.append('outside drawing area / '+key)
        for other in boxes:
            if other!=key and overlaps(box,boxes[other],6): issues.append('overlap '+key+' / '+other)
        ref=bind(links,key,n,refs,issues)
        node_layer+=render_node(n,placed[key],ref,issues)
    ports={}; adjacency=set(); step={n['id']:str(n.get('step','')) for n in nodes}
    for e in edges:
        key=e['id']; kind=e.get('kind','flow')
        if kind not in kinds: kinds.append(kind)
        src,dst=(e[a].split(':')[0] for a in ('src','dst'))
        if kind not in ('link','possible','inhibit'): adjacency.add((src,dst))
        if kind=='step' and all(step[k].isdigit() for k in (src,dst)) and int(step[src])>int(step[dst]):
            issues.append('reverse sequence / '+key)
        if kind in ('return','possible') and not e.get('label'):
            issues.append('specify feedback or uncertainty / '+key)
        pts=route(e,boxes,used,frame,issues)
        for pt in (pts[0],pts[-1]):
            if pt in ports and not e.get('shared'): issues.append('shared port / '+ports[pt]+' / '+key)
            ports[pt]=key
        if any(x<0 or x>W or y<65 or y>H-60 for x,y in pts): issues.append('off frame / '+key)
        ref=bind(links,key,{**e,'points':pts,'kind':kind},refs,issues)
        routed.append((e,pts,ref))
        line_layer+=group(key,connector(pts,kind),data_refs=ref,data_from=e['src'],data_to=e['dst'],data_kind=kind)
    for seq in p.get('paths',[]):
        for a,b in zip(seq,seq[1:]):
            if (a,b) not in adjacency: issues.append('missing or reversed '+a+' -> '+b)
    for a,b in p.get('forbid',[]):
        if (a,b) in adjacency: issues.append('forbidden '+a+' -> '+b)
    occupied=list(boxes.values())
    for e,pts,ref in routed:
        if not e.get('label'): continue
        kind=e.get('kind','flow'); sz=e.get('font_size',15)
        w=width(e['label'],sz)+6
        pos=e.get('label_at') or place_label(pts,w,occupied,used,frame)
        if not pos:
            issues.append('set label_at / '+e['id'])
            a,b=pts[0:2]; pos=[(a[0]+b[0])/2,(a[1]+b[1])/2-15]
        x,y=pos
        r=(x-w/2,y-10,x+w/2,y+10)
        if any(overlaps(r,b) for b in occupied) or any(segment(a,b,r) for a,b in used):
            issues.append('label collision / '+e['id'])
        occupied.append(r)
        notes+=label(x,y+5,e['label'],sz,STYLE[kind][0],'middle',600,id=e['id']+'-label',data_refs=ref)
    lx=32; ly=H-30
    mapping={}
    for k in kinds:
        c,dash,zh,en=STYLE[k]
        s=p.get('legend',{}).get(k,en if p.get('lang')=='en' else zh)
        mapping[k]=dict(stroke=c,dash=dash,label=s)
        legend+=connector([(lx,ly),(lx+44,ly)],k)+label(lx+55,ly+5,s,15,INK)
        lx+=width(s,15)+86
    if lx>W+8: issues.append('widen canvas for legend')
    content=layer('heading',body)+layer('stages',back)+layer('connections',line_layer)+layer('entities',node_layer)
    content+=layer('annotations',notes)+layer('legend',path(f'M32 {H-57} H{W-32}',RULE,1)+legend)
    return svg(W,H,p['title'],p.get('caption',''),content,p.get('font',FONT)),dict(legend=mapping,bounds=boxes,ports=sorted(ports))
