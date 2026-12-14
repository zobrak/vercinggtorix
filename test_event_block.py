import ast,re
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
class LT:
    def __init__(self,*a,**k): self.value="";self.spans=[]
    def __len__(self): return len(self.value)
    def append(self,t,style=None): self.value+=t
    def stylize(self,style,start,end): self.spans.append((style,self.value[start:end]))
ns=dict(globals(),Text=LT,DESCRIPTION_LIMIT=262144)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ("STAT_REASON","SEVERAL_REASON") for t in n.targets)],type_ignores=[]),"<c>","exec"),ns)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {"clean","quarantine_block","quarantine_severity"}],type_ignores=[]),"<t>","exec"),ns)
block=ns["quarantine_block"]
r=block("Format\t: AC-3\r\nBit rate : 768 kb/s\r\n\r\nText #1\nID : 3","Caractère de contrôle interdit")
assert r.value.split("\n")==["Format  : AC-3","Bit rate : 768 kb/s","","Text #1","ID : 3"],r.value.split("\n")
assert "\\x0d" not in r.value and "\\x0a" not in r.value and r.spans==[]
d=block("ok"+chr(0x1b)+"[31m"+chr(0x9b)+"x"+chr(0x202e)+" fin\r\nsuite","Séquence de contrôle terminal")
assert "\n" in d.value and "\\x1b" in d.value and "\\x9b" in d.value and "\\u202e" in d.value,d.value
assert len(d.spans)==3,d.spans
m=block("Bulgare Ð\u0081Ñ\u0081\r\nligne","x")
assert "\\x81" in m.value and m.value.count("\n")==1
print("OK: line breaks and tabs shown as published, dangerous controls escaped and highlighted")
