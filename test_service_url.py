import ast
import vcgtest
import re
from pathlib import Path
tree = vcgtest.tree()
ns = {"re": re}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "service_url"], type_ignores=[]), "test", "exec"), ns)
url = ns["service_url"]
conf = "server:\n  host: {}\n  port: 9999\n"
assert url("server:\n  port: 9999\n", "9999") == "http://127.0.0.1:9999"
assert url(conf.format("127.0.0.1"), "9999") == "http://127.0.0.1:9999"
assert url(conf.format("192.0.2.42"), "8000") == "http://192.0.2.42:8000"
assert url(conf.format("0.0.0.0"), "9999") == "http://127.0.0.1:9999"
assert url(conf.format("::"), "9999") == "http://[::1]:9999"
assert url(conf.format("fd00::5"), "9999") == "http://[fd00::5]:9999"
print("Adresse du service lue dans la configuration OK")
