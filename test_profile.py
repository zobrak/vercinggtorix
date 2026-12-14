import ast,json,re,sys,types
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
ns=dict(json=json,re=re)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="lookup_profile_name"],type_ignores=[]),"test","exec"),ns)
pub="a"*64
def event(name,time,author=pub):
    return ["EVENT","profile",{"kind":0,"pubkey":author,"created_at":time,"id":"b"*64,"content":json.dumps({"display_name":name})}]
class Socket:
    def __init__(self,events): self.events=iter(events+[["EOSE","profile"]])
    def settimeout(self,t): pass
    def send(self,s): assert json.loads(s)[2]["authors"]==[pub]
    def recv(self): return json.dumps(next(self.events))
    def close(self,timeout=1): pass
sys.modules["websocket"]=types.SimpleNamespace(WebSocketTimeoutException=TimeoutError)
ns.update(DEFAULT_PUB_RELAYS={"indexation":[]},publication_settings=lambda:{"relays":{"indexation":["wss://one","wss://two"]}},nostr_socket=lambda relay,timeout:Socket([event("Ancien",1)] if relay.endswith("one") else [event("Faux",4,"c"*64),event("Profil\nrécent",2)]),verify_signed=lambda ev,signed,author:None)
assert ns["lookup_profile_name"](pub)=="Profilrécent"
assert ns["lookup_profile_name"]("invalid")==""
print("Profil : auteur, date, sélection, nettoyage et abonnement kind 0 OK (simulé)")
