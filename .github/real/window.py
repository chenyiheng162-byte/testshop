"""Use the pinned shipping-window lab on an isolated network. Do not export account logs."""
import json, os, re, sys, threading, time, traceback
from pathlib import Path
from lab import (A, B, APP, LOOP, OUT, Person, prepare, cleanup, need, until, photo,
                 wallet_tool, make_miner, people, say)

theme=sys.argv[4]
assert theme in ('dark','light','busy')
mode='busy' if theme=='busy' else 'offline'
if mode=='busy':theme='dark'
output=Path(sys.argv[5])
result=dict(theme=theme,mode=mode, trace=[], clicks=0)
clock=time.monotonic
begin=None
def elapsed(): return round(clock()-begin,3)
def snapshot(label):
    assert buyer.ev('User.logged') and not buyer.find(id='seedInput') and not buyer.find(id='backupText')
    buyer.grab(output/(label+'.png'))
    (output/'metrics.json').write_text(json.dumps(result,indent=2))
def register(name, display):
    p=Person(name,display,{'experimental_escrow':False, 'dark_theme':theme=='dark', 'theme':'DefaultDark' if theme=='dark' else 'DefaultLight'})
    if theme=='light':
      with (p.cfg/'neroshop.conf').open('a') as cfg:
        cfg.write('[General]\ndark_theme=false\ntheme=DefaultLight\n')
    if mode=='onion':
        hs=p.cfg/'tor/hidden_service'
        hs.mkdir(parents=True,mode=0o700)
        (hs/'hostname').write_text((Path('/tmp/tor-window')/('hs'+str(p.off//1000))/'hostname').read_text())
        import shutil
        for path in (hs.parent,hs,hs/'hostname'):
            shutil.chown(path,p.user,p.user)
    p.start_daemon()
    p.open()
    p.register()
    say(name,'registered')
    return p
def setup():
    global seller,buyer
    prepare()
    if mode=='onion':
        import torlab
        os.environ['PATH']='/opt/tor-tools/usr/bin:'+os.environ['PATH']
        torlab.launch()
        torlab.check()
        hosts=[Path('/tmp/tor-window/hs%d/hostname'%i).read_text().strip() for i in (1,2,3)]
        (LOOP/'private-peers').write_text(' '.join(hosts))
        (LOOP/'use-onion').write_text(hosts[0])
    A.start()
    B.start()
    wallet_tool()
    make_miner()
    seed=Person('seed')
    seed.start_daemon()
    seller=register('seller',':111')
    buyer=register('buyer',':112')
    for p in (seller,buyer):
        p.reopen()
    seller.option='Finalize'
    title='Harbor'
    seller.sell(title,[photo(rgb,title+str(i)) for i,rgb in enumerate([(32,121,192),(190,60,50),(48,146,82)])])
    seller.orders()
    buyer.reopen()
    if buyer.ev('checked',id='themeSwitcher') != (theme=='light'):
        buyer.click(id='themeSwitcher')
    result['light_checked']=buyer.ev('checked',id='themeSwitcher')
    assert result['light_checked']==(theme=='light')
    buyer.type(title,id='searchField')
    buyer.click(id='searchButton')
    until(lambda: any('(Results: 1)' in t for t in buyer.texts()) and any(title in t for t in buyer.texts()),100,'search')
    time.sleep(2)
    buyer.ask('resize',w=1190,h=1000)
    buyer.ask('park')
    time.sleep(.5)
    assert not any('/cover' in v.get('source','') for v in buyer.find(type='Image'))
    snapshot('search')
    if mode in ('late','offline'):
        seller.shutdown()
        assert seller.ports_closed()
        result['closed']=True
    if mode=='offline':
        (LOOP/'defer-error').touch()
    if mode=='busy':
        (LOOP/'slow').write_text((seller.cfg/'tor/hidden_service/hostname').read_text().strip())

previous=None
def see():
    global previous
    info=buyer.ask('photos')
    now=elapsed()
    current=(info['images'],info['labels'])
    if current!=previous:
        previous=current
        entry=dict(t=now,**info)
        result['trace'].append(entry)
        say(mode,entry)
    images,labels=current
    if len(images)!=4:return (False,False,False)
    result.setdefault('four_controls',now)
    main=[i for i in images if i['main']]
    assert len(main)==1
    if any(i['state']==1 for i in images): result.setdefault('any_photo',now)
    if main[0]['state']==1:result.setdefault('first',now)
    if all(i['state']==1 and i['w']>0 for i in images):
        assert len({i['slot'] for i in images})==3
        result.setdefault('all',now)
        return (True,True,False)
    return (main[0]['state']==1, False, all(i['state']==3 and i['n']==3 for i in images))

def completion():
    until(lambda:see()[1],100,'gallery readiness',.05)
    time.sleep(.45)
    snapshot('ready')

def concurrent():
    busy=mode=='busy'
    if busy:
        until(lambda:(LOOP/'packets').exists(),10,'image data on wire',.05)
    else:
        completion()
    path=LOOP/'packets'
    def active():
        return any(i['state']==2 for i in buyer.ask('photos')['images'])
    assert active()==busy
    result['start_chunks']=path.stat().st_size if busy else 0
    if busy:
        assert any(i['spin'] for i in buyer.ask('photos')['images'])
        buyer.ask('resize',w=1100,h=720)
        time.sleep(.5)
        def at(): return buyer.find(id='productImage')[0]
        pos=at()
        result['scroll']=[pos['y']]
        result['motion']=[]
        for delta in [-120,120]:
            pos=at()
            need(buyer.ask('wheel',id='productImage',x=pos['x'],y=pos['y'],delta=delta).get('ok'),'wheel')
            points=[]
            for _ in range(16):
                time.sleep(.10)
                points.append(at()['y'])
            result['motion'].append(points)
            result['scroll'].append(points[-1])
            assert any(i['spin'] and i['main'] for i in buyer.ask('photos')['images'])
        buyer.ask('resize',w=1190,h=1000)
        time.sleep(.5)
        result['running_after_scroll']=any(i['spin'] for i in buyer.ask('photos')['images'])
    result['start_work']=elapsed()
    pub=next(seller.cfg.rglob(seller.address+'.pub')).read_text()
    note='Please confirm the blue picture.'
    cmd='User.sendMessage('+json.dumps([seller.address,note,pub])[1:-1]+')'
    started=clock()
    need(buyer.ask('eval',expr=cmd,id='walletButton').get('ok'),'message call')
    result['message_ms']=round(1000*(clock()-started))
    started=clock()
    result['spinner_at_click']=any(i['spin'] for i in buyer.ask('photos')['images'])
    buyer.click(text='Add to cart')
    buyer.wait(12,id='cartButtonText',text='1')
    assert active()==busy
    result['cart_ms']=round(1000*(clock()-started))
    address=dict(name='Local Test',address='Test Street',apt_number='',city='Boston',state='Massachusetts',zip_code='02115')
    started=clock()
    reason=buyer.ev('User.createOrder('+json.dumps(json.dumps(address))+',2)')
    result['order_ms']=round(1000*(clock()-started))
    need(reason=='','order did not complete')
    result['end_work']=elapsed()
    result['end_chunks']=path.stat().st_size if busy else 0
    result['still_loading']=active()
    if busy:
        assert result['end_chunks']>result['start_chunks']
        snapshot('in-progress')
        (LOOP/'slow').unlink()
        completion()
    def has_message():
        return seller.ev('User.getMessages().some(function(x){return x.verified && x.content==='+json.dumps(note)+' && x.sender_id==='+json.dumps(buyer.address)+'})')
    def orders():
        return [r for r in buyer.rows() if r['role']=='buyer' and r['seller_id']==seller.address and r['signed'] and not r.get('unconfirmed')]
    until(orders,60,'signed order')
    assert len(orders())==1 and orders()[0]['customer_id']==buyer.address and orders()[0]['payment_option']==seller.option
    result['signed_order']=True
    until(has_message,90,'message receipt')
    result['verified_message']=True
    buyer.orders()
    time.sleep(1)
    snapshot('orders')
    if busy:
        a,b,c=result['scroll']
        assert b<a-1 and c>b+1 and result['spinner_at_click'] and result['running_after_scroll']

def run():
    global begin
    setup()
    if mode=='onion':
        path=LOOP/'rx-3000'
        result['prior_bulk']=sum(map(int,path.read_text().split())) if path.exists() else 0
    begin=clock()
    if not buyer.ask('click',id='productImage',nth=0).get('ok'):
        need(buyer.ask('click',text='Harbor').get('ok'),'open result')
    if mode=='late':
        def restart():
            time.sleep(max(0,begin+12-clock()))
            result['restart']=elapsed()
            seller.start_daemon()
            result['joined']=elapsed()
        thread=threading.Thread(target=restart,daemon=True)
        thread.start()
        def watch():
            until(lambda:seller.listens(50881),45,'seller port',.10)
            result['listening']=elapsed()
        threading.Thread(target=watch,daemon=True).start()
    until(lambda: (see(), 'four_controls' in result)[1],20,'photo controls',.025)
    if mode in ('control','busy'):
        concurrent()
    elif mode=='offline':
        time.sleep(.6)
        assert not see()[0] and not previous[1] and all(i['spin'] for i in previous[0])
        result['loading']=elapsed()
        snapshot('loading')
        end=clock()+240
        while clock()<end:
            ready,_,failed=see()
            assert not ready
            for i in previous[0]:
                assert i['spin']==(i['state']==2 or (i['state']==3 and i['n']<3))
            if 'retry' not in result and any(i['n']>0 and i['spin'] for i in previous[0]):
                result['retry']=elapsed()
                snapshot('retry')
            if failed:break
            time.sleep(.06)
        assert failed and seller.ports_closed()
        result['failed']=elapsed()
        time.sleep(.25)
        snapshot('failed')
        result['failure_labels']=previous[1]
        result['ink']=buyer.ev('String(color)',id='message',nth=0)
        result['bar']=buyer.ev('String(parent.color)',id='message',nth=0)
        if theme=='light':assert result['ink']=='#20202b' and result['bar']=='#efeff6'
        assert previous[1].count('Retry')==3 and previous[1].count('Failed. Click to retry')==1
        result['restart']=elapsed()
        seller.start_daemon()
        result['joined']=elapsed()
        assert see()[2]
        result['click_at']=elapsed()
        need(buyer.ask('photoClick').get('ok'),'click once')
        result['clicks']=1
        time.sleep(.45)
        see()
        snapshot('clicked')
        assert any(i['spin'] and i['main'] for i in previous[0])
        until(lambda:see()[0],45,'main after single click',.05)
        time.sleep(.45)
        snapshot('one-click')
        assert not any(i['spin'] and i['main'] for i in previous[0])
        for nth in range(3):
            if any(i['slot']==nth and not i['main'] and i['state']==3 for i in buyer.ask('photos')['images']):
                buyer.click(id='message',nth=0)
        until(lambda:see()[1],75,'recover thumbnails',.10)
        time.sleep(.5)
        snapshot('recovered')
        assert result['loading']<result['retry']<result['failed']
    else:
        if mode=='late':
            time.sleep(.5)
            snapshot('offline')
        completion()
        if mode=='late':
            thread.join(55)
            assert 10<=result['restart']<=result['listening']<=20 and result['first']>result['restart'] and 'joined' in result
try:
    run()
    if mode=='onion':
        result['circuits']={i:(LOOP/('tor-'+str(i*1000))).read_text().splitlines() for i in (2,3)}
        result['bulk']=sum(map(int,(LOOP/'rx-3000').read_text().split()))-result['prior_bulk']
        assert result['bulk']>50000
        assert '2 50881' in result['circuits'][3] or '3 50881' in result['circuits'][2]
    result['ok']=True
except BaseException as exc:
    result['ok']=False
    result['failure']=type(exc).__name__
    result['lines']=[(Path(t.filename).name,t.lineno,t.name) for t in traceback.extract_tb(exc.__traceback__)]
    result['detail']=re.sub(r'[A-Za-z0-9/+_-]{38,}', '[omitted]',str(exc)[:120]) if not any(x in str(exc).lower() for x in ('seed','password','walletname','typing','eval','words','private','login')) else 'setup error'
    if 'buyer' in globals() and begin:
        try: snapshot('last')
        except Exception:pass
    raise
finally:
    for p in people:
        text=(OUT/(p.name+'-gui.log')).read_text(errors='replace') if (OUT/(p.name+'-gui.log')).exists() else ''
        result[p.name+'_events']={'lost_ipc':text.count('connection to server lost'),'missing_image':text.count('Image unavailable'),'binding_loop':text.count('Binding loop'),'reference_error':text.count('ReferenceError')}
    (output/'metrics.json').write_text(json.dumps(result,indent=2))
    cleanup()
