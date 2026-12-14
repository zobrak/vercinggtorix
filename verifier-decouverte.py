#!/usr/bin/env python3
"""Vérification de la découverte NIP-66 de VercinGGtoriX : lecture seule, rien n'est écrit.

À lancer sur la serveur, avec le python du venv de l'application :

    /usr/local/lib/vercinggtorix/venv/bin/python3 verifier-decouverte.py [--echantillon N] [CLE_MONITEUR ...]  (sans clé : le fichier monitors du service)

Toutes les connexions passent par le proxy SOCKS5 de /etc/vercinggtorix/tor-proxy
(même méthode que l'application) : fichier absent ou illisible = arrêt, jamais de
connexion directe implicite. Seule la valeur explicite « off » autorise la connexion directe.

Mesures : (1) liste de relais (kind 10002) du moniteur ; (2) nombre de rapports 30166
reçus par source, sans puis avec `since` ; (3) fraîcheur d'après `frequency` (10166) ;
(4) adresses absentes de nos listes ; (5) test D2 sur un échantillon de ces inconnus :
connexion par le même chemin, REQ kind 2003 limite 1.

Rien n'est écrit (ni base, ni fichier), aucun secret n'est lu ni affiché ; les signatures
des événements ne sont pas vérifiées (mesure de volume, pas d'indexation).
"""
import argparse, ipaddress, json, random, re, secrets, socket, ssl, statistics, sys, time
from pathlib import Path
from urllib.parse import urlsplit

try:
    import websocket
except ImportError:
    sys.exit("websocket-client absent : lancer avec /usr/local/lib/vercinggtorix/venv/bin/python3")

DEFAULT_MONITOR = "9bbbb845e5b6c831c29789900769843ab43bb5047abe697870cb50b6fc9bf923"
CONFIG = "/etc/vercinggtorix/config.yaml"
KNOWN = "/var/lib/vercinggtorix/relay-known.tsv"
MONITORS_FILE = "/etc/vercinggtorix/monitors"
PROXY_FILE = "/etc/vercinggtorix/tor-proxy"
FALLBACK_FREQUENCY = 3600
HEX64 = re.compile(r"[0-9a-f]{64}")
ADDRESS = re.compile(r"^wss?://[a-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$")


def endpoint(proxy_file):
    try:
        raw = Path(proxy_file).read_text().strip()
    except OSError:
        sys.exit("Réglage Tor absent ou illisible (%s) : arrêt, aucune connexion sans réglage explicite." % proxy_file)
    if raw == "off":
        return None
    host, sep, port = raw.rpartition(":")
    if not sep:
        sys.exit("Configuration SOCKS5 invalide.")
    host = str(ipaddress.ip_address(host.strip("[]")))
    port = int(port)
    if not 1 <= port <= 65535:
        sys.exit("Port SOCKS5 invalide.")
    return host, port


def tor_socket(proxy, host, port, timeout):
    sock = socket.create_connection(proxy, timeout=timeout)

    def read(n):
        data = b""
        while len(data) < n:
            part = sock.recv(n - len(data))
            if not part:
                raise ConnectionError("réponse SOCKS5 tronquée")
            data += part
        return data
    try:
        sock.sendall(b"\x05\x01\x02")
        if read(2) != b"\x05\x02":
            raise ConnectionError("méthode SOCKS5 authentifiée refusée")
        user, password = b"<torS0X>0", secrets.token_hex(32).encode()
        sock.sendall(bytes([1, len(user)]) + user + bytes([len(password)]) + password)
        if read(2) != b"\x01\x00":
            raise ConnectionError("authentification SOCKS5 refusée")
        dest = host.encode("idna")
        sock.sendall(bytes([5, 1, 0, 3, len(dest)]) + dest + port.to_bytes(2, "big"))
        reply = read(4)
        if reply[:3] != b"\x05\x00\x00":
            reasons = {1: "échec général du proxy", 2: "refusé par la règle du proxy", 3: "réseau injoignable (proxy)", 4: "hôte injoignable par Tor",
                       5: "connexion refusée par l'hôte", 6: "hôte injoignable (TTL expiré)", 7: "commande non gérée", 8: "type d'adresse non géré"}
            raise ConnectionError("SOCKS5 code %d : %s" % (reply[1], reasons.get(reply[1], "inconnu")))
        size = read(1)[0] if reply[3] == 3 else {1: 4, 4: 16}.get(reply[3])
        if size is None:
            raise ConnectionError("réponse SOCKS5 invalide")
        read(size + 2)
        return sock
    except BaseException:
        sock.close()
        raise


def connect(relay, proxy, timeout):
    u = urlsplit(relay)
    if u.scheme not in ("ws", "wss") or not u.hostname or u.username or u.password:
        raise ValueError("adresse invalide")
    if proxy is None:
        return websocket.create_connection(relay, timeout=timeout)
    sock = tor_socket(proxy, u.hostname, u.port or (443 if u.scheme == "wss" else 80), timeout)
    try:
        if u.scheme == "wss":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
        return websocket.create_connection(relay, timeout=timeout, socket=sock)
    except BaseException:
        sock.close()
        raise


def query(relay, proxy, filt, connect_timeout=40, read_timeout=45, max_events=2000):
    """One REQ on a fresh connection. Returns (events, state): state in ok / auth / closed:<reason> / error:<reason>."""
    try:
        ws = connect(relay, proxy, connect_timeout)
    except Exception as exc:
        return [], "error:" + str(exc)[:80]
    events, state = [], "ok"
    try:
        ws.settimeout(5)
        ws.send(json.dumps(["REQ", "v", filt]))
        deadline = time.monotonic() + read_timeout
        while time.monotonic() < deadline:
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not raw or len(raw) > 1024 * 1024:
                state = "error:message vide ou trop gros"
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, list) or len(msg) < 2:
                continue
            if msg[0] == "AUTH":
                state = "auth"  # challenge seen; the relay may still answer
            elif msg[0] == "EVENT" and len(msg) == 3 and isinstance(msg[2], dict):
                events.append(msg[2])
                if len(events) >= max_events:
                    break
            elif msg[0] == "EOSE":
                break
            elif msg[0] == "CLOSED":
                reason = str(msg[2])[:60] if len(msg) > 2 else ""
                state = "auth" if reason.startswith("auth-required") else "closed:" + reason
                break
        else:
            state = "error:délai dépassé" if not events else "ok"
    except Exception as exc:
        state = "error:" + str(exc)[:80]
    finally:
        try:
            ws.close()
        except Exception:
            pass
    return events, state


PAGE = 500  # largest page every relay seen accepts (max_limit is often 500) ; paged with `until`


def reports(relay, proxy, monitors, extra=None, since=None, pages=10):
    """30166 reports of the monitors from one source, page by page. Returns (events, state)."""
    out, until, state = [], None, "ok"
    for _ in range(pages):
        filt = {"kinds": [30166], "authors": monitors, "limit": PAGE}
        if extra:
            filt.update(extra)
        if since:
            filt["since"] = since
        if until:
            filt["until"] = until
        evs, state = query(relay, proxy, filt, max_events=PAGE)
        out += evs
        if len(evs) < PAGE:
            break
        until = min(e.get("created_at", 0) for e in evs) - 1
    return out, state


def norm(url):
    url = url.strip().rstrip("/")
    return url.lower() if len(url) <= 200 and ADDRESS.match(url.lower()) else ""


def our_relays():
    found = []
    try:
        for line in Path(CONFIG).read_text().splitlines():
            m = re.match(r'^\s+- url: *"(.*)"$', line)
            if m:
                found.append(m.group(1))
    except OSError:
        pass
    return [u for u in dict.fromkeys(norm(x) for x in found) if u]


def known_relays():
    known = set(our_relays())
    try:
        for line in Path(KNOWN).read_text().splitlines():
            url = norm(line.partition("\t")[2])
            if url:
                known.add(url)
    except OSError:
        pass
    return known


def tag_value(ev, name):
    for tag in ev.get("tags") or []:
        if isinstance(tag, list) and len(tag) >= 2 and tag[0] == name and isinstance(tag[1], str):
            return tag[1]
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("monitors", nargs="*", help="clés publiques des moniteurs (64 hexadécimaux) ; défaut : le fichier /etc/vercinggtorix/monitors")
    ap.add_argument("--echantillon", type=int, default=10, help="nombre d'inconnus testés (défaut 10)")
    ap.add_argument("--sources", type=int, default=6, help="nombre de nos relais interrogés (défaut 6)")
    ap.add_argument("--proxy-file", default=PROXY_FILE, help=argparse.SUPPRESS)
    ap.add_argument("--config", default=None, help=argparse.SUPPRESS)
    args = ap.parse_args()
    global CONFIG
    if args.config:
        CONFIG = args.config
    monitors = [m.lower() for m in args.monitors]
    if not monitors:
        # the keys the discovery really reads: the file of the service (never the code's default, which is only a fallback)
        try:
            monitors = [l.strip().lower() for l in Path(MONITORS_FILE).read_text().splitlines() if HEX64.fullmatch(l.strip().lower())]
        except OSError:
            monitors = []
        print("Moniteurs lus dans %s : %d" % (MONITORS_FILE, len(monitors)))
        if not monitors:
            monitors = [DEFAULT_MONITOR]
            print("  aucun : nostr.watch (point de départ) est utilisé")
    if not all(HEX64.fullmatch(m) for m in monitors):
        sys.exit("Clé de moniteur invalide : 64 caractères hexadécimaux.")
    proxy = endpoint(args.proxy_file)
    print("Transport : %s" % ("proxy SOCKS5 %s:%d" % proxy if proxy else "direct (réglage « off » explicite)"))
    ours = our_relays()
    if not ours:
        sys.exit("Aucun relais lu dans %s (lancer en root)." % CONFIG)
    known = known_relays()
    sources = ours[:max(1, args.sources)]
    print("Nos relais : %d (interrogés : %d) ; adresses connues au total : %d" % (len(ours), len(sources), len(known)))

    now = int(time.time())
    # 1. kind 10002 of each monitor, on our relays
    print("\n[1] Liste de relais du moniteur (kind 10002)")
    extra = []
    for key in monitors:
        newest, per_source = None, []
        for src in sources:
            evs, state = query(src, proxy, {"kinds": [10002], "authors": [key], "limit": 3})
            evs = [e for e in evs if e.get("pubkey") == key and e.get("kind") == 10002]
            per_source.append((src, len(evs), state))
            for e in evs:
                if newest is None or e.get("created_at", 0) > newest.get("created_at", 0):
                    newest = e
        answered = sum(1 for _, n, _ in per_source if n)
        write = []
        if newest:
            for tag in newest.get("tags") or []:
                if isinstance(tag, list) and len(tag) >= 2 and tag[0] == "r" and (len(tag) < 3 or tag[2] == "write"):
                    url = norm(tag[1]) if isinstance(tag[1], str) else ""
                    if url:
                        write.append(url)
        write = list(dict.fromkeys(write))
        print("  %s… : trouvé sur %d/%d de nos relais — %s" % (key[:12], answered, len(sources),
              ("%d relais d'écriture" % len(write)) if newest else "non trouvé"))
        for w in write[:8]:
            print("      %s%s" % (w, "  (déjà dans nos listes)" if w in known else ""))
        extra += [w for w in write if w not in sources and w not in extra][:4]

    # frequency (10166)
    frequency = {}
    for key in monitors:
        for src in sources:
            evs, _ = query(src, proxy, {"kinds": [10166], "authors": [key], "limit": 3})
            for e in evs:
                if e.get("pubkey") == key:
                    try:
                        n = int(tag_value(e, "frequency"))
                        if 0 < n < 7 * 86400:
                            frequency[key] = min(n, frequency.get(key, n))
                    except ValueError:
                        pass
            if key in frequency:
                break
    freq = min(frequency.values()) if frequency else FALLBACK_FREQUENCY
    print("  fréquence annoncée (10166) : %s" % (("%d s" % freq) if frequency else "aucune, repli de %d s pour les mesures suivantes" % FALLBACK_FREQUENCY))

    # 2. 30166 per source: without filter, with `since`, and per network (`#n`)
    since = now - 2 * freq
    networks = ["", "tor"] if proxy else [""]  # i2p : pas encore implémenté dans le service
    print("\n[2] Rapports 30166 par source (pages de %d ; sans since / avec since = 2 × fréquence = %d s / par réseau `#n`)" % (PAGE, 2 * freq))
    all_sources = sources + extra
    all_sources = extra + sources  # the monitor's own relays first
    reports_by_addr = {}  # d -> newest created_at
    network_of = {}
    tally = {n or "sans filtre": 0 for n in networks}
    for src in all_sources:
        plain, st1 = reports(src, proxy, monitors)
        recent, st2 = reports(src, proxy, monitors, since=since)
        label = "propre au moniteur" if src in extra else "nos relais"
        per_net = {}
        for net in networks[1:]:
            evs, _ = reports(src, proxy, monitors, extra={"#n": [net]})
            per_net[net] = len(evs)
            tally[net] += len(evs)
            plain += evs
        tally["sans filtre"] += len(plain) - sum(per_net.values())
        print("  %-38s %-18s sans since : %5d  avec since : %5d  %s%s" % (src[:38], label, len(plain) - sum(per_net.values()), len(recent),
              " ".join("n=%s : %d" % kv for kv in per_net.items()), "" if st1 == "ok" and st2 == "ok" else "  [%s]" % (st1 if st1 != "ok" else st2)))
        for e in plain:
            d = norm(tag_value(e, "d"))
            if d and e.get("pubkey") in monitors and isinstance(e.get("created_at"), int):
                reports_by_addr[d] = max(reports_by_addr.get(d, 0), e["created_at"])
                network_of.setdefault(d, tag_value(e, "n") or "?")
    print("  Total par réseau demandé : " + " ; ".join("%s : %d" % kv for kv in tally.items()))
    by_tag = {}
    for d, n in network_of.items():
        by_tag[n] = by_tag.get(n, 0) + 1
    print("  Adresses distinctes par tag `n` : " + (" ; ".join("%s : %d" % kv for kv in sorted(by_tag.items())) or "aucune"))
    found = reports_by_addr

    # 3. freshness
    print("\n[3] Fraîcheur (rapports distincts : %d)" % len(found))
    if found:
        ages = [now - t for t in found.values()]
        fresh = sum(1 for a in ages if a <= 2 * freq)
        print("  frais (âge ≤ 2 × fréquence) : %d — périmés : %d — âge médian : %d s" % (fresh, len(found) - fresh, int(statistics.median(ages))))
        buckets = [("≤ 2 h", 7200), ("≤ 24 h", 86400), ("≤ 7 j", 7 * 86400), ("≤ 30 j", 30 * 86400), ("≤ 1 an", 365 * 86400)]
        row, previous = [], -1
        for label, limit in buckets:
            row.append("%s : %d" % (label, sum(1 for a in ages if previous < a <= limit)))
            previous = limit
        row.append("plus ancien : %d" % sum(1 for a in ages if a > 365 * 86400))
        print("  répartition par âge : " + " ; ".join(row))
    else:
        print("  aucun rapport reçu")

    # 4. unknown addresses
    unknown = sorted(d for d in found if d not in known)
    print("\n[4] Adresses absentes de nos listes : %d sur %d" % (len(unknown), len(found)))
    onion = [d for d in unknown if urlsplit(d).hostname and urlsplit(d).hostname.endswith(".onion")]
    i2p = [d for d in unknown if urlsplit(d).hostname and urlsplit(d).hostname.endswith(".i2p")]
    print("  dont .onion : %d ; .i2p : %d ; réseau clair : %d" % (len(onion), len(i2p), len(unknown) - len(onion) - len(i2p)))

    # 5. D2 test on a sample
    print("\n[5] Test D2 sur un échantillon (connexion par le même chemin, REQ kind 2003 limite 1)")
    hidden = onion + i2p
    sample = random.sample(hidden, min(len(hidden), args.echantillon // 2))  # hidden services are always represented
    rest = [d for d in unknown if d not in sample]
    sample += random.sample(rest, min(args.echantillon - len(sample), len(rest)))
    tally = {"OK": 0, "sans NIP-35": 0, "auth": 0, "échec": 0}
    rows = []
    for i, url in enumerate(sample):
        if i:
            time.sleep(2)
        evs, state = query(url, proxy, {"kinds": [2003], "limit": 1}, connect_timeout=40, read_timeout=30, max_events=1)
        if state.startswith("error:") and not evs:
            verdict = "échec"
        elif evs:
            verdict = "OK"
        elif state == "auth":
            verdict = "auth"
        else:
            verdict = "sans NIP-35"
        tally[verdict] += 1
        rows.append((url[:48], verdict, state[6:70] if verdict == "échec" and state.startswith("error:") else ""))
    width = max([len(r[0]) for r in rows] + [6])
    print("  %-*s  %-11s  %s" % (width, "Relais", "État", "Cause"))
    for url, verdict, cause in rows:
        print(("  %-*s  %-11s  %s" % (width, url, verdict, cause)).rstrip())
    print("  Testés %d : " % len(sample) + " · ".join("%s %d" % kv for kv in tally.items() if kv[1]))

    # propositions waiting (read only)
    try:
        waiting = json.loads(Path("/var/lib/vercinggtorix/relay-proposals.json").read_text())
        print("\nPropositions déjà en attente dans le service : %d" % len(waiting))
    except (OSError, ValueError):
        print("\nPropositions déjà en attente dans le service : fichier absent (service sans passe terminée)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
