import vcgtest
import ast,re,unicodedata
from pathlib import Path
tree=vcgtest.tree()
names={'words','scene_metadata','scene_keywords'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('SCENE_RULES','SCENE_TAGS') for t in n.targets)]
ns={'Path':Path,'re':re,'unicodedata':unicodedata}
exec(compile(ast.Module(body=nodes,type_ignores=[]),'test','exec'),ns)
v=ns['scene_metadata']('Ceci.Est.Le.Titre.2024.FRENCH.1080p.WEB-DL.x265-AAC-GROUP.mkv')
assert v=={'format':'MKV','language':'Français','source':'WEB-DL','video':'H.265','audio':'AAC','resolution':'HD','year':'2024','title':'Ceci Est Le Titre','team':'GROUP'},v
assert ns['scene_metadata']('document-inconnu.pdf')=={'format':'PDF'}
assert ns['scene_metadata']('Film.2024.MULTI.2160p.BluRay.HEVC.E-AC3-GRP.mkv')['audio']=='E-AC3'
print('Tests Scene : OK')
