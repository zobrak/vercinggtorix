import ast,json
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
ns={"json":json}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="analysis_export"],type_ignores=[]),"<export>","exec"),ns)
original={"content":"abc\x1b]52;secret\x07\u202e\n<tag>\u200c","tags":[["file","a\nb"]]}
export=ns["analysis_export"](original)
assert json.loads(export)==original
assert all(ord(c)<128 and (ord(c)>=32 or c=="\n") for c in export)
assert "<" not in export and ">" not in export
assert r"\u200c" in export and r"\u001b" in export
print("OK: lossless ASCII JSON export with neutralized terminal controls and HTML delimiters")
