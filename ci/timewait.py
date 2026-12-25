# LAB: does a plain bind() to 0.0.0.0:PORT fail while an old accepted connection on 127.0.0.1:PORT is in TIME_WAIT?
import socket,platform
def probe(port,addr,reuse):
    s=socket.socket(); 
    if reuse: s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    try: s.bind((addr,port)); return 'ok'
    except OSError as e: return e.strerror
    finally: s.close()
l=socket.socket(); l.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); l.bind(('127.0.0.1',0)); l.listen(); p=l.getsockname()[1]
c=socket.create_connection(('127.0.0.1',p)); a,_=l.accept()
print(platform.system(),'while another node is listening: main',probe(p,'0.0.0.0',0),'| patched',probe(p,'127.0.0.1',1))
a.close(); c.recv(1); c.close(); l.close()
print(platform.system(),'just after it exited:            main',probe(p,'0.0.0.0',0),'| patched',probe(p,'127.0.0.1',1))
