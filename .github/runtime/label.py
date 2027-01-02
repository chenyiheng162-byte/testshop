"""Use the built GUI and daemon. Only the Tor routing fixture and the window driver are local test tools."""
from lab import *
import sys
dest=pathlib.Path(sys.argv[4]).resolve()
variant=sys.argv[5]
assert socket.if_nameindex()==[(1,'lo')]
for name in ['neroshopd','driver.so','portmap.so','tor']:
    shutil.copyfile(SOURCE/name,APP/name)
    (APP/name).chmod(0o755)
shutil.copyfile(SOURCE/('long' if variant=='long' else 'neroshop'),APP/'neroshop')
(APP/'neroshop').chmod(0o755)
# No public bootstrap is reachable. Provide a separate Unix-only fake seed.
SEED='k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
import lab
lab.SEED=SEED
result={'variant':variant,'screens':[],'issues':[]}
def savefacts():
    (dest/'metrics.json').write_text(json.dumps(result,indent=2))
def check(cond,label):
    if not cond:result['issues'].append(label)
def record(stage,light,h):
    key=f'{variant}-{stage}-'+('light' if light else 'dark')+f'-{h}'
    buyer.ask('resize',w=1024,h=h)
    time.sleep(.45)
    if bool(buyer.ev('checked',id='themeSwitcher'))!=light:
        buyer.click(id='themeSwitcher')
    buyer.ask('park')
    time.sleep(.65)
    assert bool(buyer.ev('checked',id='themeSwitcher'))==light
    rows={}
    for ident in ['themeSwitcher','settingsButton','warning']+(['loginButton','newUserButton'] if stage=='entry' else ['walletButton','searchField']):
        f=buyer.wait(10,id=ident)[0]
        rows[ident]={k:f[k] for k in ('x','y','w','h','fullyVisible','window_h')}
        check(f['fullyVisible'] and f['window_h']==h,key+' '+ident)
        if ident=='warning':
            assert ('Never enter' in f['text'])==(variant=='long')
            assert 'Stagenet alpha' in f['text'] and 'test coins only' in f['text']
            assert 'Stagenet alpha' in f['window']
            rows[ident]['text']=f['text']
            for prop in ['paintedWidth','paintedHeight','color.toString()','parent.color.toString()']:
                rows[ident][prop]=buyer.ev(prop,id=ident)
            check(rows[ident]['paintedWidth']<=f['w'] and rows[ident]['paintedHeight']<=f['h']+1,key+' label fit')
            check(rows[ident]['color.toString()']==('#774300' if light else '#ffd078'),key+' color')
            check(rows[ident]['parent.color.toString()']==('#fff0cf' if light else '#392e1d'),key+' bg')
    if stage=='entry':
        for ident in ['newUserButton','loginButton']:
            f=rows[ident]
            check(f['y']+f['h']/2<=h-40,key+' '+ident+' above footer')
    result['screens'].append(dict(name=key,controls=rows))
    savefacts()
    shot=buyer.ask('capture',file=str(LOOP/'screen.png'))
    assert shot.get('ok') and shot['width']==1024 and shot['height']==h,shot
    shutil.copyfile(LOOP/'screen.png',dest/(key+'.png'))
    (LOOP/'screen.png').unlink()
def both(stage):
    for h in [720,600]:
        for light in [False,True]:
            record(stage,light,h)
def connect():
    buyer.open()
    until(lambda:buyer.ev('DaemonManager.daemonConnected',id='newUserButton'),40,'GUI connected')
try:
    result['step']='start'
    seed=Person('seed')
    seed.start_daemon()
    buyer=Person('buyer',':111',{'dark_theme':True,'theme':'DefaultDark','experimental_escrow':False})
    buyer.start_daemon()
    connect()
    result['step']='entry'
    both('entry')
    result['step']='create disposable Stagenet wallet'
    buyer.register()
    result['registration']=True
    result['step']='login'
    buyer.detach_window()
    connect()
    buyer.login()
    assert buyer.ev('Wallet.getNetworkTypeString()',id='walletButton')=='stagenet'
    result['step']='home'
    both('home')
    result['step']='scroll'
    def first_tile():
        return {k:v for k,v in buyer.wait(5,id='categoryTile')[0].items() if k in ('x','y','h','fullyVisible','window_h')}
    result['tile_before']=first_tile()
    for _ in range(6):
        assert buyer.ask('wheel',id='themeSwitcher',x=202,y=488,delta=-120)['ok']
        time.sleep(.55)
        result['tile_after']=first_tile()
        if result['tile_after']['fullyVisible']:break
    assert result['tile_after']['fullyVisible']
    assert buyer.ask('capture',file=str(LOOP/'scroll.png'))['ok']
    shutil.copyfile(LOOP/'scroll.png',dest/'category.png')
    result['step']='click'
    buyer.click(id='categoryTile',nth=0)
    result['empty_category_feedback']=bool(buyer.find(has='No listings in this category'))
    assert result['empty_category_feedback']
    assert not result['issues']
    result['step']='done'
except Exception as e:
    result['error']=type(e).__name__
    result['errorLines']=[]
    t=e.__traceback__
    while t:
        result['errorLines'].append([t.tb_frame.f_code.co_name,t.tb_lineno])
        t=t.tb_next
    # No form contents or wallet data are exported.
    for log in OUT.glob('*.log'):
        text=log.read_text(errors='replace')
        result[log.name]=[s[:140] for s in text.splitlines() if re.search('error while loading shared|cannot load|QQmlApplicationEngine failed|module .*not installed|is not a type|is not available|ReferenceError|not a function|Cannot assign|Could not load the Qt platform|segmentation fault|error: XDG|Cannot open display',s,re.I)][-7:]
    raise
finally:savefacts()
