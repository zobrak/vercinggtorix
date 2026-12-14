#!/usr/bin/env bash
# Tables: one alignment, nothing cut, numbers on the right, one date format, colours only on a terminal without NO_COLOR.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
fail=0
check() { if ! eval "$2"; then printf 'ECHEC %s\n' "$1"; fail=1; fi; }
ev="python3 -I $here/vercinggtorix_core/events.py render"
long="$(printf 'x%.0s' {1..90})"
out="$(printf 'SANTE.CTRL\tetat=ALERTE\tcontrole=q\tvaleur=%s\n' "$long" | $ev)"
check "valeur longue non coupée" '[[ $out == *"$long"* && $out != *"…"* ]]'
out="$(printf 'FILTRE.QUARANTAINE\tretenus=10210\ttotal=294525\tpour_mille=34.67\tvisee=1\nFILTRE.QUARANTAINE\tretenus=5\ttotal=7\tpour_mille=1.5\tvisee=1\n' | $ev)"
check "nombres alignés à droite" '[[ $(awk "NR>1{print length(\$0)}" <<<"$out" | sort -u | wc -l) -eq 1 ]]'
check "en-tête de colonne numérique à droite" '[[ $(sed -n 1p <<<"$out") == *"  RETENUS   TOTAL"* ]]'
out="$(printf 'RELAIS.ETAT\trelais=wss://a\tetat=connecté\tannonces=5\nRELAIS.ETAT\trelais=wss://bb\tetat=déconnecté\tannonces=12345\n' | $ev)"
check "colonnes alignées" '[[ $(awk "NR>1{print index(\$0,\$3)}" <<<"$out" | sort -u | wc -l) -eq 1 ]]'
check "aucune couleur hors terminal" '[[ $out != *$'"'"'\033'"'"'* ]]'
# colours: forced terminal through a pty
colour="$(python3 -I - "$here" <<'PY'
import os, pty, subprocess, sys
here = sys.argv[1]
def run(env_extra):
    master, slave = pty.openpty()
    env = {"PATH": os.environ["PATH"], **env_extra}
    p = subprocess.Popen([sys.executable, "-I", here + "/vercinggtorix_core/events.py", "render"], stdin=subprocess.PIPE, stdout=slave, env=env)
    p.stdin.write("RELAIS.ETAT\trelais=a\tetat=connecté\nRELAIS.ETAT\trelais=b\tetat=déconnecté\nOP.ETAPE\toperation=x\tetape=y\tetat=IGNORE\n".encode()); p.stdin.close(); p.wait(); os.close(slave)
    return os.read(master, 65536).decode()
on, off = run({}), run({"NO_COLOR": "1"})
print("green" if "\x1b[32mconnecté" in on else "nogreen", "red" if "\x1b[31mdéconnecté" in on else "nored",
      "yellow" if "\x1b[33mIGNORE" in on else "noyellow", "nocolor" if "\x1b[" not in off else "colored")
PY
)"
check "vert, rouge, jaune sur terminal" '[[ $colour == "green red yellow nocolor" ]]'
# streamed step lines: same columns for the longest names, no colour without terminal
sh_fn="$(sed -n '/^COL_OP=/,/^warn() {/p' "$here/vercinggtorix.sh" | sed '$d')"
lines="$(bash -c "OUTPUT_MODE=table; $sh_fn
step moteur initialisation OK 'attente'; step verification utilisateur-interface OK vcgui; step security-maintain x IGNORE d; result upgrade ECHEC 0.33.5")"
check "lignes d'étape alignées" '[[ $(awk "{print index(\$0,\$3)}" <<<"$lines" | sort -u | wc -l) -eq 1 ]]'
check "pas de couleur hors terminal (étapes)" '[[ $lines != *$'"'"'\033'"'"'* ]]'
# helps: one description column, 80 columns at most
for args in "" "--help" "config --help" "relays --help" "db --help" "security --help" "health --help"; do
    problem="$(bash "$here/vercinggtorix.sh" $args | python3 -I -c '
import re, sys
lines = sys.stdin.read().splitlines()
too_long = [l for l in lines if len(l) > 80]
columns = {re.match(r"  (\S+(?: \S+)*?)\s{2,}\S", l).end(1) and re.match(r"  \S+(?: [^\s]+)*?(\s{2,})", l).end(1) for l in lines if re.match(r"  [-a-z]", l) and re.search(r"\S\s{2,}\S", l)}
print("trop long" if too_long else "colonnes" if len(columns) > 1 else "")
')"
    check "aide « $args » : 80 colonnes et une colonne de description ($problem)" '[[ -z $problem ]]'
done
short="$(bash "$here/vercinggtorix.sh")"
check "aide courte : commandes du premier niveau seulement" '[[ $short != *"backup"* && $short != *"publish"* ]]'
check "--version" '[[ $(bash "$here/vercinggtorix.sh" --version) == "vercinggtorix.sh "* ]]'
check "faute de frappe : suggestion sur stderr, code 2" 'err="$(bash "$here/vercinggtorix.sh" biuld 2>&1 >/dev/null)"; rc=$?; [[ $err == *"voulez-vous dire « build »"* && $rc -eq 2 ]]'
check "complétion bash valide" 'bash "$here/vercinggtorix.sh" completion | bash -n'
((fail)) && exit 1
echo "OK : alignement et couleurs"
