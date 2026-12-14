"""Button conventions (0.33.5): roles by colour. Static audit of the interface source."""
import ast, re
import vcgtest
from pathlib import Path
src=vcgtest.source()
tree=ast.parse(src)
problems=[]
DESTRUCTIVE=re.compile(r"supprim|bann|retir|efface|vider|réinitialis|refus|annul|rejet|exclu|déconnect|oubli|quitter|abandon",re.I)
for cls in [n for n in tree.body if isinstance(n,ast.ClassDef)]:
    primary=[]
    for node in ast.walk(cls):
        if isinstance(node,ast.Call) and getattr(node.func,"id","")=="Button":
            variant=next((k.value.value for k in node.keywords if k.arg=="variant" and isinstance(k.value,ast.Constant)),"default")
            label=node.args[0].value if node.args and isinstance(node.args[0],ast.Constant) else ""
            if variant=="primary": primary.append(label)
            if variant=="error" and label and not DESTRUCTIVE.search(label): problems.append((cls.name,label,"error sur une action non destructive"))
            if variant not in ("default","primary","error"): problems.append((cls.name,label,variant))
    if len(primary)>1: problems.append((cls.name,primary,"plus d'un bouton principal"))
assert not problems, problems
print("boutons : ok")
