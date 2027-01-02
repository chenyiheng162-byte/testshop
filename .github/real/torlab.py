"""Disposable loopback-only Tor testing network. No public authorities or exits."""
import os, socket, subprocess as sp, time, pathlib, re, sys, tempfile
P=pathlib.Path
root=P('/tmp/tor-window')
def launch():
    assert not sp.check_output(['ip','route']).strip()
    assert socket.if_nameindex()==[(1,'lo')]
    root.mkdir()
    sp.run(['tor','--version'],check=True)
    conf=[]
    for i in range(10):
        path=root/str(i)
        path.mkdir(mode=0o700)
        lines=f"""DataDirectory {path}
Nickname local{i}
Address 127.0.0.1
SocksPort 0
ORPort {7000+i}
DirPort {7200+i}
ExitPolicy reject *:*
ContactInfo local-test
"""
        if i==0:
            keys=path/'keys'
            keys.mkdir(mode=0o700)
            sp.run(['tor-gencert','--create-identity-key','-m','1','--passphrase-fd','0'],input=b'lab\n',cwd=keys,check=True)
            cert=(keys/'authority_certificate').read_text()
            v3=re.search('fingerprint (.*)',cert)[1]
            lines+='AuthoritativeDirectory 1\nV3AuthoritativeDirectory 1\n'
        conf.append(lines)
    path=root/'0'
    sp.run(['tor','--list-fingerprint','--orport','7000','--datadirectory',path,'--nickname','local0','--address','127.0.0.1'],check=True)
    fp=(path/'fingerprint').read_text().split()[1]
    base=f"""TestingTorNetwork 1
DirAuthority local0 orport=7000 v3ident={v3} 127.0.0.1:7200 {fp}
AssumeReachable 1
EnforceDistinctSubnets 0
TestingDirAuthVoteHSDir *
TestingDirAuthVoteGuard *
TestingDirAuthVoteExit *
V3AuthVotingInterval 20
V3AuthVoteDelay 4
V3AuthDistDelay 4
TestingV3AuthInitialVotingInterval 20
TestingV3AuthInitialVoteDelay 4
TestingV3AuthInitialDistDelay 4
TestingV3AuthVotingStartOffset 0
TestingMinExitFlagThreshold 0
Log notice stdout
"""
    for j in [1,2,3]:
        (root/f'c{j}').mkdir(mode=0o700)
        conf.append(base[:0]+f"""DataDirectory {root}/c{j}
SocksPort 127.0.0.1:{9400+j}
HiddenServiceDir {root}/hs{j}
HiddenServicePort 50881 127.0.0.1:{50881+1000*j}
HiddenServicePort 50882 127.0.0.1:{50882+1000*j}
""")
    procs=[]
    for i,extra in enumerate(conf):
        rc=root/f'{i}.conf'
        rc.write_text(base+extra)
        procs.append(sp.Popen(['tor','-f',rc],stdout=(root/f'{i}.log').open('w'),stderr=sp.STDOUT))
    for n in range(160):
        for i,p in enumerate(procs):
            if p.poll() is not None:
                print((root/f'{i}.log').read_text()[-1200:])
                raise RuntimeError('node exited')
        if all('Bootstrapped 100%' in (root/f'{i}.log').read_text() for i in range(10,13)):
            print('Three Tor clients bootstrapped at',n,flush=True)
            break
        time.sleep(1)
    else:
        for i in [0,1,10]:print((root/f'{i}.log').read_text()[-1200:])
        raise RuntimeError('bootstrap timeout')
    return procs
def check():
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(('127.0.0.1',52881))
        server.listen(2)
        server.settimeout(8)
        for i in range(18):
            try:
                host=(root/'hs2/hostname').read_text().strip().encode()
                with socket.create_connection(('127.0.0.1',9403),8) as s:
                    s.sendall(bytes([5,1,0]))
                    assert s.recv(2)==bytes([5,0])
                    s.sendall(bytes([5,1,0,3,len(host)])+host+(50881).to_bytes(2,'big'))
                    if s.recv(10)[1]==0:
                        s.sendall(b'photo')
                        with server.accept()[0] as r:
                            assert r.recv(5)==b'photo'
                        print('Onion path OK',flush=True)
                        return
            except OSError: pass
            time.sleep(3)
    raise RuntimeError('no onion service')
if __name__=='__main__':
    launch()
    check()
