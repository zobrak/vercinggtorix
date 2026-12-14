import ast
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
calls=[]
def matrix(uri,compact=False):
    calls.append(compact)
    n=65 if compact else 73
    return [[False]*n for _ in range(n)]
ns={"qr_matrix":matrix}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="qr_fit"],type_ignores=[]),"test","exec"),ns)
fit=ns["qr_fit"]
assert len(fit("uri",73,37))==73 and calls==[False]
calls.clear()
assert len(fit("uri",73,33))==65 and calls==[False,True]
assert fit("uri",64,40) is None
assert fit("uri",80,32) is None
print("QR : dimensions, repli compact et refus de troncature OK (simulé)")
