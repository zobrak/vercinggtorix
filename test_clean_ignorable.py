import ast
import vcgtest
import re
from pathlib import Path
tree = vcgtest.tree()
ns = {"re": re}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "clean"], type_ignores=[]), "test", "exec"), ns)
clean = ns["clean"]
bom, lrm, zwsp, shy, rlo, esc = chr(0xFEFF), chr(0x200E), chr(0x200B), chr(0xAD), chr(0x202E), chr(0x1B)
assert clean(f"Some{bom}.Film{lrm} 2024{zwsp}{shy}") == "Some.Film 2024"
assert clean(f"Film{rlo}gpj.exe") == "Film\\u202egpj.exe"
assert clean(f"x{esc}[31m") == "x\\x1b[31m"
assert clean("<img src=x> [b]texte[/b]") == "<img src=x> [b]texte[/b]"
zwj, vs = chr(0x200D), chr(0xFE0F)
family = chr(0x1F468) + zwj + chr(0x1F469) + zwj + chr(0x1F467)
heart = chr(0x2764) + vs + zwj + chr(0x1F525)
tone = chr(0x1F9D1) + chr(0x1F3FD) + zwj + chr(0x1F4BB)
flag = chr(0x1F3F3) + vs + zwj + chr(0x1F308)
for emoji in (family, heart, tone, flag, chr(0x2764) + vs):
    assert clean("a " + emoji + " b") == "a " + emoji + " b", ascii(clean(emoji))
# Outside an emoji the joiner and the selector stay visible in escaped form.
assert clean("pay" + zwj + "pal") == "pay\\u200dpal"
assert clean("a" + vs) == "a\\ufe0f"
assert clean(chr(0x1F468) + zwj + "x") == chr(0x1F468) + "\\u200dx"
assert clean(zwj + chr(0x1F468)) == "\\u200d" + chr(0x1F468)
assert clean(chr(0x1F468) + zwj + zwj + chr(0x1F469)) == chr(0x1F468) + "\\u200d\\u200d" + chr(0x1F469)
print("Affichage : émojis composés (liant et sélecteur dans une séquence émoji) affichés tels quels OK")
print("Affichage : invisibles sans effet retirés, contrôles d'imbrication et de terminal neutralisés OK")
