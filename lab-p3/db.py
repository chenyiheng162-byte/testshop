import sqlite3,sys
d=sqlite3.connect(sys.argv[1]); d.execute("CREATE TABLE IF NOT EXISTS hash_table(key TEXT, value TEXT, UNIQUE(key))")
d.execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content)"); d.commit()
