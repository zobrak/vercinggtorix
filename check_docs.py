"""Documentation coherence: fails (exit 1) when the documents no longer say what the code does.
  python3 check_docs.py          check
  python3 check_docs.py --write  rewrite the menu table of docs/REFERENCE.md from the code
Checks: public version notes, compatibility information, menus, help, commands and relative links."""
import ast, os, re, subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
# The registry of the core is read as text (no Textual needed): MENUS is a literal.
registry_path = here / "vercinggtorix_core" / "registry.py"
tree = ast.parse(registry_path.read_text())
def literal(name):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == name and node.value is not None:
            return ast.literal_eval(node.value)
    raise SystemExit(f"{name} introuvable dans vercinggtorix_core/registry.py")
MENUS = literal("MENUS")
def leaves(entries):
    for e in entries:
        if e is None: continue
        if len(e) == 5: yield from leaves(e[4])
        else: yield e
version = (here / "VERSION.md").read_text().strip()
limits = (here / "LIMITES.md").read_text(); changelog = (here / "CHANGELOG.md").read_text(); readme = (here / "README.md").read_text()
REFERENCE = here / "docs" / "REFERENCE.md"; reference = REFERENCE.read_text()
GUIDE_NAMES = ("TUTORIEL", "GUIDES", "REFERENCE", "EXPLICATION", "ARCHITECTURE", "EVENTS")
problems = []

def menu_table():
    rows = ["| Menu | Entrée | Raccourci |", "|---|---|---|"]
    def walk(title, entries, prefix=""):
        for e in entries:
            if e is None: continue
            if len(e) == 5:
                walk(title, e[4], prefix + e[1] + " > ")
            else:
                rows.append(f"| {title} | {prefix}{e[1]} | {e[2]} |")
    for title, _letter, entries in MENUS: walk(title, entries)
    return "\n".join(rows)
BEGIN, END = "<!-- menus:begin -->", "<!-- menus:end -->"
if "--write" in sys.argv:
    block = BEGIN + "\n" + menu_table() + "\n" + END
    if BEGIN not in reference: print("docs/REFERENCE.md : marqueurs de menus absents"); sys.exit(1)
    reference = re.sub(re.escape(BEGIN) + ".*?" + re.escape(END), lambda _m: block, reference, flags=re.S)
    REFERENCE.write_text(reference); print("docs/REFERENCE.md mis à jour"); sys.exit(0)

# Check the public release documents independently of the working directory.
if changelog.count(f"## [{version}]") != 1:
    problems.append(f"CHANGELOG : section [{version}] absente ou répétée")
if not limits.startswith(f"# Compatibilité et limites de la version {version}\n"):
    problems.append("Version des limites incohérente")
for title in ("Installation", "Restitution"):
    matches = re.findall(rf"^## {title}\n(.*?)(?=^## |\Z)", limits, re.M | re.S)
    if len(matches) != 1 or not matches[0].strip():
        problems.append(f"Limites : section {title} absente, répétée ou vide")
# 2b. a path « Menu > Entrée » written in the docs exists in the menus (the entry is read up to the end of its label)
paths = {title + " > " + (prefix + e[1]).rstrip("…") for title, _letter, entries in MENUS
         for prefix, e in [("", x) for x in leaves(entries)]}
def walk_paths(title, entries, prefix=""):
    for e in entries:
        if e is None: continue
        if len(e) == 5:
            paths.add(title + " > " + prefix + e[1].rstrip("…"))
            walk_paths(title, e[4], prefix + e[1] + " > ")
        else: paths.add(title + " > " + prefix + e[1].rstrip("…"))
for title, _letter, entries in MENUS: walk_paths(title, entries)
titles = "|".join(re.escape(t) for t, _l, _e in MENUS)
pages = [(f"docs/{n}", (here / "docs" / f"{n}.md").read_text()) for n in GUIDE_NAMES]
for name, text in (("README", readme), ("CHANGELOG", changelog), ("LIMITES", limits), *pages):
    for ref in re.findall(rf"\b(?:{titles}) > [^\n]*", text):
        if not any(ref.startswith(p) for p in paths): problems.append(f"{name} : le chemin de menu « {ref[:50]} » n'existe pas")
# 3. menus: README table identical to the code, entries present in the help
if BEGIN not in reference or menu_table() not in reference: problems.append("docs/REFERENCE.md : le tableau des menus n'est pas celui du code (python3 check_docs.py --write)")
help_source = next(ast.get_source_segment(registry_path.read_text(), n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "menu_help_lines")
if "MENUS" not in help_source: problems.append("aide : menu_help_lines ne se construit plus depuis MENUS (une entrée pourrait manquer)")
for title, _letter, entries in MENUS:
    if not list(leaves(entries)): problems.append(f"menu vide : {title}")
# 4. commands of the script
usage = subprocess.run([str(here / "vercinggtorix.sh"), "--help"], capture_output=True, text=True).stdout
for word in sorted(set(re.findall(r"\b(build|install|uninstall|config|relays|db|security|status|health|schedule)\b", usage))):
    if f"`{word}" not in reference: problems.append(f"docs/REFERENCE.md : commande absente : {word}")
# 5. relative links of the documentation point to existing files
for name, text in (("README", readme), ("LIMITES", limits), ("CHANGELOG", changelog), *pages):
    base = here if name in {"README", "LIMITES", "CHANGELOG"} else here / "docs"
    for target in re.findall(r"\]\(((?!https?:|#|mailto:)[^)\s]+)\)", text):
        if not (base / target.split("#")[0]).exists(): problems.append(f"{name} : lien relatif brisé : {target}")
for problem in problems: print("ÉCART :", problem)
if problems: sys.exit(1)
print(f"OK: documentation cohérente avec le code ({version})")
