import ast, json, os, re, subprocess, tempfile
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"validate_bunker","verify_signed","RemoteSigner","clear_session","connect_remote"}
ns={"tor_endpoint":lambda:None,"os":os,"json":json,"re":re,"subprocess":subprocess,"SESSION_IDENTITY":{}}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names],type_ignores=[]),"test","exec"),ns)
uri="bunker://"+"a"*64+"?relay=wss%3A%2F%2Fexample.test&secret=token"
class MockRemote:
    pubkey="b"*64
    def close(self): self.closed=True
    @classmethod
    def from_bunker(cls,uri,auth_notice=None):
        assert ns["validate_bunker"](uri)==uri
        return cls()
ns["QRSigner"]=MockRemote
def activate(remote,notify=None):
    ns["clear_session"]()
    ns["SESSION_IDENTITY"].update(mode="3",npub=remote.pubkey,remote=remote)
ns["activate_qr"]=activate
remote=ns["connect_remote"](uri)
assert ns["SESSION_IDENTITY"]["npub"]=="b"*64
ns["clear_session"]()
assert remote.closed
try: ns["validate_bunker"]("bunker://"+"a"*64+"?relay=ws://example.test")
except ValueError: pass
else: raise AssertionError("insecure relay")
print("NIP-46 : bunker utilise le même client que QR, fermeture OK")
