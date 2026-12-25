"""Private network of real Java I2P routers in Docker (own network id, --internal bridge, no reseed)
with SAM clients next to them. Usage: sudo python3 lab.py IMAGE BIN_DIR OUT_DIR HOLD_SECONDS [neroshopd]"""
import subprocess as sp, pathlib, time, sys, os, base64, hashlib, re, shutil, threading, datetime, json
IMAGE,BIN,OUT,HOLD=sys.argv[1],pathlib.Path(sys.argv[2]).resolve(),pathlib.Path(sys.argv[3]).resolve(),int(sys.argv[4])
DAEMON=len(sys.argv)>5
N=10; ROOT=pathlib.Path('/tmp/net'); OUT.mkdir(parents=True,exist_ok=True)
utc=lambda: datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S')
def say(*a): print(utc(),*a,flush=True)
def run(*c,**k): return sp.run([str(x) for x in c],capture_output=True,text=True,**k)
ROUTER='''i2np.allowLocal=true
i2np.bandwidth.inboundBurstKBytes=195310
i2np.bandwidth.inboundBurstKBytesPerSecond=9765
i2np.bandwidth.inboundKBytesPerSecond=9760
i2np.bandwidth.outboundBurstKBytes=195310
i2np.bandwidth.outboundBurstKBytesPerSecond=9765
i2np.bandwidth.outboundKBytesPerSecond=9760
i2np.ipv4.firewalled=false
i2np.ipv6.firewalled=false
i2np.lastIPv6Firewalled=false
i2np.upnp.enable=false
i2np.ntcp.port=12345
i2np.udp.port=12345
i2np.udp.internalPort=12345
i2cp.hostname=127.0.0.1
i2p.insecureFiles=true
i2p.reseedURL=https://localhost:3333/foo
i2p.dir.base=/i2p
i2p.dir.config=/i2p/.i2p
router.blocklist.enable=false
router.floodfillParticipant=%s
router.networkID=99
router.newsRefreshFrequency=0
router.rebuildKeys=false
router.rejectStartupTime=20000
router.reseedDisable=true
router.sharePercentage=80
router.sybilFrequency=0
router.updateDisabled=true
routerconsole.advanced=true
routerconsole.welcomeWizardComplete=true
stat.full=true
time.disabled=true
time.sntpServerList=localhost
'''
LOGGER='''logger.defaultLevel=ERROR
logger.minimumOnScreenLevel=CRIT
logger.dateFormat=yyyy-MM-dd HH:mm:ss.SSS
logger.record.net.i2p.sam=DEBUG
'''
CLIENTS={'00-net.i2p.router.web.RouterConsoleRunner-clients.config':'''clientApp.0.args=7657 127.0.0.1 ./webapps/
clientApp.0.main=net.i2p.router.web.RouterConsoleRunner
clientApp.0.name=I2P Router Console
clientApp.0.onBoot=true
clientApp.0.startOnLoad=true
''','01-net.i2p.sam.SAMBridge-clients.config':'''clientApp.0.args=sam.keys 127.0.0.1 7656 i2cp.tcp.host=127.0.0.1 i2cp.tcp.port=7654
clientApp.0.main=net.i2p.sam.SAMBridge
clientApp.0.name=SAM application bridge
clientApp.0.startOnLoad=true
'''}
def pid(i): return run('docker','inspect','-f','{{.State.Pid}}',f'r{i}').stdout.strip()
def ns(i,*c): return ['nsenter','-t',pid(i),'-n',*[str(x) for x in c]]
def up():
    print(run('docker','network','create','--internal','--subnet','10.77.0.0/16','i2plab'))
    for i in range(N):
        d=ROOT/f'r{i}'; (d/'clients.config.d').mkdir(parents=True)
        (d/'router.config').write_text(ROUTER%('true' if i>=6 else 'false')); (d/'logger.config').write_text(LOGGER)
        for k,v in CLIENTS.items(): (d/'clients.config.d'/k).write_text(v)
        r=run('docker','run','-d','--name',f'r{i}','--network','i2plab','--ip',f'10.77.0.{10+i}','-e','JVM_XMX=384m','-e','IP_ADDR=127.0.0.1','-e','EXT_PORT=12345','-v',f'{d}:/i2p/.i2p',IMAGE)
        assert r.returncode==0,r.stderr
    infos={}
    end=time.time()+240
    while len(infos)<N and time.time()<end:
        time.sleep(5)
        for i in range(N):
            f=ROOT/f'r{i}'/'router.info'
            if i not in infos and f.exists() and f'10.77.0.{10+i}'.encode() in f.read_bytes(): infos[i]=1; say(f'r{i} has published an address')
    if len(infos)<N:
        say('routers without an address:',[i for i in range(N) if i not in infos])
        for i in range(N): print(run('docker','logs','--tail','15',f'r{i}').stdout)
        sys.exit(2)
    sp.run(['docker','stop','-t','60']+[f'r{i}' for i in range(N)],stdout=sp.DEVNULL)
    ris={i:(ROOT/f'r{i}'/'router.info').read_bytes() for i in range(N)}
    for i in range(N):
        for j in range(N):
            if i==j: continue
            b=ris[j]; n=int.from_bytes(b[385:387],'big'); h=base64.b64encode(hashlib.sha256(b[:387+n]).digest()).decode().replace('+','-').replace('/','~')
            q=ROOT/f'r{i}'/'netDb'/('r'+h[0]); q.mkdir(parents=True,exist_ok=True); (q/f'routerInfo-{h}.dat').write_bytes(b)
        shutil.rmtree(ROOT/f'r{i}'/'logs',ignore_errors=True)
    sp.run(['docker','start']+[f'r{i}' for i in range(N)],stdout=sp.DEVNULL)
    say('all routers restarted with each other in the netDb')
    for i in range(N):
        for _ in range(60):
            if page(i,'/tunnels') and run(*ns(i,'bash','-c','</dev/tcp/127.0.0.1/7656')).returncode==0: break
            time.sleep(3)
        else: say(f'r{i}: console or SAM did not come up'); print(run('docker','logs','--tail','40',f'r{i}').stdout)
    m=re.search(r'(\d+\.\d+\.\d+-\d+\S*)',re.sub('<[^>]+>',' ',page(0,'/logs')))
    say('router version:',m and m.group(1))
def page(i,p):
    return run(*ns(i,'curl','-s','-m','15','http://127.0.0.1:7657'+p)).stdout
def console(i):
    """names listed under 'Local Tunnels' in the sidebar, and client sections on /tunnels"""
    side=page(i,'/xhr1.jsp?requestURI=/tunnels'); m=re.search(r'id="?sb_localtunnels.*?</table>',side,re.S)
    a=re.findall(r'<a href="?tunnels#[^>]*>([^<]*)</a>',m.group(0)) if m else []
    t=page(i,'/tunnels'); b=re.sub('<[^>]+>','',t).count('for SAM UDP Client')
    return a.count('SAM UDP Client'), b
class Client:
    """one process next to router i; checked from outside"""
    def __init__(s,name,i,cmd,env={},user=None,key=None):
        s.name,s.i,s.t0,s.end=name,i,None,None; s.d=OUT/name; s.d.mkdir();
        if key: shutil.copy(key,s.d/"i2p.key")
        if user: sp.run(["chown","-R",user,s.d],check=True); cmd=["setpriv","--reuid",user,"--regid",user,"--clear-groups",*cmd]
        s.log=s.d/'out.txt'; s.state=None; s.hist=[]
        e=dict(os.environ,HOME=str(s.d),**env)
        s.p=sp.Popen(ns(i,'nice','-n','10','bash','-c','exec stdbuf -o0 "$@" > >(while IFS= read -r l; do printf "%(%H:%M:%S)T %s\n" -1 "$l"; done > out.txt) 2>&1','x',*cmd),cwd=s.d,env=e)
        say(f'{name}: started next to r{i}')
    def text(s): return s.log.read_text(errors='replace') if s.log.exists() else ''
    def ready(s): return 'SESSION STATUS RESULT=OK' in s.text()
    def sock(s):
        r=run(*ns(s.i,'ss','-Htnp','state','established','dst','127.0.0.1:7656')).stdout
        return sum(f'pid={x},' in r for x in s.pids())
    def pids(s):
        return [str(s.p.pid)]
    def check(s):
        if s.t0 is None:
            if not s.ready():
                if s.p.poll() is not None and s.end is None: s.end=time.time(); say(f'{s.name}: exited with {s.p.returncode} before it had a session')
                return
            s.t0=time.time(); say(f'{s.name}: session is up')
        rc=s.p.poll(); side,tun=console(s.i)
        st=dict(process='running' if rc is None else f'exit {rc}',control_socket=bool(s.sock()),sidebar=side,tunnels_page=tun)
        s.hist.append((round(time.time()-s.t0),st))
        if st!=s.state: say(f'{s.name}: +{time.time()-s.t0:5.0f}s',json.dumps(st)); s.state=st
def shot(i,name):
    run(*ns(i,'timeout','60','google-chrome','--headless=new','--no-sandbox','--disable-gpu',f'--user-data-dir=/tmp/chrome{i}','--window-size=1280,900','--virtual-time-budget=8000',f'--screenshot={OUT}/{name}.png','http://127.0.0.1:7657/tunnels'))
def main():
    up(); say('waiting 120 s for exploratory tunnels'); time.sleep(120)
    cs=[]
    def add(*a,**k): cs.append(Client(*a,**k)); return cs[-1]
    def wait(c,sec):
        end=time.time()+sec
        while time.time()<end and not c.ready() and c.p.poll() is None: time.sleep(1)
        return c.ready()
    def addr(c):
        m=re.search(r'My I2P address: (\S+)|RESULT ready (\S+)',c.text())
        if m: return m.group(1) or m.group(2)
        d=base64.b64decode((c.d/'i2p.key').read_text().strip().replace('-','+').replace('~','/')); d=d[:387+int.from_bytes(d[385:387],'big')]
        return base64.b32encode(hashlib.sha256(d).digest()).decode().lower().rstrip('=')+'.b32.i2p'
    for u in ('n1','n2','n3','n4'): sp.run(['useradd','-m',u],check=True)
    old=b'pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p'
    # the bootstrap address is compiled in: let a daemon create its identity, then point a copy of the same binary at it
    first=Client('neroshopd-fix-seed-first-start',2,[BIN/'neroshopd-fix','--network','i2p'],user='n1'); say('ready:',wait(first,330)); time.sleep(8)
    seed=addr(first); first.p.terminate(); first.p.wait(30); shutil.copy(first.d/'i2p.key','/tmp/seed.key'); time.sleep(20)
    raw=(BIN/'neroshopd-fix').read_bytes(); assert raw.count(old)==1 and len(seed)==len(old),(raw.count(old),seed)
    (BIN/'neroshopd-fix-lab').write_bytes(raw.replace(old,seed.encode())); os.chmod(BIN/'neroshopd-fix-lab',0o755); say('bootstrap node of this network:',seed)
    lab=[BIN/'neroshopd-fix-lab','--network','i2p']
    s0=add('neroshopd-fix-seed',2,lab,user='n1',key='/tmp/seed.key'); say('ready:',wait(s0,330)); time.sleep(20)
    add('neroshopd-fix-node',3,lab,user='n2'); add('neroshopd-main',0,[BIN/'neroshopd-main','--network','i2p'],user='n3')
    add('fix-issue-main-peer-offline',7,[BIN/'issue-main'],env={'PEER_B':old.decode()})
    t=time.time(); shots=[(60,'01min'),(480,'08min'),(HOLD,'end')]
    while time.time()-t<HOLD+240:
        for c in cs: c.check()
        while shots and time.time()-t>shots[0][0]:
            _,n=shots.pop(0)
            for i in (0,2,3): shot(i,f'r{i}-{n}')
        if time.time()-t>HOLD and not any(c.name=='neroshopd-fix-late-node' for c in cs): add('neroshopd-fix-late-node',4,lab,user='n4')
        if time.time()-t>HOLD+120: break
        time.sleep(10)
    print('\n==== summary')
    for c in cs:
        up_=[a for a,s in c.hist if s['sidebar']]; gone=[a for a,s in c.hist if not s['sidebar'] and up_ and a>up_[0]]
        say(f"{c.name}: process {'running' if c.p.poll() is None else 'exit '+str(c.p.returncode)}; last seen in sidebar +{up_[-1] if up_ else None}s; first missing +{gone[0] if gone else None}s; observed until +{c.hist[-1][0] if c.hist else None}s")
    for c in cs:
        if c.p.poll() is None: c.p.terminate()
    time.sleep(5)
    hide=lambda s: re.sub(r'[A-Za-z0-9~-]{400,}={0,2}',lambda m:m.group(0)[:12]+'...',s)
    for i in sorted({c.i for c in cs}):
        logs=''.join(p.read_text(errors='replace') for p in sorted((ROOT/f'r{i}'/'logs').glob('log-router-*.txt')))
        (OUT/f'r{i}-router.log').write_text(hide(logs))
        print(f"\n==== r{i} ({', '.join(c.name for c in cs if c.i==i)}) router log, SAM lines")
        print('\n'.join(l for l in hide(logs).splitlines() if re.search(r'PING|PONG|pong|New message received|Stopping handler|Failed to respond|socket closed|Shutting down SAM|I2P session destroyed',l))[-9000:])
    for c in cs:
        s=hide(c.text()); c.log.write_text(s); (c.d/'i2p.key').unlink(missing_ok=True); print(f'\n==== {c.name} output'); print(s[-6000:])
main()
