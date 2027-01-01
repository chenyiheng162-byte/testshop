from lab import *
from collections import Counter
import traceback

output = pathlib.Path('result').resolve()
def user(name,screen,exe='neroshop'):
    say('starting',name)
    p = Person(name,screen,{'experimental_escrow':False})
    p.exe = exe
    p.start_daemon()
    say(name,'joined private seed')
    p.open()
    p.register()
    p.size()
    say(name,'registered')
    return p

def listing(p,i):
    # Real seller API, not a database insert. The pictures also use the production
    # preprocessing, local store and peer transfer paths.
    title = ('Radio' if i==0 else 'Field Notes') + ' %02d'%i
    pic = i in [1,4,9,23,25,28]
    if pic:
        path = p.picture('cover%d.png'%i,photo((30+6*i,130,200-6*i),i))
        need(p.ask('prepare',id='walletButton',path=path).get('ok'),'prepare picture')
    args = [title,'Printed edition for the private shop trial',0.2,[],'',2 if i==0 else 7,[],[]]
    more = [0 if i in [3,27] else 5, (i+1)/100,'XMR','Used' if i%2 else 'New','Canada',0,[0],[2],[0],[0],[],[]]
    js = '(function(){var pics='+('[PreparedPicture]' if pic else '[]')+';var key=User.listProduct('+json.dumps(args)[1:-1]+',pics,'+json.dumps(more)[1:-1]+');if(key && pics.length) Backend.saveProductImages(pics,key);return !!key})()'
    need(p.ev(js),'listing failed')
    say('published',p.name,title,'qty',more[0],'photos',int(pic))

def grab(p,label):
    need(p.ev('User.logged') and not p.find(id='newUserButton') and
         any(p.find(id=i) for i in ['homeFlickable','sortBox','productNameText','cartPage']) or
         (label=='07-cart' and p.find(has="Field Notes 28") and p.ev('User.logged')), 'unexpected screen')
    p.ask('park')
    path=p.shot(label)
    need(path,'no capture')
    shutil.copyfile(path,output/(label+'.png'))
    messages=(OUT/'reader-gui.log').read_text(errors='replace')
    say('cumulative QML warnings at',label,Counter(re.findall(r'qrc:/qml/(?:pages|components)/[A-Za-z]+[.]qml:[0-9]+',messages)))
    if p.find(id='productNameText') or p.find(id='cartPage'):
        say('visible photos',[(f['id'],f.get('status')) for f in p.find() if f['id'] in ['img','photo']])

def indexed(p):
    return json.loads(p.ev('JSON.stringify([Backend.getCategoryProductCount(7), Backend.getCategoryProductCount(2)])'))
def recent(p):
    return json.loads(p.ev('JSON.stringify([recentModel.count,homePage.categoryData.activeCount])',id='homeFlickable'))
def catalog(p):
    return json.loads(p.ev('JSON.stringify([catalogPage.categoryId,catalogPage.activeTotal,catalogPage.activeCurrentPage,gridView.count,filterBox.inStockOnly,sortBox.currentIndex])',id='sortBox'))
def cards(p):
    return [f['text'] for f in sorted(p.find(id='titleText'), key=lambda f:(round(f['sy']/8),f['sx'])) if f['shown'] and f['text'].startswith(('Radio','Field Notes'))]
def enter(p):
    p.wait(id='homeFlickable')
    p.click(text='Books')
    p.wait(id='sortBox')
    time.sleep(1)
def home(p):
    p.click(id='neroshopLogoImageButton')
    p.wait(id='homeFlickable')
    time.sleep(1)
def check(p):
    say('buyer indexes',indexed(p),'home',recent(p) if p.find(id='homeFlickable') else None,'catalog',catalog(p) if p.find(id='sortBox') else None,'cards',cards(p)[:8])
def buy(p):
    p.wait(text='Field Notes 28')
    until(lambda:any(f.get('status')==1 for f in p.find(id='photo')),35,'missing downloaded photo')
    check(p)
    need(p.find(text='No photo') and p.find(text='Out of stock'),'missing placeholders')
    grab(p,'05-home')
    need(p.ev('User.cartQuantity')==0,'unexpected cart')
    p.click(text='Field Notes 28')
    p.wait(id='productNameText',text='Field Notes 28')
    p.wait(enabled=True,text='Add to cart',type='Button')
    grab(p,'06-product')
    p.click(text='Add to cart',type='Button')
    until(lambda:p.ev('User.cartQuantity')==1,15,'add to cart')
    p.click(id='cartButton')
    p.wait(has='Field Notes 28')
    say('cart quantity',p.ev('User.cartQuantity'),'Field Notes 28')
    grab(p,'07-cart')
def browse(p):
    home(p)
    need(p.ev('User.cartQuantity')==1, 'cart quantity')
    say('same GUI after cart')
    until(lambda:recent(p)==[8,2],35,'home cards')
    grab(p,'08-catalog-home')
    enter(p)
    until(lambda:catalog(p)[:4]==[7,28,1,24],45,'all 28 books')
    check(p)
    grab(p,'09-books')
    p.click(id='stockMouse')
    until(lambda:catalog(p)[:5]==[7,26,1,24,True],10,'stock count')
    p.click(id='sortBox')
    p.click(text='Price - High to Low')
    until(lambda:catalog(p)[5]==5,10,'sort option')
    time.sleep(1)
    check(p)
    need(cards(p)[:3]==['Field Notes 28','Field Notes 26','Field Notes 25'],'sort order')
    badges = [f for f in p.find(id='condLabel') if f['shown']]
    say('visible condition badges',[(f['text'],f['truncated']) for f in badges])
    need(len(badges)>=2 and all(f['text']=='Used' and not f['truncated'] for f in badges),'used badge clipped')
    grab(p,'10-filtered')
    p.click(id='forwardButton')
    until(lambda:catalog(p)==[7,26,2,2,True,5],10,'page two')
    check(p)
    need(cards(p)==['Field Notes 02','Field Notes 01'],'page order')
    grab(p,'11-page-two')
    p.click(text='Field Notes 02')
    p.wait(id='productNameText',text='Field Notes 02')
    grab(p,'12-no-photo')
    p.click(text='← Back',type='Button')
    p.wait(id='sortBox')
    time.sleep(1)
    check(p)
    need(catalog(p)==[7,26,2,2,True,5] and cards(p)==['Field Notes 02','Field Notes 01'],'return state')
    grab(p,'13-return')
    for trial in range(2):
        p.click(text='Field Notes 02')
        p.wait(id='productNameText',text='Field Notes 02')
        p.wait(text='No photos provided by the seller')
        grab(p,'repeat-empty-%d'%trial)
        p.click(text='← Back',type='Button')
        p.wait(id='sortBox')
        time.sleep(0.8)
        need(catalog(p)==[7,26,2,2,True,5], 'repeated back')
        p.click(text='Field Notes 01')
        p.wait(id='productNameText',text='Field Notes 01')
        until(lambda:any(f.get('status')==1 for f in p.find(id='photo')),20,'detail photo')
        grab(p,'repeat-photo-%d'%trial)
        p.click(text='← Back',type='Button')
        p.wait(id='sortBox')
        time.sleep(0.8)
        need(catalog(p)==[7,26,2,2,True,5], 'repeated back')

def run():
    prepare()
    seed = Person('seed')
    seed.start_daemon()
    a=user('cedar',':111')
    b=user('maple',':112')
    p=user('reader',':113')
    p.reopen()
    say('file login, empty')
    start_size=(OUT/'reader-gui.log').stat().st_size
    check(p)
    need(recent(p)==[0,0],'unexpected data')
    grab(p,'01-empty')
    enter(p)
    need(catalog(p)[:2]==[7,0],'expected empty category')
    grab(p,'02-empty-books')
    home(p)
    for i in range(29):
        listing([a,b][i%2],i)
        if i in [0,1,4]:
            until(lambda:indexed(p)==[i,1],45,'arrival '+str(i))
            until(lambda:recent(p)==[i+1,1 if i==0 else 2],15,'stale home '+str(i))
            check(p)
            grab(p,'arrival-%02d'%i)
            say('card widths', [f['w'] for f in p.find(id='cardMouse')])
            if i==4:
                enter(p)
                until(lambda:catalog(p)[:2]==[7,4],15,'first 4 books')
                grab(p,'books-04')
        elif i==6:
            until(lambda:catalog(p)[:2]==[7,6],20,'stale catalog')
            check(p)
            grab(p,'books-06')
            home(p)
        else: time.sleep(0.35)
    until(lambda:indexed(p)==[28,1],60,'category indexes')
    until(lambda:p.find(text='Field Notes 28') and p.find(text='28 listings'),25,'latest item and category')
    check(p)
    grab(p,'03-live')
    say('no GUI change after first login')
    until(lambda:recent(p)==[8,2],45,'eight recent cards')
    errors=[]
    for f in [buy,browse]:
        try: f(p)
        except Exception as ex:
            errors.append(f.__name__)
            diagnose(ex)
    need(not errors,'route failures '+str(errors))
    gui = (OUT/'reader-gui.log').read_bytes()[start_size:]
    say('post-login transport disconnects',gui.count(b'connection to server lost'))
    need(b'connection to server lost' not in gui, 'buyer disconnect during normal browsing')

def scrub(s):
    return re.sub(r'[A-Za-z0-9_+/=-]{24,}|/home/[^/ ]+','[redacted]',s)[:300]
def diagnose(ex):
    say('failure',type(ex).__name__,scrub(str(ex)),[x.lineno for x in traceback.extract_tb(ex.__traceback__)])
    for p in people:
        try:
            if not p.app or p.app.poll()!=None: continue
            say(p.name,'control ids',list(dict.fromkeys(f['id'] for f in p.find() if f['id']))[:50])
            if p.name=='reader' and p.find(id='walletButton') and not p.find(id='newUserButton') and any(p.find(id=i) for i in ['homeFlickable','sortBox','productNameText']):
                grab(p,'diagnostic-'+str(shots[0]))
                check(p)
        except Exception: pass
def logs():
    for path in OUT.glob('*.log'):
        data=path.read_text(errors='replace')
        warnings=Counter(scrub(l[l.find('qrc:/'):]) for l in data.splitlines() if re.search(r'qrc:/.*\.qml:\d+',l))
        say(path.name,len(data),'chars','QML',sum(warnings.values()),'errors',len(re.findall('error|failed',data,re.I)))
        for w,n in warnings.most_common(35): say(n,w)
        for line in data.splitlines():
            if re.search('error|failed|warning',line,re.I) and not re.search('pass(word)?|keys?|seed|wallet|mnemonic',line,re.I):
                say(path.name,scrub(line)[:130])
        for pattern in ['loginError [0-9]+','Q[A-Za-z]+: [^\n]{1,100}','[A-Za-z]+Error: [^\n]{1,100}','cannot load [^\n]{1,90}', 'not found','Permission denied','[Ff]atal [^\n]{1,100}']:
            hits=re.findall(pattern,data)
            if hits: say(len(hits),scrub(hits[-1]))
try:
    run()
    for path in OUT.glob('*-gui.log'):
        need(not re.search(r'qrc:/.*[.]qml:[0-9]+', path.read_text(errors='replace')), 'QML warnings')
    say('all routes passed')
except Exception as ex:
    diagnose(ex)
    sys.exit(1)
finally:
    logs()
    cleanup()
