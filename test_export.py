"""0.33.5 : extraction des listes (CSV/JSON) : contenu, protection des formules, jamais d'écrasement, droits."""
import importlib.machinery, importlib.util, os, sys, tempfile, sqlite3, json, csv, io, stat
import vcgtest
from pathlib import Path
home=tempfile.mkdtemp(); os.environ["HOME"]=home; sys.argv=["x"]
m=vcgtest.load()
db=Path(home)/"f.db"; c=sqlite3.connect(db)
c.executescript("""CREATE TABLE torrents(id INTEGER PRIMARY KEY,name TEXT,title TEXT,info_hash TEXT,category INTEGER,size INTEGER,first_seen_at INTEGER,updated_at INTEGER);
INSERT INTO torrents VALUES(1,'=cmd|calc','Film','"""+"a"*40+"""',2000,5,1700000000,1700000001);""")
c.commit(); c.close(); vcgtest.security_fixture(db)
c=sqlite3.connect(":memory:"); c.execute("ATTACH DATABASE ? AS sec",(str(db.with_name("security.sqlite3")),))
c.executescript("""INSERT INTO sec.vcggtx_banned_authors VALUES('"""+"b"*64+"""');
INSERT INTO sec.vcggtx_refusals VALUES('author','"""+"c"*64+"""','Séquence de contrôle terminal',2,1700000000,1700000100,'x\\\\x1b');
INSERT INTO sec.vcggtx_decisions(kind,target_type,target,state) VALUES('sanction','author','"""+"b"*64+"""','active');""")
c.commit(); c.close()
q=m.quarantine_db(); q.execute("INSERT INTO rejects(day,event_id,reason,title) VALUES('2026-12-12','"+"d"*64+"','Signature invalide','Titre, avec virgule')"); q.execute("INSERT INTO rejects(day,event_id,reason,title) VALUES('2026-12-12','"+"e"*64+"','Mot-clé exclu','Autre')"); q.commit(); q.close()
m.sync_security_quarantine=lambda:None
cols,rows=m.export_rows("quarantine"); assert cols[1]=="gravite" and len(rows)==1 and rows[0][1]=="Élevée", rows
cols,rows=m.export_rows("editorial"); assert len(rows)==1 and rows[0][1]=="Éditorial"
cols,rows=m.export_rows("moderation"); assert len(rows)==1 and rows[0][0]=="ban"
cols,rows=m.export_rows("refusals"); assert rows[0][3]==2
cols,rows=m.export_rows("decisions"); assert cols[2]=="decision" and rows[0][2]=="Sanction" and rows[0][8]=="sans objet" and rows[0][11]=="aucune", rows
cols,rows=m.export_rows("catalogue"); assert rows[0][1]=="=cmd|calc"
text=m.export_text(cols,rows,"csv"); parsed=list(csv.reader(io.StringIO(text)))
assert parsed[1][1]=="'=cmd|calc", parsed[1]          # formula neutralised
assert json.loads(m.export_text(cols,rows,"json"))[0]["nom"]=="=cmd|calc"
path,n=m.write_export("quarantine","csv"); assert n==1 and stat.S_IMODE(os.stat(path).st_mode)==0o600 and path.startswith(home)
for bad in (path,"relatif.csv",home+"/nope/x.csv"):
    try:m.write_export("quarantine","csv",bad)
    except ValueError as e:assert str(e)
    else:raise AssertionError(bad)
link=Path(home)/"lien.csv"; link.symlink_to(Path(home)/"cible-absente.csv")
try:m.write_export("quarantine","csv",str(link))
except (ValueError,OSError):pass
else:raise AssertionError("symlink followed")
assert not (Path(home)/"cible-absente.csv").exists()
print("OK: extraction CSV/JSON des listes")
# oversize journal and relay lists (0.33.5)
cols,rows=m.export_rows("oversize"); assert cols[0]=="date_locale" and isinstance(rows,list)
cols,rows=m.export_rows("relays"); assert cols==["liste","relais"] and any(r[0]=="diffusion" for r in rows), rows
print("OK: extraction du journal des messages trop gros et des relais")
