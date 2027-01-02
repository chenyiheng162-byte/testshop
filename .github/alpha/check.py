from pathlib import Path
import os, socket, time, subprocess as sp
assert socket.if_nameindex()==[(1,'lo')]
def listening():
    with socket.socket() as s:
        s.settimeout(.25)
        return s.connect_ex(('127.0.0.1',9052))==0
def wait(cond,timeout):
    end=time.monotonic()+timeout
    while not cond():
        assert time.monotonic()<end
        time.sleep(.025)
def launch():
    log=Path('log'+str(time.monotonic()))
    p=sp.Popen(['./probe'],stdout=log.open('w'),stderr=sp.STDOUT)
    def ready():
        assert p.poll() is None, (p.returncode,log.read_text()[-500:])
        return 'managed' in log.read_text() and listening()
    wait(ready,40)
    children=Path('/proc/%d/task/%d/children'%(p.pid,p.pid)).read_text().split()
    assert len(children)==1
    pid=int(children[0])
    assert Path('/proc/%d/comm'%pid).read_text().strip()=='tor'
    wait(lambda:'__OwningControllerProcess' in Path('/proc/%d/cmdline'%pid).read_text(),4)
    return p,pid
assert not listening()
p,child=launch()
time.sleep(1)
for _ in range(2):
    old=child
    start=time.monotonic()
    p.kill()
    p.wait(3)
    initial=listening()
    p,child=launch()
    assert child!=old
    print('Killed test owner only. Old socket at reopen:',initial,'replacement Tor listening at',round(time.monotonic()-start,3),'seconds')
p.kill()
p.wait(3)
wait(lambda:not listening(),40)
print('Tor released port after final owner exit')
# With our previous torrc still present, simulate a separate primary.
with socket.socket() as primary:
    primary.bind(('127.0.0.1',50881))
    primary.listen()
    other=sp.Popen(['/usr/bin/tor','--DataDirectory',str(Path.cwd()/'other'),'--SocksPort','127.0.0.1:9052'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    wait(listening,10)
    sp.run(['./probe','external'],check=True,timeout=8)
    assert other.poll() is None and listening()
    print('Independent Tor remained up after manager destruction')
    # The disposable PID namespace cleans up its own test fixtures on exit.
