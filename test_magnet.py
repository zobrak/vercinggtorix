"""0.29.10: the magnet link shown, copied or sent is rebuilt from validated
values; tracker rules identical to the service (TestBuildMagnetURI, TestContentMagnet)."""
import ast,ipaddress,re,urllib.parse
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
funcs={"valid_tracker","tracker_host","tracker_hostile","tracker_disguised","tracker_internal","magnet_ok","content_magnet","build_magnet"}
consts={"LOCAL_NETWORKS","LOCAL_NAME_SUFFIXES","TRACKER_INJECTION","TRACKER_ACTIVE","MAGNET_LINK","MAGNET_PARAMS","INFO_HASH"}
body=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in funcs) or (isinstance(n,ast.Assign) and getattr(n.targets[0],"id","") in consts)]
ns=dict(globals())
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=body,type_ignores=[]),"<magnet>","exec"),ns)
valid,hostile,internal=ns["valid_tracker"],ns["tracker_hostile"],ns["tracker_internal"]
HASH="abc123def456789012345678901234567890abcd"
OTHER="e5915c1d140bf7aa40b721e368dc00689108b1ba"
# Valid: BEP 3 (http, https), BEP 15 (udp), WebTorrent (ws, wss), Tor and I2P hosts, a query with "&".
for good in ("udp://t.example.org:80/announce","http://t.example.org/announce?passkey=abc&x=1","https://t.example.org/announce",
             "ws://t.example.org:8000","wss://t.example.org","http://tracker2.postman.i2p/announce.php",
             "http://expyuzz4wqqyqhjn2xw5d2cyv3k4tbq7wkfb7z5h2s6vqk3lqd5mxyd.onion/announce","udp://[2001:db8::1]:6969/announce","udp://203.0.113.7:6969/announce","http://1.example.org./announce"):
    assert valid(good) and not hostile(good) and not internal(good),good
# Malicious patterns: refused announcement.
for bad in ("udp://t.example.org:80/announce&xt=urn:btih:"+OTHER,"http://t.example.org/a?x=1&ws=http://evil.example/","udp://t.example.org/a#tr=udp://evil.example",
            "javascript:alert(1)","data:text/html,x","file:///etc/passwd","magnet:?xt=urn:btih:"+OTHER,"http://2130706433/announce","http://0x7f.0x0.0x0.0x1/a","http://0177.0.0.1/announce","http://127.1/announce","http://0x7f.1/announce","http://127.1./announce","udp://t.example.org/a\nx"):
    assert hostile(bad) and not valid(bad),bad
# Local destination: rejected in N2 by the service, special-use local names included.
for local in ("http://nas.local/announce","https://box.home.arpa/a","http://svc.internal:81/announce","http://[fd00::1]/a","http://[::ffff:10.0.0.1]/a","http://0.0.0.0/a","http://127.0.0.1:8080/announce","http://192.168.1.1/announce","http://169.254.169.254/latest","http://localhost/announce","http://[::1]/announce","udp://10.0.0.5:6969","http://localhost.:9999/announce","http://192.168.1.1./cgi-bin/reboot","http://routeur/cgi-bin/reboot"):
    assert internal(local) and not hostile(local),local
# NIP-35 imposes no format: served as given, the client deals with it.
for asis in ("gopher://old.example/announce","htp://t.example.org/announce","t.example.org:1337","http://user:pass@t.example.org/announce","http://t.example.org/annonce é"):
    assert valid(asis) and not hostile(asis) and not internal(asis),asis
assert not valid("")
link=ns["build_magnet"](HASH,"A&xt=urn:btih:"+OTHER+" #x\n",5,["udp://t.example.org:80/announce","udp://t.example.org:80/announce&xt=urn:btih:"+OTHER,"file:///etc/passwd","http://192.168.1.1/announce","ws://t.example.org/announce","t.example.org:1337"])
query=urllib.parse.parse_qs(link[len("magnet:?"):])
assert link.startswith("magnet:?xt=urn:btih:"+HASH+"&") and query["xt"]==["urn:btih:"+HASH] and "ws" not in query,link
assert query["tr"]==["udp://t.example.org:80/announce","http://192.168.1.1/announce","ws://t.example.org/announce","t.example.org:1337"],query["tr"]
assert not any(c in link for c in " \n\r\t#") and ns["magnet_ok"](link)
assert ns["build_magnet"]("zz","x",0,[])=="" and not ns["magnet_ok"](link+"\nrm -rf ~") and not ns["magnet_ok"](link+"&ws=http://evil.example/")
assert ns["build_magnet"](HASH,"x",0,["file:///etc/passwd"])=="magnet:?xt=urn:btih:"+HASH+"&dn=x"
print("OK: tracker rules and rebuilt magnet link")

# Disguised and schemeless forms, same rule as the engine (TestTrackerLocalForms).
for value in ("udp://127.1:6969/announce", "http://0x7f.1/announce", "http://0177.0.0.1/announce", "http://10.1/a", "127.0.0.1:6969", "localhost:6969/announce", "192.168.1.2:80"):
    assert internal(value), value
for value in ("udp://tracker.example.org:80", "tracker.example.org:6969", "http://8.8.8.8/announce", "http://0x8.0x8.0x8.0x8/announce"):
    assert not internal(value), value
