import vcgtest
import ast
from pathlib import Path
from types import SimpleNamespace
tree=vcgtest.tree()
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='PublicationScreen')
methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ('set_publication_category','category_changed')]
for n in methods:n.decorator_list=[]
class Select:
    def __init__(self,options,value):self.options=options;self.value=value
    def set_options(self,opts):self.options=opts;self.value=opts[0][1]
    @property
    def value(self):return self._value
    @value.setter
    def value(self,v):
        assert v in [c for _,c in self.options],v
        self._value=v
vcgtest.config.FAMILIES={8000:('Autre',{}),2000:('Films',{2030:'SD',2040:'HD'}),7000:('Livres',{7020:'Ebook'})}
ns={'Select':Select,'config':vcgtest.config}
exec(compile(ast.Module(body=methods,type_ignores=[]),'test','exec'),ns)
class Fake:
    set_publication_category=ns['set_publication_category']
    category_changed=ns['category_changed']
    def __init__(self):
        self.cat=Select([('Autre',8000),('Film',2000),('Livre',7000)],8000)
        self.sub=Select([('Autre',8000)],8000)
    def query_one(self,id,typ):return self.cat if id=='#pub-category' else self.sub
f=Fake()
f.set_publication_category(8000)
f.set_publication_category(2000,2030)
f.category_changed(SimpleNamespace(value=8000))
f.category_changed(SimpleNamespace(value=2000))
assert f.sub.value==2030
f.set_publication_category(7000,7020)
f.category_changed(SimpleNamespace(value=2000))
assert f.sub.value==7020
f.cat.value=2000
f.category_changed(SimpleNamespace(value=2000))
assert f.sub.value==2000
f.set_publication_category(7000,2030)
assert f.sub.value==7000
print('Navigation : catégories et notifications différées OK')
