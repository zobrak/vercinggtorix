import ast
import vcgtest
from pathlib import Path
tree = vcgtest.tree()
ns = {}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("publication_keywords", "category_references")], type_ignores=[]), "<test>", "exec"), ns)
assert ns["publication_keywords"]("Linux, #logiciel libre, code source, Linux, , ##") == ["linux", "logiciel libre", "code source"]
assert ns["category_references"](4000,4000,"Linux") == ["tcat:software,linux","newznab:4000"]
assert ns["category_references"](2000,2050) == ["tcat:video,movie,bluray","newznab:2050"]
assert ns["category_references"](4000,4000) == ["tcat:software","newznab:4000"]
print("Catégories et mots-clés : OK")
