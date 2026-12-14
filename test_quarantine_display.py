import ast,re
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
class LiteralText:
    def __init__(self,value): self.value=value;self.spans=[]
    def stylize(self,style,start,end): self.spans.append((style,self.value[start:end]))
ns=dict(globals(),Text=LiteralText)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ("STAT_REASON","SEVERAL_REASON") for t in n.targets)],type_ignores=[]),"<quarantine-display-consts>","exec"),ns)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {"clean","quarantine_evidence","security_explanation","quarantine_severity"}],type_ignores=[]),"<quarantine-display>","exec"),ns)
evidence=ns["quarantine_evidence"]
data=evidence("example\x1b]52;c;secret\x07\u202e[bold]","Séquence de contrôle terminal")
assert all(ord(c)>=32 for c in data.value)
assert r"\x1b" in data.value and r"\u202e" in data.value
assert ("bold red",r"\x1b") in data.spans
data=evidence("file\nother\tname","Séparateur de ligne dans un champ structuré")
assert ("bold yellow",r"\x0a") in data.spans and ("bold yellow",r"\x09") in data.spans
assert "Pas une preuve" in ns["security_explanation"]("Séparateur de ligne dans un champ structuré",data.value)
print("OK: terminal controls neutralized; exact escaped newline/tab highlighted")
