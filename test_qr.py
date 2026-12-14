import ast,json,os,re,sys,time,types
import vcgtest
from pathlib import Path
from urllib.parse import urlencode,urlsplit,parse_qs
tree=vcgtest.tree()
names={"qr_uri","qr_relays","QRSigner","verify_signed"}
ns={"os":os,"json":json,"re":re,"urlencode":urlencode,"sys":sys}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names],type_ignores=[]),"test","exec"),ns)
client="a"*64; peer="b"*64; user="c"*64
def cmd(*args,**kw):
    if args==("key","generate"):return "1"*64
    if args==("key","public"):return client
    assert args==("verify",)
    if json.loads(kw["data"]).get("sig")!="d"*128: raise ValueError("invalid signature")
    return ""
ns["provider_command"]=cmd
ns["provider_path"]=lambda:"nak"
def sign(executable,event,key,env,timeout):
    return dict(event,pubkey=client,id="e"*64,sig="d"*128)
ns["sign_with_prompt"]=sign
class Socket:
    def __init__(self):self.queue=[];self.closed=False;self.reqs=0;self.auth=False
    def settimeout(self,t):pass
    def close(self,timeout=1):self.closed=True
    def event(self,payload,sender=peer,sig="d"*128):
        self.queue.append(["EVENT",remote.sub,{"kind":24133,"tags":[["p",client]],"pubkey":sender,"content":json.dumps(payload),"sig":sig}])
    def send(self,raw):
        if self.closed: raise BrokenPipeError("stale socket")
        msg=json.loads(raw)
        if msg[0]=="REQ":
            self.reqs+=1
            if self.reqs==1:
                self.queue.append(["AUTH","challenge"])
                self.queue.append(["CLOSED",remote.sub,"auth-required: authenticate"])
            else:
                assert self.auth
                self.queue.append(["EOSE",remote.sub])
        elif msg[0]=="AUTH":
            assert msg[1]["kind"]==22242 and ["challenge","challenge"] in msg[1]["tags"]
            self.auth=True
            self.queue.append(["OK",msg[1]["id"],True,""])
        elif msg[0]=="EVENT":
            req=json.loads(msg[1]["content"])
            if req["method"]=="get_public_key": result=user
            elif req["method"]=="switch_relays": result=None
            elif req["method"]=="logout": result="ack"
            elif req["method"]=="connect": result="ack"
            else:
                result=json.dumps(dict(json.loads(req["params"][0]),pubkey=user,id="f"*64,sig="d"*128))
            self.event({"id":"wrong","result":result})
            self.event({"id":req["id"],"result":result},sender="9"*64)
            self.event({"id":req["id"],"result":result})
    def recv(self):
        if not self.queue: raise TimeoutError()
        return json.dumps(self.queue.pop(0))
sockets=[]
outage=False
def create(relay,**kwargs):
    if relay=="wss://unavailable.test" or outage: raise ConnectionRefusedError("refused")
    sock=Socket(); sockets.append(sock); return sock
sys.modules["websocket"]=types.SimpleNamespace(create_connection=create,WebSocketTimeoutException=TimeoutError,WebSocketException=OSError)
ns["nostr_socket"]=create
remote=ns["QRSigner"]("wss://unavailable.test wss://example.test")
remote.crypto=lambda op,p,data:data
def ready(uri):
    parsed=urlsplit(uri);q=parse_qs(parsed.query)
    assert parsed.scheme=="nostrconnect" and parsed.netloc==client
    assert q["perms"]==["sign_event:2003,sign_event:5"]
    assert q["relay"]==["wss://example.test"]
    sock=sockets[-1]
    assert sock.reqs==2 and sock.auth and remote.diagnostics
    sock.event({"id":"pair","result":"bad"})
    sock.event({"id":"pair","result":q["secret"][0]},sig="bad")
    sock.event({"id":"pair","result":q["secret"][0]})
remote.pair(ready)
assert remote.pubkey==user and remote.peer==peer and not remote.token
assert sockets[0].closed and not remote.connections
key=remote.secret_key
outage=True
try: remote.sign({"kind":5,"content":"","tags":[],"created_at":1})
except RuntimeError as exc: assert "Session Amber conservée" in str(exc)
else: raise AssertionError("outage incorrectly succeeded")
assert remote.secret_key==key and remote.paired and not remote.cancel.is_set()
outage=False
assert remote.sign({"kind":5,"content":"","tags":[],"created_at":1})["pubkey"]==user
assert len(sockets)==2 and sockets[-1].closed and remote.secret_key==key
assert remote.close()=="ack";assert all(sock.closed for sock in sockets) and not remote.secret_key
assert parse_qs(urlsplit(ns["qr_uri"](client,["wss://a.test","wss://b.test"],"token")).query)["relay"]==["wss://a.test","wss://b.test"]
print("QR simulé : NIP-42, relais indisponible, token, signatures, corrélation, identité distincte, fermeture OK")
