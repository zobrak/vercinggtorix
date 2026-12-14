"""Logging out of an unsaved provisional identity must first offer its backup."""
import ast
import vcgtest
from pathlib import Path
source=vcgtest.source()
tree=ast.parse(source)
node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="session_unsaved")
ns={"identity_registry":lambda cfg:cfg.get("identities",{})}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[node],type_ignores=[]),"<test>","exec"),ns)
unsaved=ns["session_unsaved"]
cfg={"identities":{"moi":{"encrypted":"ncryptsec1x","npub":"npub1saved"}}}
assert unsaved({"mode":"1","secret":"s","npub":"npub1other"},cfg)
assert not unsaved({"mode":"1","secret":"s","npub":"npub1saved"},cfg)
assert not unsaved({"mode":"3","npub":"npub1other"},cfg)
assert not unsaved({},cfg)
logout=source[source.index('    def logout(self) -> None:'):]
assert logout.index("session_unsaved(")<logout.index("self.begin_logout()")
assert "PublicationIdentityBackup(SESSION_IDENTITY" in logout[:1200]
print("OK: déconnexion d'une identité provisoire non sauvegardée — sauvegarde proposée d'abord")
