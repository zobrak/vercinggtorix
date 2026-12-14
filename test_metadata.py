import vcgtest
import ast,re,json,unicodedata,tempfile
from pathlib import Path
tree=vcgtest.tree()
names={'words','scene_metadata','local_media_metadata','metadata_search','metadata_detail','tmdb_auth','metadata_status','metadata_validate','metadata_test_all'}
constants={'SCENE_RULES','METADATA_PROVIDERS','METADATA_FAMILIES'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in n.targets)]
ns={'Path':Path,'re':re,'json':json,'unicodedata':unicodedata}
from urllib.parse import urlencode
ns['urlencode']=urlencode
exec(compile(ast.Module(body=nodes,type_ignores=[]),'test','exec'),ns)
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'Livre.epub';p.touch()
    assert ns['local_media_metadata'](p)['subcategory']==7020
    p=Path(d)/'Film.2013.FRENCH.BDRip.XviD-UTT.avi';p.touch()
    p.with_suffix('.nfo').write_text('Audio: AC3\n480p\nIMDb tt2752200')
    import subprocess
    ns['subprocess']=subprocess
    v=ns['local_media_metadata'](p)
    assert v['family']==2000 and v['subcategory']==2030 and v['team']=='UTT' and v['audio']=='AC3',v
ns['metadata_http']=lambda host,path,headers=None: {'movie_results':[{'id':1,'title':'Film','release_date':'2013-01-01'}]}
r=ns['metadata_search']('tmdb','tt2752200',2000,{'metadata':{'tmdb':{'key':'test'}}})
assert r[0]['refs']=={'tmdb':'movie:1','imdb':'tt2752200'}
print('Métadonnées : OK (réponses simulées)')
params,h=ns['tmdb_auth']('a'*32,{'language':'fr'})
assert params['api_key']=='a'*32 and not h
params,h=ns['tmdb_auth']('eyJ.example',{})
assert h=={'Authorization':'Bearer eyJ.example'} and not params
ns['_METADATA_CACHE']={}
ns['tor_endpoint']=lambda:None
ns['metadata_search']=lambda *args: [{'title':'fixture'}]
try:
    ns['metadata_validate']('tmdb',{})
except ValueError as exc:
    assert 'aucune requête' in str(exc)
else:
    raise AssertionError('missing key accepted')
assert 'API publique sans clé' in ns['metadata_status']('musicbrainz',{})
assert 'INACTIVE' in ns['metadata_status']('tmdb',{})
assert ns['metadata_validate']('musicbrainz',{})==1
assert ns['metadata_validate']('tmdb',{'metadata':{'tmdb':{'key':'a'*32}}})==1
cfg={'metadata':{'musicbrainz':{'enabled':False}}}
ns['save_publication_settings']=lambda x:None
ns['metadata_test_all'](cfg)
assert cfg['metadata']['musicbrainz']['enabled']==False
assert cfg['metadata']['wikidata']['test_state']=='accessible'
assert cfg['metadata']['tmdb']['test_state']=='non testée'
