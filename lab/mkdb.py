import sqlite3,json,hashlib,os
d=os.path.expanduser('~/.config/neroshop/datastore'); os.makedirs(d,exist_ok=True); p=d+'/data.sqlite3'
c=sqlite3.connect(p); c.execute("PRAGMA journal_mode=WAL"); c.execute("DROP TABLE IF EXISTS mappings"); c.execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\")"); out={}
for n,off in [('shoes %d'%i,False) for i in range(1,6)]+[('boots 1',False),('boots 2',False),('boots 3',True)]:
    k=hashlib.sha3_256(n.encode()).hexdigest(); v={'metadata':'listing','id':n,'seller_id':'s','quantity':1,'price':1.0,'currency':'XMR','condition':'New','date':'2026-12-25T00:00:00Z','signature':'x','product':{'id':n,'name':n,'description':'d','category':'Clothing'}}
    out[k]={'name':n,'offline':off,'value':json.dumps(v)}; c.execute("INSERT INTO mappings VALUES(?,?,'listing')",(n,k))
c.commit(); json.dump(out,open('/tmp/listings.json','w'))
