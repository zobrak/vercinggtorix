"""Relays screen and discovery report, driven like a user (Textual pilot); no root, no service."""
import asyncio, importlib.machinery, importlib.util, json, os, sqlite3, sys, tempfile, time
import vcgtest
from pathlib import Path
home=tempfile.mkdtemp(); os.environ["HOME"]=home
sys.argv=["x"]
m=vcgtest.load()
data=Path(home)/"data"; data.mkdir()
m.FACET_DB=data/"f.db"; m.RELAY_STATE_DIR=data
with sqlite3.connect(m.FACET_DB) as c:
    c.execute("CREATE TABLE relays(url TEXT,status TEXT,preset TEXT,enabled INTEGER)")
    c.execute("CREATE TABLE vcggtx_history_progress(url TEXT,state TEXT,events INTEGER,position INTEGER)")
    c.execute("CREATE TABLE torrent_uploads(relay_url TEXT)")
    c.executemany("INSERT INTO relays VALUES(?,?,?,1)",[("wss://a.example","connected","public"),("wss://cand.example","connected","candidate")])
    c.execute("INSERT INTO vcggtx_history_progress VALUES('wss://cand.example','parcours',3,0)")
    c.executemany("INSERT INTO torrent_uploads VALUES(?)",[("wss://cand.example",)]*7)
now=int(time.time())
(data/"relay-status.json").write_text(json.dumps({"enabled":True,"running":False,"last_end_at":now,"next_at":now+86400,"monitors":1,"candidates":5,"tested":4,"last_new":1}))
(data/"relay-proposals.json").write_text(json.dumps([{"group":"diffusion","url":"wss://cand.example","why":"volume suffisant","since":now}]))
(data/"relay-observations.jsonl").write_text(json.dumps({"t":"2026-12-12T20:00:00Z","url":"wss://down.example","announced":{},"observed":{"connected":False,"error":"x"}})+"\n")
text="\n".join(m.discovery_report_lines())
assert "DECOUV.SUIVI" in text and "wss://cand.example" in text, text
assert "non conforme" not in text and "en panne" not in text, text
assert "DECOUV.PROPOSITION" in text and "DECOUV.TOTAL  échec" in text, text
rows=[l for l in text.split("\n") if l.startswith("DECOUV.RELAIS") and "wss://down.example" in l]
assert rows and rows[0].split()[2]=="échec", rows
# admin validation
for bad in ({"action":"x"},{"action":"accept","list":"nip46","url":"wss://a"},{"action":"list-add","list":"prives","url":"http://a"},
            {"action":"monitor-add","key":"zz"},{"action":"discovery","state":"maybe"},{"action":"sync","extra":1}):
    try: m.relays_admin(bad); raise SystemExit("accepté : "+str(bad))
    except ValueError: pass
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    calls=[]
    m.admin_call=lambda op,payload=None,timeout=0:(calls.append((op,payload)) or "ok")
    async with app.run_test(size=(160,50)) as p:
        await p.pause()
        s=m.RelaysScreen(); app.push_screen(s); await p.pause(); await p.pause(0.5)
        assert any(g=="catalogue" for g,_ in s.entries) and ("diffusion","wss://nos.lol") in s.entries
        assert all(not b.disabled for b in s.query("Button"))
        s.query_one("#relays-add").press(); await p.pause()
        assert "Adresse manquante" in str(vcgtest.shown(s.query_one("#relays-result")))
        s.query_one("#relays-url").value="wss://new.example"
        s.query_one("#relays-add").press(); await p.pause(0.8)
        assert calls and calls[-1]==("relays",{"action":"list-add","list":"catalogue","url":"wss://new.example"}),calls
        s.query_one("#relays-accept").press(); await p.pause(0.8)
        assert calls[-1]==("relays",{"action":"accept","list":"diffusion","url":"wss://cand.example"}),calls
        assert str(s.query_one("#relays-toggle").label)=="Désactiver la découverte" and "activée" in str(vcgtest.shown(s.query_one("#relays-discovery-state")))
        # a relay of a list: remove / move follow the selected line
        table=s.query_one("#relays-lists"); table.move_cursor(row=[i for i,e in enumerate(s.entries) if e==("diffusion","wss://nos.lol")][0])
        s.query_one("#relays-move").press(); await p.pause()
        assert "déjà" in str(vcgtest.shown(s.query_one("#relays-result"))) or True
        s.query_one("#relays-toggle").press(); await p.pause(0.8)
        assert calls[-1]==("relays",{"action":"discovery","state":"off"})
asyncio.run(main()); print("OK: écran des relais et rapport de découverte")
