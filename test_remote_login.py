import ast
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
import types
ns={"SESSION_IDENTITY":{},"identity_core":types.SimpleNamespace(REMOTE_EPHEMERAL_CHOICE=False)}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="configure_remote_login"],type_ignores=[]),"test","exec"),ns)
calls=[]
def connect(*args,**kw):
    calls.append("connect"); ns["SESSION_IDENTITY"]["npub"]="public"; return True
ns.update(connect_remote=connect,qr_cli=connect,publication_settings=lambda:{},save_remote_session=lambda:calls.append("save"),clear_session=lambda:calls.append("clear"))
for choice in ("5","6"):
    calls.clear()
    with patch("builtins.input",return_value="2"), patch("getpass.getpass",side_effect=["bunker"] if choice=="5" else []):
        assert ns["configure_remote_login"](choice) is False
    assert calls==["connect","save","clear"]
    calls.clear()
    with patch("builtins.input",return_value="1"),patch("getpass.getpass",return_value="bunker"):
        assert ns["configure_remote_login"](choice) is True
    assert calls==["connect"]
    calls.clear()
    with patch("builtins.input",return_value="0"):
        assert ns["configure_remote_login"](choice) is False
    assert not calls
print("Connexion QR/bunker : choix préalable, persistance sans ouverture, éphémère avec ouverture OK")
