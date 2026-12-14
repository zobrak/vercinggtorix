import vcgtest
import ast,os,unicodedata
from pathlib import Path
tree=vcgtest.tree()
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name.startswith('nip49_') or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='NIP49_ALPHABET' for t in n.targets)]
ns={'os':os,'unicodedata':unicodedata}
exec(compile(ast.Module(body=nodes,type_ignores=[]),'test','exec'),ns)
vector='ncryptsec1qgg9947rlpvqu76pj5ecreduf9jxhselq2nae2kghhvd5g7dgjtcxfqtd67p9m0w57lspw8gsq6yphnm8623nsl8xn9j4jdzz84zm3frztj3z7s35vpzmqf6ksu8r89qk5z2zxfmu5gv8th8wclt0h4p'
expected='3501454135014541350145413501453fefb02227e449e57cf4d3a3ce05378683'
assert ns['nip49_crypt'](vector,'nostr',False)==expected
out=ns['nip49_crypt'](expected,'test passphrase',True)
assert ns['nip49_crypt'](out,'test passphrase',False)==expected
try: ns['nip49_crypt'](out,'wrong',False)
except ValueError: pass
else: raise AssertionError('wrong password accepted')
print('NIP49 : vecteur officiel, aller-retour, mauvais mot de passe OK')
