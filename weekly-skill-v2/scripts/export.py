"""One SVG is the master. Render offline, measure real text and cross-check derivative files."""
import os, math, re, shutil, struct, subprocess, zlib, tempfile
from pathlib import Path
from revise import parse, clean
from materials import sha
from vector import num

def phys(s):
    m=re.fullmatch(r'\s*([0-9.]+)\s*(px|pt|mm|cm|in)?\s*',s or '')
    if m: return float(m[1])*{None:1,'px':1,'mm':96/25.4,'cm':96/2.54,'pt':96/72,'in':96}[m[2]]

def dimensions(tree,p):
    w=phys(tree.get('width')); h=phys(tree.get('height'))
    vb=[float(v) for v in tree.get('viewBox','').replace(',',' ').split()]
    if not w or not h:
        if len(vb)!=4: raise ValueError('SVG needs width/height or viewBox')
        w,h=vb[2:]
    if not vb: vb=[0,0,w,h]
    mm=p.get('mm',w*25.4/96)
    dpi=p.get('dpi',300)
    if not 1<=dpi<=2400 or w<=0 or h<=0 or mm<=0: raise ValueError('invalid export size')
    pw=round(mm*dpi/25.4)
    ph=round(mm*h/w*dpi/25.4)
    if pw*ph>46000000 or max(pw,ph)>15900 or min(pw,ph)<2: raise ValueError('resize or tile large export')
    return dict(mm=[mm,mm*h/w],pixels=[pw,ph],dpi=dpi,viewBox=vb)

def density(p,dpi):
    data=p.read_bytes()
    if data[:8]!=b'\x89PNG\r\n\x1a\n': raise ValueError('bad PNG signature')
    n=round(dpi/.0254)
    chunk=b'pHYs'+struct.pack('>IIB',n,n,1)
    out=data[:8]; i=8
    while i<len(data):
        size=int.from_bytes(data[i:i+4],'big')
        t=data[i+4:i+8]; block=data[i:i+12+size]; i+=size+12
        if t!=b'pHYs': out+=block
        if t==b'IHDR': out+=struct.pack('>I',9)+chunk+struct.pack('>I',zlib.crc32(chunk))
    p.write_bytes(out)

MEASURE=r"""() => {
const svg=document.querySelector('svg'), base=svg.getBoundingClientRect(), scale=72/96;
let labels=[],issues=[], colors=new Set();
for (let el of svg.querySelectorAll('text,rect,circle,path,line,polygon,ellipse,polyline,image,use')) {
 if (el.closest('defs,clipPath,mask,marker,symbol,pattern')) continue;
 const r=el.getBoundingClientRect(), s=getComputedStyle(el);
 if(s.visibility==='hidden'||s.display==='none'||s.opacity==='0'||!(r.width||r.height))continue;
 const key=el.id||el.closest('[id]')?.id||el.tagName;
 if(r.left<base.left-1.5||r.top<base.top-1.5||r.right>base.right+1.5||r.bottom>base.bottom+1.5)
    issues.push('outside canvas / '+key);
 for (let c of [s.stroke,s.fill]) if(c!=='none')colors.add(c);
 if(el.localName!=='text')continue;
 const pt=parseFloat(s.fontSize)*Math.hypot(el.getScreenCTM().a,el.getScreenCTM().b)*scale;
 const box=[r.left-base.left,r.top-base.top,r.right-base.left,r.bottom-base.top];
 const text=el.textContent.trim();
 if(!text)continue;
 for(let t of labels){
  let b=t.box;
  if(Math.min(box[2],b[2])-Math.max(box[0],b[0])>2 && Math.min(box[3],b[3])-Math.max(box[1],b[1])>2)
    issues.push('text collision / '+t.text+' / '+text);
 }
 let parent=el.closest('[data-bounds]');
 if(el.dataset.box && parent){
   let b=parent.querySelector('rect').getBoundingClientRect();
   if(r.right>b.right-3||r.left<b.left+3||r.bottom>b.bottom)issues.push('text outside node / '+text);
 }
 labels.push({key,text,box,pt:+pt.toFixed(2)});
}
return {labels,issues,colors:[...colors],unit:'CSS px relative to artboard'};
}"""

def browser_export(text,d,png,pdf,meta,before,work):
    from playwright.sync_api import sync_playwright
    import importlib.metadata
    with sync_playwright() as pw:
        exe=os.environ.get('FIG_CHROME')
        if not exe and not Path(pw.chromium.executable_path).exists():
            exe=next((shutil.which(n) for n in ['chromium','chromium-browser','google-chrome','google-chrome-stable'] if shutil.which(n)),None)
            for folder in [Path.home()/'.cache/ms-playwright',Path('/ms-playwright')]:
                if not exe and folder.exists():
                    exe=next((str(f) for f in folder.glob('chromium*/**/chrome') if f.is_file()),None)
        browser=pw.chromium.launch(executable_path=exe,headless=True,timeout=25000)
        try:
            meta['engine']='Playwright '+importlib.metadata.version('playwright')+' / Chromium '+browser.version
            page=browser.new_page()
            page.route('**/*',lambda route:route.abort())
            page.set_default_timeout(20000)
            mm,hm=d['mm']; pwid,phei=d['pixels']
            def mount(xml):
                # Reject active content and serialize only the SVG root, excluding XML prologs.
                from revise import ET
                tree=parse(xml); clean(tree)
                markup=ET.tostring(tree,encoding='unicode')
                page.set_content('<!doctype html><meta charset="utf-8"><style>'
                     +f'@page{{margin:0;size:{mm}mm {hm}mm}}html,body{{margin:0;background:white;}}'
                     +'body>svg{display:block!important;max-width:none!important;max-height:none!important;'
                     +f'width:{mm}mm!important;height:{hm}mm!important;print-color-adjust:exact}}</style>'+markup)
                page.evaluate('document.fonts.ready.then(()=>true)')
            def screenshot(path):
                page.set_viewport_size(dict(width=pwid,height=phei))
                page.evaluate("""([w,h])=>{let e=document.querySelector('svg');
                 e.style.setProperty('width',w+'px','important');e.style.setProperty('height',h+'px','important')}""",[pwid,phei])
                page.screenshot(path=str(path),timeout=45000)
            mount(text)
            meta['dom']=page.evaluate(MEASURE)
            try:
                session=page.context.new_cdp_session(page)
                session.send('DOM.enable'); session.send('CSS.enable')
                dom=session.send('DOM.getDocument')['root']['nodeId']
                ids=session.send('DOM.querySelectorAll',dict(nodeId=dom,selector='svg text,svg tspan'))['nodeIds']
                fonts=set()
                for node in ids[:100]:
                    for font in session.send('CSS.getPlatformFontsForNode',dict(nodeId=node))['fonts']:
                        fonts.add(font['familyName'])
                meta['font_sample']=sorted(fonts)
            except Exception as e: meta['font_probe']=str(e)[:160]
            page.pdf(path=str(pdf),prefer_css_page_size=True,print_background=True,scale=1)
            screenshot(png)
            if before:
                mount(before)
                screenshot(work/'before.png')
        finally: browser.close()

def alternative(src,d,png,pdf,meta,work):
    from revise import ET
    w,h=d['pixels']; mm,hm=d['mm']
    tree=parse(src.read_text(encoding='utf-8'))
    if not tree.get('viewBox'): tree.set('viewBox',' '.join(map(str,d['viewBox'])))
    tree.set('width',f'{mm}mm'); tree.set('height',f'{hm}mm')
    tmp=work/'print.svg'; tmp.write_text(ET.tostring(tree,encoding='unicode'),encoding='utf-8')
    def run(*cmd):
        subprocess.run(list(map(str,cmd)),timeout=65,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if shutil.which('inkscape'):
        run('inkscape',tmp,'--export-filename='+str(pdf))
        run('inkscape',tmp,'--export-filename='+str(png),'--export-width='+str(w),'--export-height='+str(h))
        meta['engine']='Inkscape'
    elif shutil.which('rsvg-convert'):
        run('rsvg-convert','-f','pdf','-o',pdf,tmp)
        run('rsvg-convert','-w',w,'-h',h,'-o',png,tmp)
        meta['engine']='librsvg'
    else:
        try:
            import cairosvg
            cairosvg.svg2pdf(bytestring=tmp.read_bytes(),write_to=str(pdf))
            cairosvg.svg2png(bytestring=tmp.read_bytes(),write_to=str(png),output_width=w,output_height=h)
            meta['engine']='CairoSVG '+cairosvg.__version__
        except Exception as e:
            exe=os.environ.get('FIG_CHROME') or next((shutil.which(n) for n in ['chromium','google-chrome','chromium-browser'] if shutil.which(n)),None)
            if not exe: raise RuntimeError(str(e)+' / no standalone Chromium')
            with tempfile.TemporaryDirectory(dir=work) as user:
                common=[exe,'--headless','--disable-gpu','--no-first-run','--user-data-dir='+str(Path(user).resolve())]
                html=work/'print.html'
                for css,args in [(f'@page{{size:{mm}mm {hm}mm;margin:0}}',['--no-pdf-header-footer','--print-to-pdf='+str(pdf.resolve())]),
                                 (f'svg{{width:{w}px!important;height:{h}px!important}}',['--window-size=%d,%d'%(w,h),'--screenshot='+str(png.resolve())])]:
                    html.write_text('<meta charset="utf-8"><style>body{margin:0}svg{display:block}'+css+'</style>'+tmp.read_text(encoding='utf-8'),encoding='utf-8')
                    run(*common,*args,html.resolve().as_uri())
                meta['engine']='Chromium CLI'


def audit(png,pdf,d,meta,issues,work,before):
    from PIL import Image,ImageChops,ImageStat
    def rgb(im):
        im=im.convert('RGBA'); white=Image.new('RGB',im.size,'white'); white.paste(im,mask=im.getchannel('A'))
        return white
    with Image.open(png) as im:
        meta['raster']=dict(size=im.size,mode=im.mode,dpi=im.info.get('dpi'))
        if list(im.size)!=d['pixels'] or abs(im.info.get('dpi',(0,))[0]-d['dpi'])>.1:
            issues.append('PNG dimensions or density')
        raster=rgb(im)
        box=ImageChops.difference(raster,Image.new('RGB',raster.size,'white')).getbbox()
        meta['raster']['ink_bounds']=box
        if not box or max(ImageStat.Stat(raster).stddev)<1: issues.append('near blank PNG')
    if before and (work/'before.png').exists() and 'Playwright' in meta.get('engine',''):
        with Image.open(work/'before.png') as old:
            diff=ImageChops.difference(raster,rgb(old))
            delta=diff.convert('L').point(lambda v:255 if v>5 else 0)
            meta['edit_delta']=dict(changed_box_px=delta.getbbox(),changed_pixels=delta.histogram()[-1],threshold=5)
            if not delta.getbbox(): issues.append('edit produces no visible pixel change, verify intention')
    thumb=raster.copy(); thumb.thumbnail((1250,900)); thumb.save(work/'proof.png')
    try:
        import fitz
    except ImportError:
        if shutil.which('pdfinfo'):
            meta['pdfinfo']=subprocess.check_output(['pdfinfo',str(pdf)],timeout=20).decode(errors='replace')
        if shutil.which('pdffonts'):
            meta['pdffonts']=subprocess.check_output(['pdffonts',str(pdf)],timeout=20).decode(errors='replace')
        else: issues.append('PDF embedding not checked')
        return
    with fitz.open(pdf) as doc:
        pg=doc[0]
        size=[round(v*25.4/72,3) for v in (pg.rect.width,pg.rect.height)]
        if len(doc)!=1 or max(abs(x-y) for x,y in zip(size,d['mm']))>1: issues.append('PDF page count / size')
        fonts=[]
        for xref,ext,typ,name,*_ in pg.get_fonts(full=True):
            emb=bool(doc.extract_font(xref)[3]) if xref else False
            fonts.append(dict(name=name,format=typ,embedded=emb))
            if not emb and typ!='Type3': issues.append('check PDF embedding / '+name)
        content=pg.get_text()
        if '\ufffd' in content: issues.append('replacement glyph in PDF')
        if not fonts and meta.get('dom',{}).get('labels'): issues.append('PDF has no text fonts, inspect outlines')
        if any('LastResort' in f['name'] for f in fonts): issues.append('font fallback failure')
        meta['pdf']=dict(pages=len(doc),mm=size,fonts=fonts,text_chars=len(content),drawings=len(pg.get_drawings()),images=len(pg.get_images()))
        scale=thumb.width/pg.rect.width
        pix=pg.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        check=Image.frombytes('RGB',(pix.width,pix.height),pix.samples).resize(thumb.size)
        check.save(work/'pdf-proof.png')
        diff=ImageStat.Stat(ImageChops.difference(thumb,check))
        meta['pdf']['mean_abs_rgb_delta_255']=round(sum(diff.mean)/3,3)
        if sum(diff.mean)/3>14 or max(ImageStat.Stat(check).stddev)<1: issues.append('inspect PDF/PNG disagreement')

def export(src,p,work,issues,before=None):
    text=src.read_text(encoding='utf-8')
    tree=parse(text); ids=clean(tree); d=dimensions(tree,p)
    meta=dict(target=d,ids=sorted(ids),svg_sha256=sha(src))
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        png=Path(tmp)/'art.png'; pdf=Path(tmp)/'art.pdf'
        try:
            browser_export(text,d,png,pdf,meta,before,work)
        except Exception as e:
            meta['browser_error']=str(e)[:380]
            try:
                alternative(src,d,png,pdf,meta,Path(tmp))
            except Exception as alt:
                issues.append('render failed / '+str(alt)[:280])
                meta['render_error']=str(alt)[:380]
        dom=meta.get('dom')
        if dom:
            issues.extend(dom['issues'])
            meta['small_labels']=[t['text'] for t in dom['labels'] if t['pt']<p.get('min_pt',8)-.05]
            if meta['small_labels']: issues.append('below minimum pt / '+str(meta['small_labels'][:4]))
        else:
            meta['dom']='not measured'
        if png.is_file():
            density(png,d['dpi'])
            shutil.copyfile(png,src.with_suffix('.png'))
        if pdf.is_file(): shutil.copyfile(pdf,src.with_suffix('.pdf'))
        if not png.is_file() or not pdf.is_file(): issues.append('export missing')
        else:
            try: audit(png,pdf,d,meta,issues,work,before)
            except Exception as e: issues.append('preview audit failed / '+str(e))
    return meta

