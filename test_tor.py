import ast,sys,types
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
ns={}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {"tor_socket","nostr_socket"}],type_ignores=[]),"test","exec"),ns)
ns["tor_endpoint"]=lambda:("127.0.0.1",9050)
class Sock:
    def __init__(self,reply): self.reply=bytearray(reply); self.sent=[]; self.closed=False
    def sendall(self,b): self.sent.append(b)
    def recv(self,n):
        b=bytes(self.reply[:min(n,1)]); del self.reply[:len(b)]; return b
    def close(self): self.closed=True
calls=[]
sys.modules["websocket"]=types.SimpleNamespace(create_connection=lambda *a,**kw:calls.append(kw))
def run(reply):
    sock=Sock(reply)
    with patch("socket.create_connection",return_value=sock) as connect:
        ns["nostr_socket"]("ws://relay.example:80")
        connect.assert_called_once_with(("127.0.0.1",9050),timeout=5)
    return sock
reply=b"\x05\x02\x01\x00\x05\x00\x00\x01"+b"\x00"*6
a=run(reply); b=run(reply)
assert a.sent[0]==b"\x05\x01\x02"
assert b"<torS0X>0" in a.sent[1] and a.sent[1]!=b.sent[1]
assert a.sent[2]==b"\x05\x01\x00\x03\x0drelay.example\x00\x50"
assert calls[0]["socket"] is a
sock=Sock(b"\x05\x00"); calls.clear()
with patch("socket.create_connection",return_value=sock):
    try: ns["nostr_socket"]("ws://relay.example")
    except ConnectionError: pass
    else: raise AssertionError("non-authenticated fallback")
assert sock.closed and not calls
with patch("socket.create_connection",side_effect=ConnectionRefusedError()):
    try: ns["nostr_socket"]("ws://relay.example")
    except ConnectionRefusedError: pass
    else: raise AssertionError("direct fallback")
assert not calls
print("SOCKS5 : authentification obligatoire, isolation aléatoire, DNS distant, aucun repli direct OK (simulé)")
