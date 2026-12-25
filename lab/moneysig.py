"""Test keys for listings: a stagenet address and its message signature (the format of monero wallet2::sign, "SigV2").
Only for throwaway keys: not constant time."""
import os
M=(1<<64)-1
RC=[1,0x8082,0x800000000000808A,0x8000000080008000,0x808B,0x80000001,0x8000000080008081,0x8000000000008009,0x8A,0x88,0x80008009,0x8000000A,0x8000808B,0x800000000000008B,0x8000000000008089,0x8000000000008003,0x8000000000008002,0x8000000000000080,0x800A,0x800000008000000A,0x8000000080008081,0x8000000000008080,0x80000001,0x8000000080008008]
rol=lambda x,n:((x<<n)|(x>>(64-n)))&M if n else x
def f(A):
    for rc in RC:
        C=[A[x]^A[x+5]^A[x+10]^A[x+15]^A[x+20] for x in range(5)]
        for x in range(5):
            d=C[x-1]^rol(C[(x+1)%5],1)
            for y in range(0,25,5): A[x+y]^=d
        x,y,t=1,0,A[1]
        for i in range(24):
            x,y=y,(2*x+3*y)%5; t,A[x+5*y]=A[x+5*y],rol(t,(i+1)*(i+2)//2%64)
        for y in range(0,25,5):
            r=A[y:y+5]
            for x in range(5): A[x+y]=r[x]^(~r[(x+1)%5]&M&r[(x+2)%5])
        A[0]^=rc
def keccak(m):
    m=bytearray(m); n=136-len(m)%136; m+=b'\1'+bytes(n-1) if n>1 else b'\1'; m[-1]|=0x80; A=[0]*25
    for o in range(0,len(m),136):
        for i in range(17): A[i]^=int.from_bytes(m[o+8*i:o+8*i+8],'little')
        f(A)
    return b''.join(a.to_bytes(8,'little') for a in A[:4])
P=2**255-19; L=2**252+27742317777372353535851937790883648493; D=-121665*pow(121666,-1,P)%P
def add(p,q):
    a=(p[1]-p[0])*(q[1]-q[0])%P; b=(p[1]+p[0])*(q[1]+q[0])%P; c=2*p[3]*q[3]*D%P; d=2*p[2]*q[2]%P; e,f_,g,h=b-a,d-c,d+c,b+a
    return e*f_%P,g*h%P,f_*g%P,e*h%P
def mul(s,p):
    r=(0,1,1,0)
    while s:
        if s&1: r=add(r,p)
        p=add(p,p); s>>=1
    return r
def enc(p): z=pow(p[2],-1,P); x,y=p[0]*z%P,p[1]*z%P; return (y|((x&1)<<255)).to_bytes(32,'little')
By=4*pow(5,-1,P)%P; x2=(By*By-1)*pow(D*By*By+1,-1,P)%P; Bx=pow(x2,(P+3)//8,P)
if (Bx*Bx-x2)%P: Bx=Bx*pow(2,(P-1)//4,P)%P
if Bx&1: Bx=P-Bx
G=(Bx,By,1,Bx*By%P)
Hs=lambda b:int.from_bytes(keccak(b),'little')%L
A58='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'; SZ=[0,2,3,5,6,7,9,10,11]
def b58(b):
    o=''
    for i in range(0,len(b),8):
        c=b[i:i+8]; n=int.from_bytes(c,'big'); s=''
        for _ in range(SZ[len(c)]): n,r=divmod(n,58); s=A58[r]+s
        o+=s
    return o
class Key:
    def __init__(s,seed=None):
        s.a=int.from_bytes(seed or os.urandom(32),'little')%L; v=Hs(s.a.to_bytes(32,'little')); s.S,s.V=enc(mul(s.a,G)),enc(mul(v,G))
        b=bytes([24])+s.S+s.V; s.address=b58(b+keccak(b)[:4]) # 24 = stagenet
    def sign(s,text):
        d=text.encode(); assert len(d)<128; h=keccak(b'MoneroMessageSignature\0'+s.S+s.V+b'\0'+bytes([len(d)])+d); k=int.from_bytes(os.urandom(64),'little')%L
        c=Hs(h+s.S+enc(mul(k,G))); return 'SigV2'+b58(c.to_bytes(32,'little')+((k-c*s.a)%L).to_bytes(32,'little'))
assert keccak(b'').hex()=='c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470'
assert enc(G).hex()=='58'+'66'*31
if __name__=='__main__': k=Key(); print(k.address,len(k.address),k.sign('x'),len(k.sign('x')))
