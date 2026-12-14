"""--add-relay: adds to a list of the interface, keeps defaults of the other lists, refuses unknown lists and bad addresses."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
tui=str(Path(__file__).with_name("vercinggtorix"))
home=tempfile.mkdtemp()
def run(*a):
    return subprocess.run([sys.executable,tui,"--add-relay",*a],env={**os.environ,"HOME":home},capture_output=True,text=True)
r=run("prives","wss://x.example.com"); assert r.returncode==0,r.stderr
cfg=json.loads(Path(home,".config/vercinggtorix/publication.json").read_text())
assert "wss://x.example.com" in cfg["relays"]["prives"] and "wss://auth.nostr1.com" in cfg["relays"]["prives"]
assert cfg["relays"]["diffusion"]                      # other lists keep their defaults
assert run("prives","wss://x.example.com").returncode==0
cfg=json.loads(Path(home,".config/vercinggtorix/publication.json").read_text())   # relu : pas de copie périmée
assert cfg["relays"]["prives"].count("wss://x.example.com")==1
assert run("inconnue","wss://y.example.com").returncode==1   # no such list
assert run("recherche","wss://y.example.com").returncode==0 and "wss://y.example.com" in json.loads(Path(home,".config/vercinggtorix/publication.json").read_text())["relays"]["recherche"]
assert run("diffusion","https://y.example.com").returncode==1 # not a relay address
assert run("diffusion","wss://u:p@y.example.com").returncode==1
print("OK: --add-relay")
