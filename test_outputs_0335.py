"""0.33.5 : outputs are tables with aligned columns and states of one or two words, no filler sentence."""
import vcgtest
m = vcgtest.load()
# aligned table, numbers on the right, overlong cell cut with an ellipsis
lines = m.table_lines(["Relais", "Torrents"], [["wss://a.example", 7], ["wss://un-nom-tres-long.example", 12345]], [20, 0])
assert lines[0].split() == ["Relais", "Torrents"] and len({len(l.rstrip()) for l in lines[1:]}) == 1, lines
assert lines[2].split()[0].endswith("…") and len(lines[2].split()[0]) == 20, lines
assert lines[1].rstrip().endswith("      7") and lines[2].rstrip().endswith("12345"), lines
# states of a tested relay
word = m.relay_state_word
assert word({}, {"connected": True, "serves_2003": True}) == "OK"
assert word({}, {"connected": True, "serves_2003": False}) == "sans NIP-35"
assert word({"auth_required": True}, {"connected": False, "error": "x"}) == "auth"
assert word({"payment_required": True, "auth_required": True}, {"connected": False}) == "paiement"
for cause, expected in (("délai dépassé", "délai"), ("réponse HTTP refusée", "HTTP"), ("certificat TLS invalide", "TLS"), ("erreur TLS", "TLS"),
                        ("hôte injoignable par Tor", "injoignable"), ("refusé par la règle du proxy", "refusé"), ("autre", "échec")):
    assert word({}, {"connected": False, "error": "x", "cause": cause}) == expected, (cause, expected)
assert all(len(w.split()) <= 2 for w in m.RELAY_STATES)
# software: the name of the project, not a cut address
for raw, expected in (("git+https://github.com/hoytech/strfry.git", "strfry"), ("https://github.com/block/buzz", "buzz"),
                      ("https://gitea.coracle.social/coracle/caravel/", "caravel"), ("", ""), ("https://github.com/x/un-projet-au-nom-vraiment-long", "un-projet-au-nom-v")):
    assert m.relay_software_name(raw) == expected, (raw, m.relay_software_name(raw))
assert m.relay_state_totals(["OK", "OK", "sans NIP-35", "paiement"]) == "OK 2 · sans NIP-35 1 · paiement 1"
print("sorties : tableaux alignés, états courts")
