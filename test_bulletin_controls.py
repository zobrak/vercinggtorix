"""Regression for Textual RLock shadowing and private tracebacks."""
import ast, threading
import vcgtest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
tree=vcgtest.tree()
screen=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="BulletinScreen")
assert not any(isinstance(n,ast.FunctionDef) and n.name=="lock" for n in screen.body)
assert not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="lock" for n in ast.walk(screen))
methods=[n for n in screen.body if isinstance(n,ast.FunctionDef) and n.name in ("set_bulletin_busy","pressed","start_generation","start_sending")]
for n in methods:n.decorator_list=[]
class Button:pass
class Input:pass
class Checkbox:pass
class SelectionList:pass
class TextArea:pass
from vercinggtorix_core import bulletin as bulletin_core
ns=dict(globals(),publication_settings=lambda:{"latin_only":True},**{k:getattr(bulletin_core,k) for k in bulletin_core.__all__})
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=methods,type_ignores=[]),"<controls>","exec"),ns)
widgets={k:Mock() for k in ("day","all","category","preview","pass","confirm","relays","send","latin","include","exclude")}
widgets["day"].value="2026-12-10"
widgets["category"].selected=[3000,4000]
fake=SimpleNamespace(lock=threading.RLock(),busy=False,ev=None,query=lambda _: [widgets["send"]],query_one=lambda k,*_:widgets[k.removeprefix("#bulletin-")],status=Mock(),generate_worker=Mock())
fake.set_bulletin_busy=lambda state:ns["set_bulletin_busy"](fake,state)
fake.start_generation=lambda *a:ns["start_generation"](fake,*a)
fake.start_sending=lambda *a:ns["start_sending"](fake,*a)
evt=SimpleNamespace(stop=Mock(),button=SimpleNamespace(id="bulletin-generate"))
ns["pressed"](fake,evt)
fake.generate_worker.assert_called_once_with("2026-12-10",(3000,4000),True,widgets["include"].value,widgets["exclude"].value)
assert fake.busy and widgets["category"].disabled
fake.set_bulletin_busy(False)
widgets["category"].selected=[]
ns["pressed"](fake,evt)
assert fake.generate_worker.call_count==1 and not fake.busy
# Error output must omit exception messages, which may contain secrets.
app=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="VercinggtorixApp")
handler=next(n for n in app.body if isinstance(n,ast.FunctionDef) and n.name=="_handle_exception")
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[handler],type_ignores=[]),"<trace>","exec"),ns)
ns["Text"]=str; fake_app=SimpleNamespace(panic=Mock())
try: raise ValueError("private secret XYZ")
except ValueError as exc: ns["_handle_exception"](fake_app,exc)
output=fake_app.panic.call_args.args[0]
assert "ValueError" in output and "private secret XYZ" not in output
print("OK: RLock, sélection multiple et diagnostics sans secrets")
# Date changed after generation: sending is explained and nothing is sent.
fake.busy=False
fake.ev=dict(tags=[["d","torrents-2026-12-10"]],content="x")
widgets["day"].value="2026-12-11"
fake.status.reset_mock()
ns["pressed"](fake,SimpleNamespace(stop=Mock(),button=SimpleNamespace(id="bulletin-send")))
msg=fake.status.call_args.args[0]
assert "2026-12-10" in msg and "2026-12-11" in msg and "remplace" in msg
print("OK: bulletin date guard")
