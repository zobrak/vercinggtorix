"""Test support: loads the display file and the core modules as one namespace, like the former single file.

``load()`` returns a facade: reading a name looks in the display file, then in every core module; assigning a name
replaces it in every module that holds that name (as the former single namespace did), and values of ``config`` are
replaced in ``config`` (the core reads them as ``config.NAME`` at call time).
``tree()`` and ``source()`` give the abstract tree and the text of the display file plus all core modules, for tests
that extract functions by AST or check the text of the sources.
"""
import ast, importlib, importlib.machinery, importlib.util, pkgutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DISPLAY = ROOT / "vercinggtorix"
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from vercinggtorix_core import config  # noqa: E402

PACKAGES = ("vercinggtorix_core", "vercinggtorix_cli", "vercinggtorix_platform")

def source_files(root=None):
    """The display file, then every module of the three packages, in a fixed order."""
    base = Path(root) if root else ROOT
    files = [base / "vercinggtorix"]
    for package in PACKAGES:
        files += sorted((base / package).rglob("*.py"))
    return files

def source():
    """Text of the display file and of every module (for tests that look for a string in the sources)."""
    return "\n".join(p.read_text(encoding="utf-8") for p in source_files())

class _DropAnnotations(ast.NodeTransformer):
    """Removes the annotations of function signatures: a test that runs extracted functions evaluates them at definition,
    and the names they use (Any, sqlite3...) are not in its namespace. Behaviour does not depend on them."""

    def visit_arg(self, node):
        node.annotation = None
        return node

    def _function(self, node):
        node.returns = None
        node.decorator_list = [d for d in node.decorator_list if not (isinstance(d, ast.Name) and d.id == "no_type_check")]
        self.generic_visit(node)
        return node

    visit_FunctionDef = visit_AsyncFunctionDef = _function


def parse(text):
    """``ast.parse`` of a source text, without the annotations of function signatures and the typing decorators."""
    return _DropAnnotations().visit(ast.parse(text))


def tree(root=None):
    """One abstract tree holding the top-level nodes of the display file and of every module (of ``root``, if given).
    Annotations of function signatures are dropped (see ``_DropAnnotations``); ``vcgtest.source()`` keeps them."""
    body = []
    for path in source_files(root):
        body += _DropAnnotations().visit(ast.parse(path.read_text(encoding="utf-8"))).body
    return ast.Module(body=body, type_ignores=[])

def modules():
    names = [n for package in PACKAGES for n in
             ("%s.%s" % (package, m.name) for m in pkgutil.walk_packages([str(ROOT / package)]) if not m.ispkg)]
    return [importlib.import_module(n) for n in names]

class Facade:
    """Single-namespace view of the display module and of the core modules."""
    def __init__(self, display):
        object.__setattr__(self, "_display", display)
        object.__setattr__(self, "_modules", [display] + modules())
    def __getattr__(self, name):
        for module in self._modules:
            if hasattr(module, name): return getattr(module, name)
        raise AttributeError(name)
    def __setattr__(self, name, value):
        found = False
        for module in self._modules:
            if name in vars(module):
                setattr(module, name, value); found = True
        if not found: setattr(self._display, name, value)

def load():
    """Executes the display file (as module ``vcg``) and returns the facade."""
    loader = importlib.machinery.SourceFileLoader("vcg", str(DISPLAY))
    display = importlib.util.module_from_spec(importlib.util.spec_from_loader("vcg", loader))
    loader.exec_module(display)
    return Facade(display)


def shown(widget):
    """What a Static displays: ``renderable`` up to Textual 2.x, ``content`` since 3.x."""
    return widget.renderable if hasattr(widget, "renderable") else widget.content


def security_fixture(catalogue):
    """Points the interface at the catalogue file ``catalogue`` and creates the empty security database beside it
    (schema of the engine, as vcggtx creates it). Returns the path of the security database."""
    from vercinggtorix_core import security
    config.FACET_DB = str(catalogue)
    config.SECURITY_DB = ""
    path = Path(catalogue).with_name("security.sqlite3")
    security.create(path)
    return path


ENGINE_COLUMNS = {
    "torrents": ("name TEXT NOT NULL DEFAULT ''", "size INTEGER", "category INTEGER", "magnet_uri TEXT NOT NULL DEFAULT ''",
                 "files TEXT", "title TEXT", "year INTEGER", "tmdb_id INTEGER", "imdb_id TEXT", "poster_url TEXT",
                 "backdrop_url TEXT", "overview TEXT", "genres TEXT", "rating REAL", "trust_score INTEGER DEFAULT 0",
                 "upload_count INTEGER DEFAULT 1", "first_seen_at DATETIME", "updated_at DATETIME"),
    "vcggtx_announcements": ("created_at INTEGER NOT NULL DEFAULT 0", "category INTEGER NOT NULL DEFAULT 8000",
                             "explicit INTEGER NOT NULL DEFAULT 0"),
}


def engine_tables(db):
    """Completes a hand-made catalogue with the columns and tables of the engine that the moderation reads and writes
    when it takes the data of a shared torrent again (restore_torrents): the tables of the test keep their rows."""
    for table, columns in ENGINE_COLUMNS.items():
        present = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in present:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    db.executescript("""CREATE TABLE IF NOT EXISTS vcggtx_publications(id INTEGER PRIMARY KEY,first_at INTEGER NOT NULL,last_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS vcggtx_facet_metadata(id INTEGER PRIMARY KEY,tags TEXT NOT NULL DEFAULT '',files TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS vcggtx_media_ids(id INTEGER NOT NULL,identifier TEXT NOT NULL,PRIMARY KEY(id,identifier));
    CREATE TABLE IF NOT EXISTS torrents_nonlatin(torrent_id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS vcggtx_facets(id INTEGER NOT NULL,field INTEGER NOT NULL,value TEXT NOT NULL,PRIMARY KEY(id,field,value));
    CREATE TABLE IF NOT EXISTS vcggtx_facet_dirty(id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS vcggtx_nip09(event_id TEXT NOT NULL,pubkey TEXT NOT NULL,PRIMARY KEY(event_id,pubkey));""")
