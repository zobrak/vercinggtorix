import ast, json, os, subprocess,tempfile
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
names={"relay_list_urls","relay_list_default","relay_list_get","relay_list_set","relay_list_add","relay_list_remove","relay_list_reset","configure_user_section","publication_urls","torrent_directory","media_directory","configure_relay_menu","qr_relays"}
ns={"RELAY_LISTS":(("prives",""),("indexation",""),("diffusion",""),("recherche",""),("nip46","")),"Path":Path,"subprocess":subprocess,"DEFAULT_PUB_RELAYS":{"prives":[],"indexation":[],"diffusion":["wss://public.test"],"recherche":[]},"QR_DEFAULT_RELAYS":("wss://default.test",)}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
cfg={"identities":{"existing":{"encrypted":"secret"}},"default_identity":"2","active_identity":"existing"}
ns.update(publication_settings=lambda:cfg,save_publication_settings=lambda c:None)
with tempfile.TemporaryDirectory() as d:
    with patch("builtins.input",side_effect=["1",d,"2",d,"0"]):
        ns["configure_user_section"]("directories")
    assert ns["media_directory"](cfg)==Path(d) and ns["torrent_directory"](cfg)==Path(d)
with patch("builtins.input",side_effect=["1","http://192.0.2.42:8080","2","qbittorrent","0"]):
    ns["configure_user_section"]("qbit")
assert cfg["qbit_url"]=="http://192.0.2.42:8080" and cfg["qbit_user"]=="qbittorrent"
with patch("builtins.input",side_effect=["1","udp://tracker.test:80/announce","0"]):
    ns["configure_user_section"]("trackers")
assert cfg["trackers"]==["udp://tracker.test:80/announce"]
with patch("builtins.input",side_effect=["5","1","wss://extra.test","0","0"]):
    ns["configure_user_section"]("relays")
assert cfg["relays"]["nip46"]==["wss://default.test","wss://extra.test"]
assert cfg["identities"]["existing"]["encrypted"]=="secret" and cfg["active_identity"]=="existing"
print("Configuration : dossiers, qBittorrent, trackers, NIP-46 et conservation des identités OK")
