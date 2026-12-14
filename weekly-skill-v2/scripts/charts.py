"""Use raw numeric columns. No interpolation, fitting or silent row deletion."""
import math
from materials import inside,table,sha,bind
from vector import *

def chart(p,root,links,issues):
    f=inside(root,p['file']); rows=table(f)
    if not rows: raise ValueError('empty table')
    W,H=p.get('canvas',[900,536]); L,R,T,B=112,W-45,120,H-93
    series=p['series']; kind=p.get('type','line')
    if kind not in ('line','bar','scatter'): raise ValueError(kind)
    if not 1<=len(series)<=4: raise ValueError('split into panels or use custom SVG')
    xs=[r[p['x']] for r in rows]; values=[]; records=[]
    marks=''; axes=''; key=''; lx=L
    for j,s in enumerate(series):
        rec=[]
        for i,r in enumerate(rows):
            y=float(r[s['y']]); err=float(r[s['error']]) if s.get('error') else 0.
            if not math.isfinite(y+err) or err<0: raise ValueError(f'invalid value in record {i+1}')
            values.extend([y-err,y+err])
            rec.append((y,err))
        records.append(rec)
    if kind=='bar': values.append(0.)
    low,high=min(values),max(values); gap=(high-low or abs(high) or 1)*.1
    lo,hi=p.get('ylim',[low-gap if low!=0 else 0,high+gap if high!=0 or low==0 else 0])
    if not lo<hi or lo>low or hi<high: raise ValueError('data or baseline clipped')
    ticks=5
    if 'ylim' not in p:
        unit=10**math.floor(math.log10((hi-lo)/5))
        step=next(k*unit for k in (1,2,2.5,5,10) if k*unit>=(hi-lo)/5)
        lo=math.floor(lo/step)*step; hi=math.ceil(hi/step)*step
        ticks=round((hi-lo)/step)
    Y=lambda y:B-(y-lo)/(hi-lo)*(B-T)
    band=(R-L)/len(rows)
    if kind=='bar': X=[L+band*(i+.5) for i in range(len(xs))]
    else:
        vals=list(map(float,xs)); a,b=min(vals),max(vals)
        if not all(map(math.isfinite,vals)): raise ValueError('nonfinite x')
        if kind=='line' and vals!=sorted(vals): issues.append('nonmonotone x, verify record order')
        X=[L+10+(v-a)/(b-a)*(R-L-20) if a!=b else (R+L)/2 for v in vals]
    for idx in range(ticks+1):
        val=lo+(hi-lo)*idx/ticks
        if abs(val)<1e-10*(hi-lo): val=0
        y=Y(val)
        axes+=path(f'M{L} {y} H{R}',RULE,1)+label(L-12,y+5,f'{val:.4g}',15,MUTE,'end')
    for i,(x,t) in enumerate(zip(X,xs)):
        if kind!='bar' and len(xs)>9 and i%math.ceil(len(xs)/8): continue
        axes+=label(x,B+25,t,15,INK,'middle')
    axes+=path(f'M{L} {T} V{B} H{R}',INK,1.5)
    axes+=label((L+R)/2,H-23,p['xlabel'],17,INK,'middle',600)
    cy=(T+B)/2
    axes+=label(24,cy,p['ylabel'],17,INK,'middle',600,transform=f'rotate(-90 24 {cy})')
    for j,s in enumerate(series):
        c=s.get('color',[TEAL,RUST,BLUE,'#734785'][j]); dash=[None,'9 4','3 4','9 3 2 3'][j]
        name=s.get('label',s['y'])
        key+=path(f'M{lx} 78 h34',c,4,stroke_dasharray=dash)+label(lx+42,83,name,15)
        lx+=width(name,15)+84
        layer_body=''
        if kind=='line':
            layer_body+=path('M'+' L'.join(f'{x} {Y(y)}' for x,(y,err) in zip(X,records[j])),c,2.4,stroke_dasharray=dash)
        for i,(y,err) in enumerate(records[j]):
            index=f's{j+1}-r{i+1}'
            x=X[i]; yp=Y(y)
            if kind=='bar':
                bar=band*.72/len(series)
                x+=bar*(j-(len(series)-1)/2)
                glyph=rect(x-bar*.46,min(yp,Y(0)),bar*.92,abs(Y(0)-yp),c)
            elif j==0: glyph=f'<circle cx="{x}" cy="{yp}" r="5" fill="{c}"/>'
            elif j==1: glyph=rect(x-5,yp-5,10,10,c)
            else: glyph=path(f'M{x} {yp-6} l6 6 -6 6 -6 -6 Z',c,2,c if j==2 else 'white')
            if s.get('error'):
                top,bottom=Y(y+err),Y(y-err)
                glyph+=path(f'M{x} {top} V{bottom} M{x-5} {top} h10 M{x-5} {bottom} h10',INK,1.5)
            ref=bind(links,index,dict(ref=s['ref'],file=p['file'],record=i+1,x=xs[i],y=rows[i][s['y']],
                        column=s['y'],error=rows[i][s['error']] if s.get('error') else None,
                        error_column=s.get('error'),screen_xy=[x,yp]),p['refs'],issues)
            layer_body+=group(index,glyph,data_refs=ref,data_record=i+1,data_value=rows[i][s['y']])
        marks+=layer('series-'+str(j+1),layer_body)
    body=layer('heading',label(32,42,p['title'],26,weight=700))+layer('axes',axes)+marks+layer('legend',key)
    return svg(W,H,p['title'],p['caption'],body,p.get('font',FONT)),dict(file=p['file'],sha256=sha(f),
               mapping=series,ylim=[lo,hi],rows=len(rows),x_column=p['x'],type=kind)
