"""Regression tests for the presentation of independent relay states."""
import ast
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
ns={"clean":lambda value:str(value)}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="maintenance_relay_labels"],type_ignores=[]),"<maintenance-display>","exec"),ns)
labels=ns["maintenance_relay_labels"]
assert labels("connected","parcours")==(("Connecté","green"),("En cours","cyan"))
assert labels("error","termine")==(("Erreur connexion","red"),("Terminé","green"))
assert labels("disconnected","attente")==(("Déconnecté","yellow"),("En attente","yellow"))
assert labels("unknown","unknown")==(("unknown","yellow"),("unknown","yellow"))
print("OK: distinct connection and history labels")
