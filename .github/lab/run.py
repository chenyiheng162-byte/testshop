from lab import *
import rpc, sqlite3, traceback
from rpc import clock,tip,mine
output=pathlib.Path('result').resolve()
report=[]
variant=MODE
group=sys.argv[4]
local=group.startswith('local')
port=18081 if local else 18089
gui=OUT/'river-gui.log'
p=None
def quit_gui():
    if not p.app:return
    if p.app.poll()==None:
        try:
            p.ask('quitWindow')
            say('window exit',p.app.wait(10))
        except Exception: say('forced close')
    p.close_window()
def conf(auto=True):
    path=p.cfg/'neroshop.conf'
    path.write_text('[monero]\ndaemon\\auto_sync='+str(auto).lower()+'\ndaemon\\node_type='+str(int(local))+'\ndaemon\\last_selected_node=http://127.0.0.1:18089\n')
    sp.run(['chown',p.user,path],check=True)
def window(label,delay=0,mode='ok',login='file',advance=0,auto=True):
    global startat,a,tag
    tag=label
    quit_gui()
    if advance:
        mine(miner,advance)
    say('OPEN',variant,group,label,login,delay,'tip',tip())
    startat=gui.stat().st_size if gui.exists() else 0
    a=rpc.plan=rpc.Plan(mode)
    p.open()
    if login=='register':
        p.register()
    elif login=='file':
        p.login()
    elif login=='seed':
        p.click(id='restoreFromSeedButton')
        p.wait(id='seedInput')
        need(p.ask('eval',id='seedInput',expr='seedInput.text='+json.dumps(p.words)).get('ok'),'seed input')
        p.type('1',id='walletRestoreHeightField')
        p.click(id='loginButton'); p.wait(50,id='searchField')
    else:
        a.release(0)
        return
    need(p.ev('User.logged'),'logged')
    a.release(delay)
    settings=json.loads(p.ev('JSON.stringify([settingsDialog.moneroDaemonAutoSync,settingsDialog.moneroNodeType,settingsDialog.lastSelectedNode,Wallet.getNetworkTypeString()])'))
    say('login settings',settings)
    need(settings[:2]==[auto,int(local)],'unexpected saved mode or auto-sync')
    if not local:
        need(settings[2]=='http://127.0.0.1:18089','unexpected saved remote')
    p.size()
def records():
    return [(k,int(v)) for k,v in re.findall(r'LAB401 (\w+) (\d+)',gui.read_bytes()[startat:].decode(errors='replace'))]
def shot(label):
    if p.find(id='walletButton') and not p.find(id='newUserButton') and p.ev('User.logged'):
        if variant!='old':p.ask('park')
        file=p.shot(label)
        if file:shutil.copyfile(file,output/(group+'-'+label+'.png'))
def observe(goal,duration=54,negative=False):
    last=None; old=0; wait=False; rises=0; falls=0; notice=[]; end=clock()+duration
    while True:
        rec=records()
        state=json.loads(p.ev('JSON.stringify([Wallet.isConnectedToDaemon(),Wallet.isSynced(),Wallet.isDaemonSynced(),!!Wallet.syncWaiting,Wallet.getSyncHeight()])'))
        if state[3]!=wait:
            wait=state[3]; rises+=int(wait);falls+=int(not wait)
            labels=p.find(has='Still waiting for the node')
            notice.append([a.t(),wait,len(labels)])
            say('notice',*notice[-1])
            if wait:shot(tag+'-waiting')
        levels=[v for k,v in rec if k in ('initial','after','failed','before')]
        h=levels[-1] if levels else None
        if last!=state or len(rec)!=old:
            say(tag,a.t(),'wallet',h,'connected/synced/daemon/wait/block',state,'trace',rec[old:][-10:])
            last=state;old=len(rec)
        if not negative and h==goal and state[:2]==[True,True] and ('after',goal) in rec:break
        if clock()>end:break
        time.sleep(.4)
    say('END',tag,'tip',goal,'wallet',h,'wait edges',rises,falls,'ports',dict(a.ports),'calls',dict(a.ops))
    report.append(dict(case=tag,tip=goal,height=h,state=state,trace=rec,edges=[rises,falls],notices=notice,ports=dict(a.ports),ops=dict(a.ops),directory=a.replied))
    (output/'results.json').write_text(json.dumps(report,indent=1))
    if negative:
        need(not state[0] and not a.ports and not any(k=='request' for k,v in rec),'unexpected connect')
    else:
        need(h==goal and state[:2]==[True,True] and ('after',goal) in rec,'failed catch-up')
        need(list(a.ports)==[port],'wrong endpoint')
    return rises,falls
def follow():
    global tag
    tag+='-new'
    goal=mine(miner,3)
    observe(goal,52)
def route(delay,login='file'):
    window(login+str(delay),delay,login=login,advance=24)
    if variant=='old' and delay>5:
        observe(tip(),delay+10,True)
        need(a.replied!=None,'no directory reply')
        need(any(k=='initial' and h<tip() for k,h in records()),'baseline started at tip')
        need(p.find(has='Choose a remote node'),'missing baseline node-choice prompt')
        dismiss()
        p.ask('hover',id='moneroDaemonSyncBar')
        time.sleep(1)
        need(p.find(has='Disconnected'),'missing baseline Disconnected tooltip')
        say('disconnect tooltip',True)
        shot(tag)
    else:
        observe(tip())
        need(any(k=='initial' and h<tip() for k,h in records()),'catch-up started at tip')
        need(a.replied!=None or local,'missing directory')
        follow()
        if delay==15:shot(tag)
def pay():
    global tag
    tag='payment'
    balance=p.ev('Wallet.balanceUnlocked')
    say('balances unlocked / total',balance,p.ev('Wallet.balanceLocked'),'sync start',p.ev('Wallet.getSyncStartHeight()'))
    need(balance and balance>1,'no funds')
    p.click(id='walletButton')
    p.wait(8,id='balanceDisplay'); say('Funds opened')
    shot('funds')
    p.click(text='Send',type='Button')
    p.wait(6,id='addressField')
    need(p.ask('eval',id='addressField',expr='addressField.text='+json.dumps(miner)).get('ok'),'address')
    p.type('1',id='amountField')
    p.click(id='sendButton')
    p.wait(6,has='Please enter your wallet password')
    p.click(text='OK',type='Button')
    try:until(lambda:a.sent>0,35,'no relay',.3)
    except Exception:
        say('relay failure',dict(a.ops),'pending',p.ev('Wallet.paymentPending'))
        raise
    until(lambda:not p.ev('Wallet.paymentPending'),20,'pending')
    time.sleep(6)
    pool=rpc.call('get_info')['tx_pool_size']
    say('relay attempts',a.sent,'pool',pool)
    need(pool==1 and a.sent==1,'expected one payment')
    pending=json.loads(rpc.post('/get_transaction_pool')[1])['transactions']
    need(len(pending)==1,'expected one pending transaction')
    say('regtest tx',pending[0]['id_hash'])
    follow()
    need(a.sent==1 and rpc.call('get_info')['tx_pool_size']==0,'mining or repeat relay')
    body=json.dumps({'txs_hashes':[pending[0]['id_hash']]}).encode()
    confirmed=json.loads(rpc.post('/get_transactions',body)[1])['txs']
    need(len(confirmed)==1 and not confirmed[0]['in_pool'],'payment not mined')
    need(confirmed[0]['tx_hash']==pending[0]['id_hash'],'confirmation hash changed')
    say('post-mining relay count',a.sent,'pool',rpc.call('get_info')['tx_pool_size'])
    say('one confirmed relay across refresh, block',confirmed[0]['block_height'],'wallet tip',tip())
def diag(e):
    lines=[f.lineno for f in traceback.extract_tb(e.__traceback__)]
    msg=str(e) if isinstance(e,RuntimeError) else ''
    say('FAIL',type(e).__name__,lines,re.sub('[A-Za-z0-9_/+=-]{24,}','...',msg[:100]))
    if (OUT/'chain.out').exists():
        line=(OUT/'chain.out').read_text(errors='replace')
        say('monerod diagnostic',re.findall(r'unrecognised option .{1,40}|[Ee]rror [a-z ]{1,34}',line)[-3:])
    if gui.exists():
        data=gui.read_text(errors='replace')
        say('recent',re.findall(r'LAB401 \w+ \d+|loginError \d+|Auto-sync is turned (?:on|off)|Could not initialize local wallet keys|qrc:/[A-Za-z0-9/_.]+:\d+',data)[-18:])
    if p:
        say('daemon validation',re.findall(r'verify: (?:Invalid signing address|Invalid signature|Data verification failed)',p.log.read_text(errors='replace'))[-8:])
    if p and p.app and p.app.poll()==None:
        try:
            say('visible controls',list(dict.fromkeys(x['id'] for x in p.find() if x['id']))[:48])
            shot(tag+'-failed')
        except Exception:pass
def setup():
    global p,miner,chain
    prepare()
    chain=rpc.start_chain()
    for x in [19001,18081,18089,34568]:rpc.listen(x)
    Person('seed').start_daemon()
    p=Person('river',':111',{'experimental_escrow':False})
    p.start_daemon()
    p.ipc=socket.create_connection((NODEIP,50880+p.off),10)
    conf()
    window('setup',login='setup')
    p.click(id='newUserButton');p.type('quartz',id='walletNameField')
    pw=token_hex(12)
    for key in ['walletPasswordField','walletPasswordConfirmField']:p.type(pw,id=key)
    p.click(id='generateKeysButton');p.wait(40,id='walletPageNextButton')
    miner=p.ev('Wallet.getPrimaryAddress()',id='walletPageNextButton')
    need(len(miner)==95,'miner')
    p.ev('settingsDialog.save()',id='walletPageNextButton')
    quit_gui()
    mine(miner,320)
    window('register',8,login='register')
    p.words=p.ev('Wallet.getSeed()')
    addr=p.ev('Wallet.getPrimaryAddress()')
    need(len(p.words.split())==25 and len(addr)==95 and miner!=addr,'account')
    db=p.cfg/'datastore/data.sqlite3'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        mapped=conn.execute("SELECT count(*) FROM mappings WHERE search_term=? AND content='user'",(addr,)).fetchone()[0]
    say('registered account mappings',mapped)
    need(mapped>=1,'regtest account was not indexed by neroshopd')
    if variant=='old':
        observe(tip(),18,True)
    else:
        observe(tip());follow()
    quit_gui()
    mine(addr,20)
    mine(miner,135)
def dismiss():
    for _ in range(3):
        if not p.find(id='titleBarCloseButton'): break
        p.click(id='titleBarCloseButton')
def startup():
    global chain
    quit_gui()
    expected=mine(miner,32)
    stop(chain)
    window_without_node()
    time.sleep(6.5)
    say('before daemon start',records(),a.ports)
    need(a.ports and not p.ev('Wallet.isConnectedToDaemon()'),'not offline')
    chain=rpc.start_chain()
    need(tip()==expected,'regtest chain was not preserved across daemon restart')
    observe(expected,65)
    follow()
def window_without_node():
    global a,tag,startat
    tag='startup'
    a=rpc.plan=rpc.Plan()
    startat=gui.stat().st_size
    p.open()
    p.login()
    a.release(0)
def loss(mode):
    window(mode,0,mode,login='seed',advance=460 if mode=='slow' else 350)
    edges=observe(tip(),155)
    if mode=='drop':
        need(a.down and clock()>=a.down,'no drop')
        need(any(k=='failed' and 1<v<tip() for k,v in records()),'no intermediate failed height')
    if mode=='slow':need(a.block>=8 and edges==(0,0) and a.t()>64,'slow coverage')
    if mode=='stall':
        shot('resumed')
        need(edges==(1,1),'stall edges')
        notices=report[-1]['notices']
        need([row[2] for row in notices]==[1,0],'waiting label did not appear and clear')
    follow()
def off():
    quit_gui()
    conf(False)
    try:
        window('off',8,advance=12,auto=False)
        observe(tip(),15,True)
    finally:quit_gui();conf(True)
def cancel_retry(action):
    # A real failed probe is required. No manual Connect, logout or restart
    # between changing the preference and measuring late retries.
    quit_gui()
    conf()
    try:
        window('cancel-'+action,advance=24)
        a.down=clock()+60
        until(lambda: ('probe',0) in records(),18,'failed first probe',.1)
        need(a.ports[port]>0 and ('request',0) in records(),'no remote probe')
        time.sleep(.3)
        dismiss()
        p.ev('(settingsDialog.currentIndex=1, settingsDialog.open())')
        time.sleep(.6)
        if action=='local':
            p.click(sec=3,id='localNodeButton')
        elif action=='off':
            p.click(sec=3,id='autoNodeSyncSwitch')
        prefs='JSON.stringify([settingsDialog.moneroNodeType,settingsDialog.moneroDaemonAutoSync])'
        selected=json.loads(p.ev(prefs))
        need(selected[0]==int(action=='local') and
             (action=='local' or selected[1]==(action=='keep')),'wrong selection')
        before=dict(a.ports)
        rec=records()
        need([v for k,v in rec if k=='probe']==[0],'missed first backoff')
        need(not p.ev('Wallet.isConnectedToDaemon()'),'not offline at cancellation')
        a.down=0
        goal=tip()
        retry=action=='keep' or variant=='prior'
        t=clock()
        end=t+(45 if retry else 17)
        connected=False
        while clock()<end:
            state=json.loads(p.ev('JSON.stringify([Wallet.opened,Wallet.isConnectedToDaemon(),Wallet.isSynced()])'))
            need(state[0] and p.ev('User.logged'),'wallet closed during observation')
            connected |= any(state[1:])
            if retry and all(state) and ('after',goal) in records(): break
            time.sleep(.3)
        after=dict(a.ports)
        new=records()[len(rec):]
        row=dict(case=tag,variant=variant,settings=selected,tip=goal,seconds=round(clock()-t,2),
                 portsBefore=before,portsAfter=after,trace=rec,eventsAfter=new,state=state)
        shot(tag)
        say('CANCEL',row)
        report.append(row)
        (output/'results.json').write_text(json.dumps(report,indent=1))
        need(json.loads(p.ev(prefs))==selected,'selection did not persist')
        if retry:
            need(all(state) and ('after',goal) in new and a.ports[port]>before[port],
                 'remote retry not observed')
        else:
            need(not connected and before==after and not new,'unexpected retry')
    finally:
        quit_gui()
        conf()

def switch():
    global port,tag
    window('switch')
    a.down=clock()+30
    time.sleep(6.5)
    dismiss()
    need(a.ports[port]>0,'missing initial request')
    p.ev('(settingsDialog.currentIndex=1, settingsDialog.open())')
    time.sleep(.7)
    p.ev('settingsDialog.moneroNodeType=0')
    time.sleep(.3)
    for key,val in [('moneroNodeIPField','127.0.0.1'),('moneroNodePortField','34568')]:
        p.ev(key+'.text='+json.dumps(val),id=key)
    key='remoteNodeConnectButton'
    p.wait(6,id=key,enabled=True)
    p.reveal(id=key)
    n=a.ports[port]
    say('click Connect',a.t(),'old requests',n)
    need(p.ask('click',id=key).get('ok'),'manual connect click')
    time.sleep(.4)
    p.ev('settingsDialog.close()')
    until(lambda:a.ports[34568]>0,15,'manual endpoint received no requests',.2)
    need(a.ports[port]==n,'old endpoint after Connect click')
    until(lambda:('after',tip()) in records(),45,'manual switch')
    a.down=0
    time.sleep(13)
    say('switch wallet',next(h for k,h in reversed(records()) if k=='after'),'ports',a.ports,n,'tip',tip())
    need(a.ports[34568]>0 and a.ports[port]==n,'stale retry')
    p.ev('Wallet.close(false)')
    time.sleep(1)
    before=sum(a.ports.values())
    time.sleep(11)
    say('wallet closed',p.ev('Wallet.opened'),before,sum(a.ports.values()))
    need(not p.ev('Wallet.opened') and before==sum(a.ports.values()),'traffic after close')
def extra():
    for fn in ([startup,lambda:loss('drop'),off,switch] if group.endswith('fault') else [lambda:loss('slow'),lambda:loss('stall')]):
        try:fn()
        except Exception as e:
            diag(e);errors.append(tag)
            if 'chain' in globals() and chain.poll()!=None:return
def peers():
    global chain
    quit_gui()
    known=mine(miner,600)
    stop(chain)
    def runone(name,port,target):
        args=[SOURCE/'monerod','--regtest','--keep-fakechain','--fixed-difficulty','1','--non-interactive','--no-igd','--no-zmq','--allow-local-ip','--disable-dns-checkpoints','--check-updates','disabled','--data-dir',ROOT/name,'--rpc-bind-ip',NODEIP,'--rpc-bind-port',str(port),'--p2p-bind-ip',NODEIP,'--p2p-bind-port',str(port+1),'--add-exclusive-node','127.0.0.1:'+str(target),'--log-file',ROOT/(name+'.log')]
        return start(args,name+'.out')
    leader=runone('chain',29081,29999)
    def leader_ready():
        need(leader.poll()==None,'leader exited')
        try:return tip(29081)==known
        except OSError:return False
    until(leader_ready,30,'leader did not reopen the mined chain')
    gate=socket.socket()
    gate.bind((NODEIP,29085));gate.listen()
    release=threading.Event()
    def link():
        def copy(r,w,limit):
            sent=0
            try:
                while buf:=r.recv(4096):
                    w.sendall(buf);sent+=len(buf)
                    if limit and sent>=32000:release.wait(65)
            except OSError:pass
            try:w.shutdown(socket.SHUT_WR)
            except OSError:pass
        while True:
            c,_=gate.accept()
            try:peer=socket.create_connection((NODEIP,29082),5)
            except OSError:
                c.close()
                say('private peer forwarded connection failed')
                continue
            say('private peer forwarded connection')
            peer.settimeout(None)
            for x,y,lim in [(c,peer,False),(peer,c,True)]:threading.Thread(target=copy,args=(x,y,lim),daemon=True).start()
    threading.Thread(target=link,daemon=True).start()
    chain=runone('follower',28081,29085)
    def behind():
        need(chain.poll()==None,'follower exited')
        try:r=rpc.call('get_info')
        except Exception:return
        say('peer target',known,r['height'],r['target_height'],r['synchronized'])
        return r['height']<r['target_height'] and r['target_height']>=known
    until(behind,38,'private peer sync not started',2)
    window('p2p')
    time.sleep(9)
    partial=[h for k,h in records() if k in ('initial','after','failed','before')]
    state=json.loads(p.ev('JSON.stringify([Wallet.isConnectedToDaemon(),Wallet.isSynced(),Wallet.isDaemonSynced()])'))
    say('local before release',partial,state)
    need(behind(),'missed peer gap')
    need(a.ports[port]>0 and ('request',1) in records(),'no local probe during peer gap')
    need(partial and partial[-1]<known and not state[2],'wallet did not observe unsynced local node')
    shot('behind')
    release.set()
    until(lambda:tip()==known,90,'peer still behind')
    say('peer caught up',tip())
    observe(known,85)
    need(p.ev('Wallet.isDaemonSynced()'),'daemon still behind')
    shot('caught-up')
    follow()

def run():
    setup()
    if group.endswith('-cancel'):
        for action in ('keep','local','off'):
            try:cancel_retry(action)
            except Exception as e:diag(e);errors.append(action)
        return
    if group.endswith('-pay'):
        for delay in [0,3,8,15]: route(delay)
        say('file unlocked / total',p.ev('Wallet.balanceUnlocked'),p.ev('Wallet.balanceLocked'),'sync start',p.ev('Wallet.getSyncStartHeight()'))
        route(15,'seed')
        need(p.ev('Wallet.verifyPassword("")'),'unexpected restored wallet password')
        pay()
        return
    if group in ('old','fixed','stack','local'):
        for delay in [0,3,8,15]:
            try:route(delay)
            except Exception as e:diag(e);errors.append(str(delay))
        try:route(15,'seed')
        except Exception as e:diag(e);errors.append('seed')
    elif group=='localpeer':peers()
    else:extra()
errors=[]
try:
    run()
    need(not errors,'cases '+str(errors))
    say('PASS',group)
except Exception as e:
    diag(e);sys.exit(1)
finally:
    cleanup()
