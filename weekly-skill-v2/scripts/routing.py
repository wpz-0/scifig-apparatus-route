"""Port-constrained orthogonal routing with clearance, bend and crossing costs."""
from heapq import heappop, heappush
from collections import defaultdict
from itertools import count
from math import hypot
DIR={'E':(1,0),'W':(-1,0),'S':(0,1),'N':(0,-1)}
def length(a,b):
    return hypot(b[0]-a[0],b[1]-a[1])

def overlaps(a,b,pad=0):
    return min(a[2],b[2])+pad>max(a[0],b[0]) and min(a[3],b[3])+pad>max(a[1],b[1])

def segment(a,b,r,pad=0):
    # clip against an open box, so paths can turn at clearance boundaries
    near,far=0.,1.
    for x,y,lo,hi in zip(a,b,r[:2],r[2:]):
        if x==y:
            if x<=lo-pad or x>=hi+pad: return False
            continue
        t,u=sorted(((lo-pad-x)/(y-x),(hi+pad-x)/(y-x)))
        near=max(near,t); far=min(far,u)
    return near<far-1e-7

def tax(a,b,used):
    penalty=0
    for c,d in used:
        if a[0]==b[0] and c[0]==d[0] or a[1]==b[1] and c[1]==d[1]:
            k=int(a[0]==b[0])
            if abs(a[1-k]-c[1-k])<7:
                lo,hi=sorted((a[k],b[k])); l,h=sorted((c[k],d[k]))
                penalty+=max(0,min(h,hi)-max(l,lo))*5
        elif segment(a,b,(*map(min,c,d),*map(max,c,d)),1): penalty+=44
    return penalty

def compact(pts):
    result=[]
    for p in pts:
        p=tuple(p)
        if result and p==result[-1]: continue
        if len(result)>=2:
            a,b=result[-2:]
            if any(a[k]==b[k]==p[k] and (b[1-k]-a[1-k])*(p[1-k]-b[1-k])>0 for k in (0,1)):
                result.pop()
        result.append(p)
    return result

def find(a,b,boxes,used,frame):
    xs={a[0],b[0],frame[0],frame[2],(a[0]+b[0])/2}
    ys={a[1],b[1],frame[1],frame[3],(a[1]+b[1])/2}
    for l,t,r,u in boxes:
        xs.update((l-20,r+20)); ys.update((t-20,u+20))
    xs=sorted(x for x in xs if frame[0]<=x<=frame[2])
    ys=sorted(y for y in ys if frame[1]<=y<=frame[3])
    adj=defaultdict(list)
    for k,fixed,vary in ((0,ys,xs),(1,xs,ys)):
        for v in fixed:
            last=None
            for x in vary:
                p=(v,x) if k else (x,v)
                if last and not any(segment(last,p,r,12) for r in boxes):
                    cost=length(last,p)+tax(last,p,used)
                    adj[last].append((p,k,cost)); adj[p].append((last,k,cost))
                last=p
    queue=[]; seen=set(); serial=count()
    heappush(queue,(0,next(serial),a,None,[a]))
    while queue:
        score,_,p,axis,path=heappop(queue)
        if (p,axis) in seen: continue
        if p==b: return compact(path)
        seen.add((p,axis))
        for q,kind,cost in adj[p]:
            if (q,kind) not in seen:
                heappush(queue,(score+cost+(32 if axis is not None and axis!=kind else 0),
                               next(serial),q,kind,path+[q]))
    return None

def endpoint(spec,boxes,default):
    key,*port=spec.split(':')
    side=port[0] if port else default
    fraction=float(port[1]) if len(port)>1 else .5
    if not .05<=fraction<=.95: raise ValueError('port fraction out of range '+spec)
    l,t,r,b=boxes[key]
    pt={'W':(l,t+(b-t)*fraction),'E':(r,t+(b-t)*fraction),
        'N':(l+(r-l)*fraction,t),'S':(l+(r-l)*fraction,b)}[side]
    dx,dy=DIR[side]
    return pt,(pt[0]+dx*20,pt[1]+dy*20)

def route(e,boxes,used,frame,issues):
    s,t=e['src'].split(':')[0],e['dst'].split(':')[0]
    a,b=boxes[s],boxes[t]
    dx=b[0]+b[2]-a[0]-a[2]; dy=b[1]+b[3]-a[1]-a[3]
    if e.get('kind')=='return': defaults=('S','S')
    elif abs(dx)>=abs(dy): defaults=('E','W') if dx>0 else ('W','E')
    else: defaults=('S','N') if dy>0 else ('N','S')
    u,v=endpoint(e['src'],boxes,defaults[0])
    w,z=endpoint(e['dst'],boxes,defaults[1])
    if u==w: raise ValueError('same attachment for both ends: '+e['id'])
    mid=e.get('via')
    if mid is None: mid=find(v,z,list(boxes.values()),used,frame)
    if mid is None:
        issues.append('no clear route / '+e['id']); mid=[v,z]
    pts=compact([u,*mid,w])
    for p,q in zip(pts,pts[1:]):
        for key,box in boxes.items():
            if segment(p,q,box): issues.append(e['id']+' crosses node '+key)
        if p[0]!=q[0] and p[1]!=q[1] and 'via' not in e: issues.append('diagonal '+e['id'])
        used.append((p,q))
    if length(pts[-1],pts[-2])<12: issues.append('short arrow / '+e['id'])
    return pts

def place_label(pts,width,occupied,lines,frame):
    for a,b in sorted(zip(pts,pts[1:]),key=lambda pair:-length(*pair)):
        for k in (.5,.32,.68):
            x,y=[a[i]*(1-k)+b[i]*k for i in (0,1)]
            for sign in (-1,1):
                dx,dy=(0,sign*17) if a[1]==b[1] else (sign*(width/2+9),0)
                rect=(x+dx-width/2,y+dy-10,x+dx+width/2,y+dy+10)
                if rect[0]<frame[0] or rect[1]<frame[1] or rect[2]>frame[2] or rect[3]>frame[3]: continue
                if any(overlaps(rect,r,4) for r in occupied): continue
                if any(segment(p,q,rect,2) for p,q in lines): continue
                return x+dx,y+dy
    return None
