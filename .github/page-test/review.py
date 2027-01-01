"""Run in the five-PR checkout. Uses upstream's QML host and a test-only backend."""
import os,sys,json
from pathlib import Path
root=Path.cwd()
sys.path.insert(0,str(root/'tests/escrow_ui'))
import render as R
import fake_backend as F
from PyQt5.QtCore import QObject,Qt,QUrl,QPointF,QTimer,pyqtProperty,pyqtSlot,pyqtSignal,qInstallMessageHandler,QT_VERSION_STR
from PyQt5.QtQml import qmlRegisterType,qmlRegisterSingletonType
from PyQt5.QtTest import QTest
from PyQt5.QtGui import QGuiApplication,QImage
from PyQt5.QtQuick import QQuickImageProvider
app=QGuiApplication([])
from PyQt5.QtCore import qVersion
print('Qt',qVersion())
out=Path(sys.argv[1]).absolute()
out.mkdir(exist_ok=True,parents=True)
errors=[]
def msg(_,context,t):
    if 'Failed to get image from provider' in t: print('photo unavailable',t)
    elif t not in errors: print('QT',t);errors.append(t)
qInstallMessageHandler(msg)
state='ready'
stock=6
photo=False
title='Stoneware mug'
retry=[]
class Listings(F.CartListings):
    updated=pyqtSignal()
    @pyqtProperty('QVariantMap',notify=updated)
    def listings(self):
        if state in ('loading','unavailable','missing'): return {}
        return {k:dict(key=k,listing_uuid=k,product_name=title if k=='Oak' else 'Coffee beans',product_images=[dict(name='a.png')] if photo else [],seller_id=k.split('-')[0],price=.1,currency='XMR',quantity=stock) for k in self.items}
    @pyqtProperty('QVariantMap',notify=updated)
    def states(self): return {k:'unknown' if state=='missing' else state for k in self.items}
    @pyqtSlot()
    def refresh(self):
        retry.append(list(self.items))
        self.notify()
    def notify(self):
        self.updated.emit()
        self.listingsChanged.emit()
class Ratings(QObject):
    listingUuid=pyqtProperty(str,lambda s:'',lambda s,x:None)
    ratings=pyqtProperty('QVariantList',lambda s:[],constant=True)
class Shop(F.User):
    @pyqtProperty(int)
    def cartQuantity(self): return sum(i['quantity'] for i in self.items)
    @pyqtSlot(str,result=bool)
    def hasFavorited(self,k): return False
    @pyqtSlot(str,int,result=int)
    def addToCart(self,k,n):
        self.calls.append(('add',k,n))
        for i in self.items:
            if i['key']==k:
                i['quantity']+=n
                break
        else: self.items.append(dict(key=k,seller_id=k,quantity=n,name=title))
        self.cartQuantityChanged.emit()
        return 0
    @pyqtSlot(str,int,result=bool)
    def removeFromCart(self,k,n):
        self.calls.append(('remove',k,n))
        for i in self.items:
            if i['key']==k:i['quantity']-=n
        self.items=[i for i in self.items if i['quantity']>0]
        self.cartQuantityChanged.emit()
        return True
class Back(F.Backend):
    @pyqtSlot('QVariantList',result=int)
    def getProductStarCount(self,r): return len(r)
    @pyqtSlot('QVariantList',result=float)
    def getProductAverageStars(self,r): return 0.
class Photos(F.ListingImage):
    def requestImage(self,key,size):return QImage(),size
R.User,R.Backend,R.ListingImage=Shop,Back,Photos
qmlRegisterType(Listings,'neroshop.ListingsModel',1,0,'CartListings')
qmlRegisterType(Ratings,'neroshop.ListingsModel',1,0,'ProductRatings')
qmlRegisterSingletonType(QUrl.fromLocalFile(str(Path(__file__).resolve().with_name('Enum.qml'))),'neroshop.Enums',1,0,'Enum')
R.HOST=R.HOST.replace('    Loader {','''    QtObject {id: toast; function showNotification(s) {host.last=s}}
    QtObject {id: messageBox; property string text; function open() {host.last=text}}
    QtObject {id: pageStack; function pushPage(url, mode) {loader.source=url}}
    property string last: ""
    Loader {id:loader;''')
def new(dark=True,size=(1024,480)):
    global p,u,w,loader
    p=R.Page(R.CHECKOUT,size,dark=dark)
    w=p.window; u=p.user; loader=p.field('pageLoader')
def visit(name):
    global view,ls
    loader.setProperty('source',QUrl.fromLocalFile(str(R.CHECKOUT.with_name(name+'Page.qml'))))
    R.wait(180)
    view=loader.property('item')
    assert view is not None
    ls=view.findChild(Listings)
    assert ls is not None,view.children()
def shot(n):
    p.shot(out/(n+'.png'))
    print(n,[(b.property('text'),b.isEnabled(),round(b.mapToScene(QPointF(0,b.height())).y())) for b in p.buttons()][:12], 'texts:',list(dict.fromkeys(t for i in p.items() if isinstance((t:=i.property('text')),str) and len(t)>4))[:24])
def change(s,qty=6):
    global state,stock
    state=s;stock=qty;ls.notify();R.wait(130)
def check(t):return p.button(t) and p.button(t).isEnabled()
checks=[]
def expect(desc,ok):
    checks.append((desc,bool(ok)))
    print('PASS' if ok else 'FAIL',desc)
def can():return check('Proceed to Checkout')
def cold():
    u.items=[];u.cartQuantityChanged.emit();R.wait()
def reset():
    u.items=[dict(key='Oak',seller_id='Oak',quantity=2,name='Mug')];u.cartQuantityChanged.emit();R.wait()
def review_product():
    view.setProperty('model',dict(key='Oak',quantity=6,product_name=title))
    ls.notify();R.wait(180)
new()
visit('Cart')
shot('cart')
expect('checkout on verified stock',can() and p.shows('6 in stock'))
expect('no promise of shipping calculation',not p.shows('Shipping is worked out at checkout'))
change('checking');shot('checking')
expect('saved cart explains disabled checkout',not can() and p.shows('Checking stock') and not p.shows('6 in stock'))
change('checking',1);shot('cached-low')
expect('no adjustment offered on stale stock',not p.button('Set to 1') and p.shows('Checking stock'))
change('unknown');shot('unknown')
expect('failed check does not report cached stock as current',not p.shows('6 in stock') and not can() and check('Retry'))
p.click('Retry')
expect('retry requests listing without removing cart',retry==[['Oak']] and u.cartQuantity==2)
change('missing');shot('missing')
expect('unknown without cached data',not can() and check('Retry') and check('Remove'))
change('unavailable');shot('expired')
expect('expired',not can() and p.shows('Unavailable or delisted'))
change('ready',1);shot('low')
expect('insufficient',not can() and check('Set to 1'))
p.click('Set to 1')
expect('reduce stock to one',u.cartQuantity==1 and can())
change('ready',0);shot('zero')
expect('no stock',not can() and p.shows('Out of stock'))
p.click('Remove');shot('empty')
expect('empty cart',u.cartQuantity==0 and p.shows('Your cart is empty') and not can())
change('ready')
visit('Product');review_product();shot('product')
expect('no photo or reviews',p.shows('No photos provided') and not p.shows('Reviews (') and check('Add to cart'))
change('checking');shot('product-checking')
expect('pending product does not report stale availability',p.shows('Checking stock') and not p.shows('In stock (') and not p.shows('6 in stock') and not check('Retry') and not check('Add to cart'))
change('loading')
expect('initial fetch shows checking, not Retry',p.shows('Checking stock') and not p.button('Retry'))
photo=True
change('unknown');shot('product-offline')
expect('photo and listing failure separate',p.shows('This photo could not be loaded') and check('Retry'))
p.click('Retry')
expect('product retry',len(retry)==2 and u.cartQuantity==0)
photo=False
change('ready',0)
expect('sold out',not check('Add to cart') and p.shows('Out of stock'))
title='Stoneware mug with a very long description '*15
change('ready')
shot('product-long')
button=p.button('Add to cart')
expect('four-line title and button inside 1024x600',any(i.property('text')==title and i.property('lineCount')==4 for i in p.items()) and button.mapToScene(QPointF(0,button.height())).y()<=480)
title='Stoneware mug';change('ready')
p.click('Add to cart')
expect('add by click',u.cartQuantity==1 and w.property('last').startswith('Added'))
visit('Cart');p.click('+')
expect('increment',u.cartQuantity==2)
p.click('−')
expect('decrement',u.cartQuantity==1)
reset()
u.items += [dict(key=k,seller_id=k.split('-')[0],quantity=1,name='Coffee beans') for k in ('Pine','Oak-2','Pine-2','Oak-3')]
u.cartQuantityChanged.emit();R.wait(200)
shot('five')
expect('5 listings, 2 sellers, 6 units',can() and len(u.items)==5 and p.shows('2 sellers') and p.shows('0.6000 XMR'))
reset()
u.items.append(dict(key='Pine',seller_id='Pine',quantity=1,name='Coffee beans'))
u.cartQuantityChanged.emit();R.wait(200);shot('two-cart')
expect('two sellers and subtotal',can() and p.shows('2 sellers') and p.shows('0.3000 XMR'))
p.click('Proceed to Checkout')
view=loader.property('item');ls=view.findChild(Listings)
shot('two-checkout')
expect('no missing photo warning for a listing without images',any(i.property('isBroken') is False and not i.property('resolvedSource') for i in p.items()) and not any(i.property('isBroken') for i in p.items()))
photo=True;change('ready')
expect('advertised photo still reports load failure',any(i.property('isBroken') for i in p.items()))
photo=False;change('ready')
expect('cart navigation and order groups',check('Place orders') and p.shows('0.3000 XMR'))
p.close()
new()
u.enabled=False
visit('Cart');visit('OrderCheckout')
p.fill_address();shot('default')
trust='I trust this seller and accept the risk'
expect('escrow off requires direct consent',p.shows('Direct payments have no escrow protection.') and not check('Place order') and check(trust))
risk=p.field('riskAccepted')
scroll=p.field('checkoutScroll')
def in_scroll():
    y=risk.mapToItem(scroll,QPointF(0,0)).y()
    print('risk top',y,'height',risk.height(),'visible region',scroll.height())
    return y>=0 and y+risk.height()<=scroll.height()
expect('offscreen consent has a visible path',in_scroll() or check('Review payment'))
if check('Review payment'):
    p.click('Review payment')
    shot('review')
expect('review reveals risk, no consent or submit',in_scroll() and not risk.property('checked') and not u.calls and not check('Place order'))
p.click(trust)
expect('hint gone after explicit consent',not p.button('Review payment'))
expect('direct consent enables submit',check('Place order'))
p.close()
new(False,(1280,780))
visit('Cart');visit('OrderCheckout')
p.fill_address();shot('light')
for code,msg0 in [('wallet','Open your wallet to place an order.'),('node','Connect your wallet to a node first.'),('sync','Wait for your wallet to finish syncing.'),('network','The connection to neroshop was lost. Reconnect and try again.')]:
    u.choice.update(problem=msg0,code=code)
    if code=='network':change('missing')
    view.refresh();R.wait(200)
    shot(code)
    expect(code+' blocks order and offers retry',not check('Place order') and check('Retry') and p.shows(msg0) and not u.calls)
u.choice.update(problem='',code='ok')
change('ready')
p.click('Retry');R.wait(200)
expect('retry after reconnection',check('Place order') and not u.calls)
p.fill_address()
change('ready',5)
u.reply=lambda a,r:dict(code='changed',changes=[dict(key='Oak',quantity=3,price=.15,currency='XMR')])
p.click('Place order')
shot('changed')
expect('change requires review',p.shows('5 → 3') and p.shows('0.3000 XMR') and len(u.calls)==1)
R.wait(600)
u.reply=lambda a,r:dict(code='unknown')
p.click('Place order');shot('unconfirmed')
expect('unconfirmed order suggests Orders',check('View orders') and len(u.calls)==2)
R.wait(650)
visit('Cart');visit('OrderCheckout')
p.fill_address()
change('ready',5)
u.reply=lambda a,r:dict(code='changed',changes=[dict(key='Oak',quantity=0,price=.1,currency='XMR')])
p.click('Place order');R.wait(650);shot('checkout-zero')
expect('zero on review blocks second submit',p.shows('Out of stock') and not check('Place order'))
visit('Cart');visit('OrderCheckout');p.fill_address()
u.items.append(dict(key='Pine',seller_id='Pine',quantity=1,name='Coffee beans'))
u.cartQuantityChanged.emit();R.wait(200)
def partial(a,r):
    u.items=u.items[1:]
    u.cartQuantityChanged.emit()
    return dict(code='partial',sellers=[dict(seller_id='Oak',code='ok'),dict(seller_id='Pine',code='unknown')])
u.reply=partial
p.click('Place orders');R.wait(180);shot('partial')
expect('two sellers partial',check('View orders') and p.shows('Oak · Order placed') and p.shows('Pine · In cart') and len(u.items)==1)
cold();visit('Cart');visit('OrderCheckout');shot('empty-checkout')
expect('empty checkout',p.shows('Your cart is empty') and not check('Place order'))
u.account='';u.userLogged.emit();R.wait()
expect('signed out checkout',p.shows('Sign in to check out'))
visit('Cart')
expect('signed out cart',p.shows('Sign in to view your cart'))
shot('guest')
p.close()
for width,h in [(800,600),(1024,480),(1280,780)]:
    new(False,(width,h))
    u.enabled=False
    visit('Cart');visit('OrderCheckout')
    for i in p.items():
        if i.property('text') and i.property('textFormat') is not None:
            f=i.property('font')
            if f.pixelSize()>0:f.setPixelSize(round(1.5*f.pixelSize()))
            else:f.setPointSizeF(1.5*f.pointSizeF())
            i.setProperty('font',f)
    R.wait(140)
    shot('big-'+str(width))
    risk=p.field('riskAccepted');scroll=p.field('checkoutScroll')
    expect(str(width)+' large button within window',p.button('Place order').mapToScene(QPointF(0,p.button('Place order').height())).y() <= h)
    if check('Review payment'):p.click('Review payment')
    expect(str(width)+' large consent visible after review',in_scroll() and not risk.property('checked') and not u.calls)
    p.close()
expect('no QML errors except simulated unavailable images',not errors)
print('summary',sum(ok for desc,ok in checks),'/',len(checks))
sys.exit(int(not all(ok for desc,ok in checks)))
