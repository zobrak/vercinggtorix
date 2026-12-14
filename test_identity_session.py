import ast, os, sys, json, tempfile, subprocess
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
names={"relay_list_urls","relay_list_default","relay_list_get","relay_list_set","relay_list_add","relay_list_remove","relay_list_reset","configure_publication","sign_with_prompt","identity_registry","configure_relay_menu","publication_urls","clear_session"}
ns={"RELAY_LISTS":(("prives",""),("indexation",""),("diffusion",""),("recherche",""),("nip46","")),"os":os,"sys":sys,"json":json,"subprocess":subprocess,"SESSION_IDENTITY":{},"DEFAULT_PUB_RELAYS":{"prives":[],"indexation":[],"diffusion":["wss://example.test"]}}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
cfg={"identities":{"existing":{"encrypted":"x"}},"active_identity":"existing","default_identity":"2"}
ns.update(publication_settings=lambda:cfg,save_publication_settings=lambda c:None)
with patch("builtins.input",side_effect=["1","0"]):
    assert ns["configure_publication"]() is False
assert cfg["default_identity"]=="1" and "active_identity" not in cfg and cfg["identities"]
with patch("builtins.input",side_effect=["3","1","wss://other.test","2","1","1","0","0"]):
    ns["configure_relay_menu"](cfg)
assert cfg["relays"]["diffusion"]==["wss://other.test"]
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"mock-nak"
    p.write_text("""#!/usr/bin/env python3
import json,sys,os,termios
assert sys.argv[1:]==['--prompt-sec','event']
assert 'NOSTR_SECRET_KEY' not in os.environ
with open('/dev/tty','r+b',buffering=0) as tty:
    old=termios.tcgetattr(tty)
    new=termios.tcgetattr(tty)
    new[0] &= ~(termios.ICRNL | termios.INLCR | termios.IGNCR)
    new[3] &= ~(termios.ECHO | termios.ICANON)
    termios.tcsetattr(tty,termios.TCSANOW,new)
    tty.write(b'Secret: ')
    key=bytearray()
    while True:
        ch=tty.read(1)
        if ch==bytes([13]): break
        key.extend(ch)
    termios.tcsetattr(tty,termios.TCSANOW,old)
assert key==b'private-test' 
event=json.load(sys.stdin)
print(json.dumps(event))
""")
    p.chmod(0o700)
    assert ns["sign_with_prompt"](str(p),{"kind":2003},"private-test",{},5)=={"kind":2003}
print("Session, menus et invite sécurisée simulée : OK")
