"""Regression: returning AwaitComplete from a callback triggers Textual ScreenError."""
import ast
import vcgtest
from pathlib import Path
from unittest.mock import Mock
tree=vcgtest.tree()
node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="dismiss_identity_result")
ns={}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[node],type_ignores=[]),"<test>","exec"),ns)
dismiss=ns["dismiss_identity_result"]
screen=Mock()
class Awaitable:
    def __await__(self):
        raise AssertionError("dismiss must not be awaited here")
screen.dismiss.return_value=Awaitable()
assert dismiss(screen,"3") is None
screen.dismiss.assert_called_once_with("3")
screen.reset_mock()
assert dismiss(screen,True,"1") is None
screen.dismiss.assert_called_once_with("1")
screen.reset_mock()
assert dismiss(screen,None) is None
screen.dismiss.assert_not_called()
for n in ast.walk(tree):
    if isinstance(n,ast.Lambda):
        assert not any(isinstance(c,ast.Attribute) and c.attr=="dismiss" for c in ast.walk(n.body))
    if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="call_from_thread":
        assert not any(isinstance(a,ast.Attribute) and a.attr=="dismiss" for a in n.args)
print("OK: QR, bunker, conservation, restauration — callback sans awaitable")
