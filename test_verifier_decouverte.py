"""verifier-decouverte.py against fake local relays (direct mode « off » only for the test)."""
import base64, hashlib, json, os, socket, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path
here = Path(__file__).parent
MON = "9" * 64
now = int(time.time())

def frame(text):
    data = text.encode(); n = len(data)
    head = b"\x81" + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
    return head + data

def read_frame(conn):
    h = conn.recv(2)
    if len(h) < 2: return None
    op, n = h[0] & 15, h[1] & 127
    if op == 8: return None
    if n == 126: n = struct.unpack(">H", conn.recv(2))[0]
    elif n == 127: n = struct.unpack(">Q", conn.recv(8))[0]
    mask = conn.recv(4); buf = b""
    while len(buf) < n: buf += conn.recv(n - len(buf))
    return bytes(b ^ mask[i % 4] for i, b in enumerate(buf)).decode()

def relay(handler):
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(20)
    def loop():
        while True:
            try: conn, _ = srv.accept()
            except OSError: return
            def serve(conn=conn):
                try:
                    req = b""
                    while b"\r\n\r\n" not in req: req += conn.recv(4096)
                    key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
                    acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
                    conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
                    while True:
                        msg = read_frame(conn)
                        if msg is None: break
                        m = json.loads(msg)
                        if m[0] == "REQ":
                            for ev in handler(m[2]): conn.sendall(frame(json.dumps(["EVENT", m[1], ev])))
                            conn.sendall(frame(json.dumps(["EOSE", m[1]])))
                except Exception: pass
                finally: conn.close()
            threading.Thread(target=serve, daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return srv, srv.getsockname()[1]

srvB, pb = relay(lambda f: [{"kind": 2003, "id": "a" * 64, "pubkey": "b" * 64, "tags": [], "content": "", "created_at": now}] if 2003 in f.get("kinds", []) else [])
srvC, pc = relay(lambda f: [])
dead = socket.socket(); dead.bind(("127.0.0.1", 0)); pd = dead.getsockname()[1]; dead.close()
state = {}
def handler_a(f):
    k = f.get("kinds", [])
    if 10002 in k: return [{"kind": 10002, "pubkey": MON, "created_at": now, "tags": [["r", f"ws://127.0.0.1:{pb}", "write"], ["r", f"ws://127.0.0.1:{pc}"], ["r", "ws://127.0.0.1:9", "read"]]}]
    if 10166 in k: return [{"kind": 10166, "pubkey": MON, "created_at": now, "tags": [["frequency", "600"]]}]
    if 30166 in k and "#n" in f:
        return [{"kind": 30166, "pubkey": MON, "created_at": now - 10, "tags": [["d", "ws://abcdefghijklmnop.onion"], ["n", "tor"]]}] if f["#n"] == ["tor"] else []
    if 30166 in k:
        evs = [{"kind": 30166, "pubkey": MON, "created_at": now - 100, "tags": [["d", f"ws://127.0.0.1:{pb}"]]},
               {"kind": 30166, "pubkey": MON, "created_at": now - 100, "tags": [["d", f"ws://127.0.0.1:{pc}"]]},
               {"kind": 30166, "pubkey": MON, "created_at": now - 5000, "tags": [["d", f"ws://127.0.0.1:{pd}"]]},
               {"kind": 30166, "pubkey": MON, "created_at": now - 100, "tags": [["d", f"ws://127.0.0.1:{state['pa']}"]]}]
        return [e for e in evs if "since" not in f or e["created_at"] >= f["since"]]
    return []
srvA, pa = relay(handler_a); state["pa"] = pa
tmp = Path(tempfile.mkdtemp())
(tmp / "config.yaml").write_text(f'relays:\n    - url: "ws://127.0.0.1:{pa}"\n')
(tmp / "proxy").write_text("off\n")
out = subprocess.run([sys.executable, str(here / "verifier-decouverte.py"), "--proxy-file", str(tmp / "proxy"), "--config", str(tmp / "config.yaml"), "--echantillon", "5", MON],
                     capture_output=True, text=True, timeout=240)
print(out.stdout[-2500:], out.stderr[-500:])
o = out.stdout
assert out.returncode == 0, out.stderr
assert "2 relais d'écriture" in o, o                       # write marker honoured, 'read' ignored
assert "fréquence annoncée (10166) : 600 s" in o
assert "sans since :     4  avec since :     3" in o       # since filters the old report
assert "Adresses absentes de nos listes : 3 sur 4" in o    # our own relay is known
assert "non conforme" not in o, o
assert "Testés 3 : OK 1 · sans NIP-35 1 · échec 1" in o, o
import importlib.util
spec = importlib.util.spec_from_file_location("vd", str(here / "verifier-decouverte.py")); vd = importlib.util.module_from_spec(spec); spec.loader.exec_module(vd)
evs, st = vd.reports(f"ws://127.0.0.1:{pa}", None, [MON], extra={"#n": ["tor"]})
assert st == "ok" and len(evs) == 1 and vd.tag_value(evs[0], "n") == "tor", (evs, st)   # the `#n` filter is sent
evs, st = vd.reports(f"ws://127.0.0.1:{pa}", None, [MON], extra={"#n": ["i2p"]})
assert evs == []
# no proxy file : stop, never direct
bad = subprocess.run([sys.executable, str(here / "verifier-decouverte.py"), "--proxy-file", str(tmp / "absent"), "--config", str(tmp / "config.yaml")], capture_output=True, text=True)
assert bad.returncode != 0 and "Réglage Tor absent" in (bad.stderr + bad.stdout)
print("OK: vérification de la découverte (relais factices, aucune écriture)")
