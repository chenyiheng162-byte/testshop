"""Only run in a disposable PID/network namespace on the test runner."""
from pathlib import Path as P
import subprocess as sp
import os,sys,socket,time,ctypes,shutil,json,signal
import torlab
assert os.getpid()<20 and not sp.check_output(['ip','route']).strip() and socket.if_nameindex()==[(1,'lo')]
assert ctypes.CDLL(None).prctl(36,1,0,0,0)==0
src,dest=[P(a).resolve() for a in sys.argv[1:]]
facts={'cycles':[],'private':True}
def save():
    (dest/'metrics.json').write_text(json.dumps(facts,indent=2))
def phase(s):
    facts['step']=s
    save()
now=time.monotonic
def wait(f,timeout):
    begin=now()
    while True:
        v=f()
        if v:return v
        if now()-begin>timeout:raise TimeoutError
        time.sleep(.1)
def alive(pid):
    try:return (P('/proc')/str(pid)/'stat').read_text().split()[2]!='Z'
    except FileNotFoundError:return False
def process(name):
    procs=[]
    for path in P('/proc').glob('[0-9]*/comm'):
        try:
            pid=int(path.parent.name)
            if path.read_text().strip()==name and alive(pid):procs.append(pid)
        except FileNotFoundError:pass
    assert len(procs)<=1
    return procs[0] if procs else None
def listen(port,pid=None):
    return any(f':{port} ' in line and (pid is None or f'pid={pid},' in line) for line in sp.check_output(['ss','-Hltnp'],text=True).splitlines())
def socks(pid):
    if not listen(9052,pid):return False
    with socket.create_connection(('127.0.0.1',9052),3) as s:
        s.sendall(bytes([5,1,0]))
        return s.recv(2)==bytes([5,0])
def gui_connected(gui,d):
    lines=sp.check_output(['ss','-Htnp'],text=True).splitlines()
    return all(any('ESTAB' in l and ':50880 ' in l and f'pid={pid},' in l for l in lines) for pid in (gui.pid,d))
def my_tor(d):
    for path in P('/proc').glob('[0-9]*/cmdline'):
        try:
            cmd=path.read_bytes().split(b'\0')
            if b'__OwningControllerProcess' in cmd and cmd[cmd.index(b'__OwningControllerProcess')+1]==str(d).encode():
                pid=int(path.parent.name)
                assert 'tor'==(path.parent/'comm').read_text().strip()
                return pid
        except FileNotFoundError:pass
home=P('/home/alphatest')
bindir=home/'bin'
cfg=home/'.config/neroshop'
tor=cfg/'tor'
boot=tor/'data/tor.log'
def booted():
    return boot.exists() and 'Bootstrapped 100%' in boot.read_text(errors='ignore')
def app():
    return sp.Popen(['setpriv','--reuid','alphatest','--regid','alphatest','--clear-groups','./neroshop'],cwd=bindir,stdout=(home/'startup.log').open('ab'),stderr=sp.STDOUT,env=dict(HOME=str(home),USER='alphatest',XDG_RUNTIME_DIR=str(home/'run'),DISPLAY=':111',LIBGL_ALWAYS_SOFTWARE='1',PATH='/usr/bin:/bin',LANG='C.UTF-8'))
def stop_pair(gui,d):
    assert gui.poll() is None and process('neroshopd')==d
    assert os.path.samefile('/proc/%d/exe'%d,bindir/'neroshopd')
    gui.kill()
    os.kill(d,signal.SIGKILL)
    gui.wait(4)
    os.waitpid(d,0)
def run():
    phase('private relays')
    relays=torlab.launch()
    torlab.check()
    base=(torlab.root/'10.conf').read_text().split('DataDirectory')[0]
    assert 'TestingTorNetwork 1' in base and 'DirAuthority' in base
    phase('desktop setup')
    sp.run(['useradd','-m','alphatest'],check=True)
    bindir.mkdir()
    (home/'run').mkdir(mode=0o700)
    (tor/'data').mkdir(parents=True)
    (tor/'torrc').write_text(base+f"""DataDirectory {tor}/data
SocksPort 127.0.0.1:9052
Log notice file {boot}
HiddenServiceDir {tor}/hidden_service
HiddenServicePort 50881 127.0.0.1:50881
HiddenServiceDir {tor}/hidden_service_1
HiddenServicePort 50882 127.0.0.1:50882
""")
    for name in ['neroshop','neroshopd']:
        shutil.copyfile(src/name,bindir/name)
        (bindir/name).chmod(0o755)
    sp.run(['chown','-R','alphatest:alphatest',home],check=True)
    display=sp.Popen(['Xvfb',':111','-screen','0','1280x960x24','-ac','-nolisten','tcp'])
    time.sleep(1)
    old=None
    for i in range(4):
        phase(f'launch {i}')
        row={'n':i}
        facts['cycles'].append(row)
        began=now()
        if i:
            old=child
            stop_pair(gui,d)
        row['old_port_at_reopen']=listen(9052)
        gui=app()
        row['open_s']=round(now()-began,3)
        row['gui']=gui.pid
        row['old_tor_pid']=old
        row['ipc_time_wait']=sum(':50880 ' in x for x in sp.check_output(['ss','-Htan','state','time-wait'],text=True).splitlines())
        d=wait(lambda:process('neroshopd'),12)
        row['daemon']=d
        phase(f'watch child {i}')
        child=wait(lambda:my_tor(d),47)
        assert child!=old
        row['tor']=child
        wait(lambda:listen(9052,child),12)
        assert socks(child)
        row['socks_s']=round(now()-began,3)
        if old:
            assert not alive(old)
            row['previous_child_exited']=True
        phase(f'bootstrap {i}')
        wait(booted,110)
        row['bootstrap_s']=round(now()-began,3)
        row['progress']=[line.split('Bootstrapped ')[1].split('%')[0] for line in boot.read_text(errors='replace').splitlines() if 'Bootstrapped ' in line][-12:]
        assert row['progress'][-1]=='100' and len(row['progress'])>1
        phase(f'IPC {i}')
        wait(lambda:gui_connected(gui,d) and listen(50881,d),30)
        row['ready_s']=round(now()-began,3)
        assert socks(child) and alive(d) and gui.poll() is None
        assert (tor/'hidden_service/hostname').stat().st_size>50
        row['ipc_p2p_socks']=True
        save()
    phase('release owned Tor')
    stop_pair(gui,d)
    wait(lambda:not alive(child) and not listen(9052),36)
    phase('independently started Tor')
    (tor/'external.conf').write_text((tor/'torrc').read_text().replace(str(boot),str(tor/'other.log')))
    external=sp.Popen(['setpriv','--reuid','alphatest','--regid','alphatest','--clear-groups','/usr/bin/tor','-f',tor/'external.conf'],stdout=sp.DEVNULL,stderr=sp.STDOUT)
    wait(lambda:(tor/'other.log').exists() and 'Bootstrapped 100%' in (tor/'other.log').read_text() and socks(external.pid),100)
    facts['external_pid']=external.pid
    facts['external_socks_before']=True
    phase('reopen with independent Tor')
    began=now()
    gui=app()
    d=wait(lambda:process('neroshopd'),12)
    wait(lambda:gui_connected(gui,d),76)
    assert not my_tor(d) and socks(external.pid)
    facts['external_in_use']=True
    facts['external_ipc_s']=round(now()-began,3)
    facts['external_daemon']=d
    phase('forced quit with independent Tor')
    stop_pair(gui,d)
    assert socks(external.pid) and external.poll() is None
    facts['external_socks_after_forced_quit']=True
    phase('immediate reopening with independent Tor')
    gui=app()
    d=wait(lambda:process('neroshopd'),12)
    wait(lambda:gui_connected(gui,d),76)
    assert not my_tor(d) and socks(external.pid) and external.poll() is None
    facts['external_second_daemon']=d
    facts['external_socks_after_reopen']=True
    phase('let daemon exit on client loss')
    gui.kill()
    gui.wait(5)
    wait(lambda:not alive(d),90)
    facts['daemon_exited_after_gui_kill']=True
    time.sleep(4)
    assert external.poll() is None and socks(external.pid)
    facts['external_alive_after_exit']=True
    facts['external_pid_after']=external.pid
    phase('passed')
try:run()
except Exception as exc:
    facts['error']=type(exc).__name__
    if boot.exists():facts['progress']=[line.split('Bootstrapped ')[1].split('%')[0] for line in boot.read_text(errors='replace').splitlines() if 'Bootstrapped ' in line][-12:]
    facts['ports']={str(p):listen(p) for p in [9052,50880,50881,50882]}
    facts['gui_pid']=process('neroshop')
    facts['daemon_pid']=process('neroshopd')
    if (home/'startup.log').exists():
        facts['startup']=[s[:130] for s in (home/'startup.log').read_text(errors='ignore').splitlines() if 'error while loading shared' in s or 'QQmlApplicationEngine failed' in s or 'what():' in s or 'TorManager' in s][-10:]
    save()
    raise
