import vcgtest
import ast,time
from pathlib import Path
tree=vcgtest.tree()
names={'identity_registry','active_encrypted','remember_identity'}
ns={'save_publication_settings':lambda cfg:None}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),'test','exec'),ns)
cfg={'identity':'encrypted-old','default_identity':'2'}
r=ns['identity_registry'](cfg)
assert ns['active_encrypted'](cfg)=='encrypted-old' and 'identity' not in cfg
ns['remember_identity'](cfg,'second','encrypted-new','npub-test','0')
assert len(r)==2 and ns['active_encrypted'](cfg)=='encrypted-new'
r['second']['expires']=time.time()-1
assert ns['active_encrypted'](cfg)=='' and cfg['default_identity']=='1'
print('Registre identités : migration, sélection et expiration OK')
