"""Extracts main.cpp and main2.cpp from the text of issue 330, unchanged except for peer B's address (argv[1] at run time)."""
import json,re,sys
body=json.load(sys.stdin)['body'].replace('\r','')
blocks=[b for b in re.findall(r'```cpp\n(.*?)```',body,re.S)]
assert len(blocks)==2 and '"uno"' in blocks[0] and '"dos"' in blocks[1]
a=blocks[0]; n=a.count('"pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p"'); assert n==1
a=a.replace('"pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p"','std::getenv("PEER_B")')
open(sys.argv[1]+'/main.cpp','w').write('#include <cstdlib>\n'+a); open(sys.argv[1]+'/main2.cpp','w').write(blocks[1])
