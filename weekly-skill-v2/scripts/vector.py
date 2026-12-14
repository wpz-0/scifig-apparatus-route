"""Editable SVG primitives shared by the diagram and data renderers."""
import re, math, unicodedata
from xml.sax.saxutils import escape,quoteattr

INK='#142f43'; TEAL='#00695f'; BLUE='#215489'; RUST='#aa4816'; MUTE='#42596b'; RULE='#acc2ca'
FONT="Arial, 'Noto Sans CJK SC', 'Source Han Sans SC', 'Microsoft YaHei', 'WenQuanYi Zen Hei', 'DejaVu Sans', sans-serif"
STYLE={'flow':(TEAL,'','物料流向','Material'), 'step':(INK,'','顺序','Sequence'),
       'data':(BLUE,'6 4','信息','Data'), 'control':('#674b88','10 4 2 4','控制','Control'),
       'heat':(RUST,'3 3','能量','Energy'), 'return':(RUST,'9 4','回流 / 反馈','Return'),
       'link':('#506575','','连接','Connection'), 'inhibit':('#8d3562','','抑制','Inhibition'),
       'possible':('#66522c','2 5','待核实','Uncertain')}

def num(x):
    return ('%.3f'%x).rstrip('0').rstrip('.') or '0'
def att(d):
    return ''.join(' '+k.replace('_','-')+'='+quoteattr(str(v)) for k,v in d.items() if v is not None)
def group(key,body,**attrs):
    return '<g id=%s%s>\n%s\n</g>\n'%(quoteattr(key),att(attrs),body)
def layer(key,body):
    return group(key,body,**{'inkscape:groupmode':'layer','inkscape:label':key})
def rect(x,y,w,h,fill='white',stroke='none',rx=0,**attrs):
    return '<rect'+att(dict(x=x,y=y,width=w,height=h,fill=fill,stroke=stroke,rx=rx,**attrs))+'/>'
def path(d,color=INK,sw=2,fill='none',**attrs):
    return '<path'+att(dict(d=d,stroke=color,stroke_width=sw,fill=fill,stroke_linejoin='round',**attrs))+'/>'
def label(x,y,t,sz=16,c=INK,anchor='start',weight=400,**attrs):
    return '<text'+att(dict(x=x,y=y,font_size=sz,fill=c,text_anchor=anchor,font_weight=weight,**attrs))+'>'+escape(str(t))+'</text>\n'
def width(s,sz):
    return sum(1 if unicodedata.east_asian_width(c) in 'WF' else .34 if c in ' ilI.:' else .66 for c in str(s))*sz
def svg(W,H,title,desc,body,font=FONT):
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            +att(dict(width=W,height=H,viewBox=f'0 0 {W} {H}',font_family=font,role='img'))+
            '><title>'+escape(title)+'</title><desc>'+escape(desc)+'</desc>\n'+
            layer('paper',rect(0,0,W,H))+body+'</svg>\n')
def connector(pts,kind):
    c,dash,*_=STYLE[kind]
    x,y=pts[-1]; u,v=pts[-2]
    a=math.atan2(y-v,x-u)
    d='M'+' L'.join(num(x1)+' '+num(y1) for x1,y1 in pts)
    tail=path(d,c,2.5,stroke_dasharray=dash or None)
    if kind=='link': return tail
    head='M0 -8 V8' if kind=='inhibit' else 'M1 0 L-10 -5 L-10 5 Z'
    return tail+path(head,c,2 if kind=='inhibit' else .7,c,transform=f'translate({x} {y}) rotate({num(math.degrees(a))})')

# 52-unit, orthographic line symbols. No decorative gradients or embedded images.
SYMBOLS={
 'pump':'M5 26 A18 18 0 1 1 41 26 A18 18 0 1 1 5 26 M0 26 H5 M41 26 H52 M15 15 L34 26 L15 37 Z M11 46 H37',
 'tank':'M9 10 C9 1 43 1 43 10 V42 C43 51 9 51 9 42 Z M9 10 C9 19 43 19 43 10 M9 28 H43 M15 35 H23 M15 40 H21',
 'valve':'M1 13 L50 39 V13 L1 39 Z M26 26 V5 M17 5 H35',
 'column':'M17 5 H35 V47 H17 Z M17 11 H35 M17 41 H35 M26 0 V5 M26 47 V52 M21 16 H31 M21 22 H31 M21 28 H31 M21 34 H31',
 'filter':'M0 26 H6 L26 6 L46 26 H52 M6 26 L26 46 L46 26 M16 36 L36 16 M22 36 L36 22',
 'sensor':'M8 23 A18 18 0 1 1 44 23 A18 18 0 1 1 8 23 M26 41 V51 M26 23 L37 14 M15 20 L18 21 M26 10 V14 M37 24 H40',
 'vessel':'M17 3 H35 M19 3 V19 L4 44 Q3 49 9 49 H43 Q49 49 48 44 L33 19 V3 M13 30 H39 M18 37 H25 M15 42 H22',
 'split':'M1 26 H26 V9 H51 M26 26 V43 H51 M44 3 L51 9 L44 15 M44 37 L51 43 L44 49',
 'detector':'M3 6 H49 V41 H3 Z M10 24 H16 L21 13 L28 34 L34 21 H43 M26 41 V48 M13 48 H39',
 'heater':'M4 45 H48 M12 37 C1 26 23 23 12 7 M26 37 C15 26 37 23 26 7 M40 37 C29 26 51 23 40 7',
 'sample':'M13 4 H39 V11 H13 Z M16 11 V39 Q26 55 36 39 V11 M16 27 H36 M16 20 H23',
 'milestone':'M8 49 V4 H42 L35 15 L42 26 H8 M3 49 H17',
 'decision':'M26 3 L50 26 L26 49 L2 26 Z M16 25 L24 33 L36 18',
 'document':'M9 3 H33 L43 13 V49 H9 Z M33 3 V14 H43 M16 22 H36 M16 29 H36 M16 36 H29',
 'waste':'M8 12 H44 L40 48 H12 Z M5 12 H47 M17 12 V5 H35 V12 M20 21 V39 M32 21 V39'
}
