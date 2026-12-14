# SPDX-License-Identifier: GPL-3.0-or-later
"""Identities, NIP-49 encrypted keys, NIP-46 remote signers (bunker and QR). No display code."""

import json
import os
import re
import subprocess
import sys
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any, cast
from urllib.parse import urlencode

from .pubconfig import publication_settings, qr_relays, save_publication_settings
from .transport import nostr_socket

NIP49_ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def nip49_polymod(values: list) -> int:
    """Bech32 checksum polynomial."""
    chk = 1
    for v in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            if (top >> i) & 1:
                chk ^= g
    return chk


def nip49_bits(values: Any, old: int, new: int, pad: bool) -> list:
    """Regroups bit fields (bech32 conversion)."""
    acc = bits = 0
    out = []
    for v in values:
        acc = (acc << old) | v
        bits += old
        while bits >= new:
            bits -= new
            out.append((acc >> bits) & ((1 << new) - 1))
        acc &= (1 << bits) - 1
    if pad and bits:
        out.append(acc << (new - bits))
    elif not pad and (bits >= old or acc):
        raise ValueError("Padding invalide")
    return out


def nip49_encode(raw: bytes) -> str:
    """Encodes raw bytes as ncryptsec (bech32)."""
    hrp = "ncryptsec"
    prefix = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    data = nip49_bits(raw, 8, 5, True)
    check = nip49_polymod(prefix + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(NIP49_ALPHABET[v] for v in data + [(check >> 5 * (5 - i)) & 31 for i in range(6)])


def nip49_decode(value: str) -> bytes:
    """Decodes an ncryptsec string to raw bytes."""
    hrp = "ncryptsec"
    if not value.startswith(hrp + "1") or len(value) != 162:
        raise ValueError("Format ncryptsec invalide")
    data = [NIP49_ALPHABET.index(c) for c in value[len(hrp) + 1 :]]
    if nip49_polymod([ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + data) != 1:
        raise ValueError("Somme de contrôle invalide")
    raw = bytes(nip49_bits(data[:-6], 5, 8, False))
    if len(raw) != 91 or raw[0] != 2 or not 1 <= raw[1] <= 18 or raw[42] not in (0, 1, 2):
        raise ValueError("NIP-49 non pris en charge (coût maximum 18)")
    return raw


def nip49_crypt(secret: str, password: str, encrypt: bool) -> str:
    """Encrypts or decrypts a secret key with a password (NIP-49)."""
    import ctypes as c
    import ctypes.util
    import hashlib

    lib = None
    for candidate in dict.fromkeys(
        filter(None, (ctypes.util.find_library("sodium"), "libsodium.so.26", "libsodium.so.23"))
    ):
        try:
            lib = c.CDLL(candidate)
            break
        except OSError:
            continue
    if lib is None:
        raise RuntimeError("libsodium introuvable : relancer ./vercinggtorix.sh install pour vérifier les dépendances.")
    if lib.sodium_init() < 0:
        raise RuntimeError("libsodium indisponible")
    if not password:
        raise ValueError("Phrase secrète vide")
    if encrypt:
        raw = bytes.fromhex(secret)
        salt = os.urandom(16)
        nonce = os.urandom(24)
        ad = b"\x02"
        cost = 16
    else:
        raw = nip49_decode(secret)
        cost = raw[1]
        salt = raw[2:18]
        nonce = raw[18:42]
        ad = raw[42:43]
        raw = raw[43:]
    key = hashlib.scrypt(
        unicodedata.normalize("NFKC", password).encode(),
        salt=salt,
        n=1 << cost,
        r=8,
        p=1,
        dklen=32,
        maxmem=512 * 1024 * 1024,
    )
    out = c.create_string_buffer(48 if encrypt else 32)
    length = c.c_ulonglong()
    if encrypt:
        fn = lib.crypto_aead_xchacha20poly1305_ietf_encrypt
        fn.argtypes = [
            c.c_void_p,
            c.POINTER(c.c_ulonglong),
            c.c_char_p,
            c.c_ulonglong,
            c.c_char_p,
            c.c_ulonglong,
            c.c_void_p,
            c.c_char_p,
            c.c_char_p,
        ]
        rc = fn(out, c.byref(length), raw, len(raw), ad, len(ad), None, nonce, key)
    else:
        fn = lib.crypto_aead_xchacha20poly1305_ietf_decrypt
        fn.argtypes = [
            c.c_void_p,
            c.POINTER(c.c_ulonglong),
            c.c_void_p,
            c.c_char_p,
            c.c_ulonglong,
            c.c_char_p,
            c.c_ulonglong,
            c.c_char_p,
            c.c_char_p,
        ]
        rc = fn(out, c.byref(length), None, raw, len(raw), ad, len(ad), nonce, key)
    if rc != 0:
        raise ValueError("Phrase secrète incorrecte ou clé altérée")
    result = out.raw[: length.value]
    if encrypt:
        return nip49_encode(bytes([2, cost]) + salt + nonce + ad + result)
    return result.hex()


def new_encrypted_identity(password: str) -> str:
    """Creates a new key and returns it encrypted with the password (NIP-49)."""
    secret = provider_command("key", "generate")
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise ValueError("Clé générée invalide")
    return nip49_crypt(secret, password, True)


def encrypted_key_valid(secret: str) -> bool:
    """True when the text is a well-formed ncryptsec."""
    try:
        nip49_decode(secret)
        return True
    except (ValueError, TypeError):
        return False


SESSION_IDENTITY: dict = {}


def provider_path() -> str:
    """Path of the Nostr tool used to sign."""
    path = Path("/etc/vercinggtorix/publication-provider")
    if not path.is_file():
        raise RuntimeError("Fournisseur Nostr non configuré : relancer ./vercinggtorix.sh install.")
    provider = path.read_text().strip()
    if not Path(provider).is_absolute() or not os.access(provider, os.X_OK):
        raise RuntimeError("Fournisseur Nostr non exécutable : relancer ./vercinggtorix.sh install.")
    return provider


def provider_command(*args: str, data: str | None = None) -> str:
    """Runs the Nostr tool with arguments and returns its output; the secret is passed on stdin only."""
    provider = provider_path()
    env = {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")}
    try:
        return subprocess.check_output(
            [provider, *args],
            input=data if data is not None else "",
            env=env,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=30,
        ).strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Fournisseur Nostr : {' '.join(args)} a échoué (code {exc.returncode}).") from None


def sign_with_prompt(executable: str, event: dict, secret: str, env: dict, timeout: int = 180) -> Any:
    # Separate controlling terminal for nak's hidden prompt; JSON stays on stdin/stdout.
    """Signs an event with the tool, waiting for the approval of the signer."""
    import errno
    import pty
    import select
    import termios
    import threading
    import time

    master, slave = pty.openpty()
    child = None
    result: dict[str, Any] = {}
    launcher = "import os,fcntl,termios,sys; fcntl.ioctl(2,termios.TIOCSCTTY,0); os.execv(sys.argv[1],sys.argv[1:])"
    try:
        child = subprocess.Popen(
            [sys.executable, "-c", launcher, executable, "--prompt-sec", "event"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=slave,
            env=env,
            start_new_session=True,
        )

        def exchange() -> None:
            try:
                result["out"] = child.communicate(json.dumps(event).encode())[0]
            except Exception:
                result["error"] = True

        worker = threading.Thread(target=exchange, daemon=True)
        worker.start()
        deadline = time.monotonic() + timeout
        prompted = False
        while child.poll() is None:
            if time.monotonic() >= deadline:
                raise RuntimeError("Délai dépassé : invite sécurisée ou signature nak.")
            if select.select([master], [], [], 0.1)[0]:
                try:
                    os.read(master, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
            if not prompted and not (termios.tcgetattr(slave)[3] & termios.ECHO):
                os.write(master, secret.encode() + b"\r")
                prompted = True
        worker.join(timeout=5)
        if not prompted or child.returncode or "out" not in result:
            raise RuntimeError("Signature nak échouée : vérifier la prise en charge de --prompt-sec.")
        return json.loads(result["out"])
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.wait()
        os.close(master)
        os.close(slave)


def validate_bunker(uri: str) -> str:
    """Validates a bunker:// address and returns its normalised form."""
    from urllib.parse import parse_qs, urlsplit

    if len(uri) > 8192 or any(ord(c) < 33 or ord(c) == 127 for c in uri):
        raise ValueError("URI bunker invalide.")
    u = urlsplit(uri)
    if u.scheme != "bunker" or not re.fullmatch(r"[a-f0-9]{64}", u.netloc) or u.path or u.fragment:
        raise ValueError("URI bunker invalide.")
    q = parse_qs(u.query)
    relays = q.get("relay", [])
    if not relays:
        raise ValueError("Aucun relais NIP-46 dans l’URI.")
    for relay in relays:
        r = urlsplit(relay)
        if r.scheme != "wss" or not r.hostname or r.username or r.password or r.fragment:
            raise ValueError("Relais NIP-46 : WSS requis.")
    return uri


def verify_signed(event: dict, signed: dict, author: str | None = None) -> dict:
    """Checks the identifier, the signature and the author of a signed event."""
    if (
        not isinstance(signed, dict)
        or any(signed.get(k) != v for k, v in event.items())
        or not re.fullmatch(r"[a-f0-9]{64}", signed.get("pubkey", ""))
        or not re.fullmatch(r"[a-f0-9]{64}", signed.get("id", ""))
        or not re.fullmatch(r"[a-f0-9]{128}", signed.get("sig", ""))
    ):
        raise ValueError("Événement signé incohérent.")
    if author and signed["pubkey"] != author:
        raise ValueError("Le signataire a changé d’identité.")
    provider_command("verify", data=json.dumps(signed) + "\n")
    return signed


class RemoteSigner:
    """One nak process per connection, so the NIP-46 client key and approval remain stable."""

    def __init__(self, uri: str) -> None:
        import atexit
        import threading

        self.pubkey = None
        self.lock = threading.Lock()
        env = {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")}
        env["NOSTR_SECRET_KEY"] = validate_bunker(uri)
        env["NOSTR_CLIENT_KEY"] = provider_command("key", "generate")
        if not re.fullmatch(r"[a-f0-9]{64}", env["NOSTR_CLIENT_KEY"]):
            raise ValueError("Clé de transport invalide.")
        self.child = subprocess.Popen(
            [provider_path(), "event"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            bufsize=0,
            start_new_session=True,
        )
        atexit.register(self.close)

    def close(self) -> None:
        """Stops the signer process."""
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
        for f in (self.child.stdin, self.child.stdout):
            if f:
                f.close()

    def sign(self, event: dict, timeout: int = 180) -> dict:
        """Signs an event through the signer process; fails after timeout seconds."""
        import select
        import time

        with self.lock:
            child_stdin = cast(IO[bytes], self.child.stdin)
            child_stdout = cast(IO[bytes], self.child.stdout)
            try:
                if self.child.poll() is not None:
                    raise RuntimeError("Connexion Amber fermée ; reconnecter le signataire.")
                payload = json.dumps(event, ensure_ascii=False).encode() + b"\n"
                # Bound writes as well as reads; a signer that never connects must not block the UI.
                os.set_blocking(child_stdin.fileno(), False)
                deadline = time.monotonic() + timeout
                while payload:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Délai dépassé : connexion Amber.")
                    if select.select([], [child_stdin], [], 1)[1]:
                        try:
                            payload = payload[os.write(child_stdin.fileno(), payload) :]
                        except BlockingIOError:
                            pass
                deadline = time.monotonic() + timeout
                data = bytearray()
                while time.monotonic() < deadline:
                    if not select.select([child_stdout], [], [], min(1, max(0, deadline - time.monotonic())))[0]:
                        continue
                    chunk = os.read(child_stdout.fileno(), 65536)
                    if not chunk:
                        raise RuntimeError("Signature distante refusée ou connexion fermée.")
                    data.extend(chunk)
                    if len(data) > 16 * 1024 * 1024:
                        raise ValueError("Réponse du signataire trop volumineuse.")
                    if b"\n" in data:
                        signed = verify_signed(event, json.loads(data), self.pubkey)
                        self.pubkey = signed["pubkey"]
                        return signed
                raise RuntimeError("Délai dépassé : vérifier la connexion et les autorisations dans Amber.")
            except Exception:
                self.close()
                raise


def clear_session() -> None:
    """Forgets the identity of the session and closes its remote signer."""
    remote = SESSION_IDENTITY.get("remote")
    if remote:
        remote.close()
    SESSION_IDENTITY.clear()


def connect_remote(uri: str, auth_notice: Any = None, notify: Callable[[str], Any] | None = None) -> "QRSigner":
    """Connects a NIP-46 bunker; notify receives a notice about the persistence of the session."""
    remote = QRSigner.from_bunker(uri, auth_notice=auth_notice)
    activate_qr(remote, notify)
    return remote


def dismiss_identity_result(screen: Any, result: Any, mode: Any = None) -> None:
    """Do not return Textual's AwaitComplete from a screen-result callback."""
    if result:
        screen.dismiss(mode if mode is not None else result)


def qr_dependencies() -> bool:
    """Checks that the QR code libraries are present."""
    try:
        import qrcode  # type: ignore[import-untyped]
        import websocket

        return callable(websocket.create_connection) and callable(qrcode.QRCode)
    except ImportError:
        return False


def qr_uri(pubkey: str, relay: Any, secret: str) -> str:
    """Builds the nostrconnect:// address of a QR connection."""
    return (
        "nostrconnect://"
        + pubkey
        + "?"
        + urlencode(
            [("relay", r) for r in qr_relays(relay)]
            + [("secret", secret), ("name", "VercinGGtoriX"), ("perms", "sign_event:2003,sign_event:5")]
        )
    )


def qr_matrix(uri: str, compact: bool = False) -> list:
    """Matrix of modules of the QR code of an address."""
    import qrcode

    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_L if compact else qrcode.constants.ERROR_CORRECT_M, border=4
    )
    qr.add_data(uri)
    qr.make(fit=True)
    return qr.get_matrix()


def qr_cells(uri: str, matrix: list | None = None) -> list:
    """Rows of (upper, lower) module pairs of the QR code, two matrix rows per text line; the display colours them."""
    matrix = [list(row) for row in (matrix if matrix is not None else qr_matrix(uri))]
    if len(matrix) % 2:
        matrix.append([False] * len(matrix[0]))
    return [list(zip(matrix[i], matrix[i + 1])) for i in range(0, len(matrix), 2)]


def qr_fit(uri: str, width: int, height: int) -> list | None:
    """First QR matrix that fits the given size, or None."""
    for compact in (False, True):
        matrix = qr_matrix(uri, compact)
        if len(matrix[0]) <= width and (len(matrix) + 1) // 2 <= height:
            return matrix
    return None


class QRSigner:
    """NIP-46 remote signer paired by QR code: pairing, signing requests, and persistence of the session."""

    def __init__(self, relay: Any, cancel: Any = None, auth_notice: Any = None) -> None:
        import secrets
        import threading
        import time

        self.cancel = cancel or threading.Event()
        self.lock = threading.Lock()
        self.secret_key = provider_command("key", "generate")
        self.client = provider_command("key", "public", data=self.secret_key + "\n")
        if not re.fullmatch(r"[a-f0-9]{64}", self.secret_key) or not re.fullmatch(r"[a-f0-9]{64}", self.client):
            raise ValueError("Clé de transport invalide.")
        self.token = secrets.token_urlsafe(16)
        self.relays = qr_relays(relay)
        self.connections: dict = {}
        self.diagnostics: list = []
        self.uri = ""
        self.pubkey: Any = None
        self.peer: Any = None
        self.sock = None
        self.paired = False
        self.persistent = False
        self.auth_notice = auth_notice or (
            lambda url: print(
                "Authentification externe : " + url + " (ouvrir manuellement ; attente de la réponse Amber)",
                file=sys.stderr,
            )
        )
        self.sub = secrets.token_hex(12)
        self.created = int(time.time())

    def close_connections(self) -> None:
        """Closes the connections to the relays; the session itself stays open."""
        # A session identity and an individual WebSocket have different lifetimes.
        for state in list(self.connections.values()):
            try:
                state["sock"].close(timeout=1)
            except Exception:
                pass
        self.connections.clear()

    def close(self, revoke: bool = False) -> Any:
        """Ends the session; a revoked or non-persistent one also logs out at the signer."""
        # Best effort protocol logout; never retain an unencrypted transport key on logout.
        if self.paired and self.secret_key and (revoke or not self.persistent) and self.lock.acquire(timeout=1):
            try:
                self.open_relays()
                if self.request("logout", [], timeout=5) == "ack":
                    self.logout_result = "ack"
                else:
                    self.logout_result = "non confirmé"
            except Exception:
                self.logout_result = "non confirmé"
            finally:
                self.lock.release()
        self.cancel.set()
        self.close_connections()
        self.paired = False
        self.secret_key = ""
        self.token = ""
        self.uri = ""
        return getattr(self, "logout_result", "non envoyé")

    def crypto(self, operation: str, peer: str, data: str) -> str:
        """Encrypts or decrypts a NIP-46 payload for a peer, with the provider (operation: encrypt or decrypt)."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")}
        env["NOSTR_SECRET_KEY"] = self.secret_key
        try:
            return subprocess.check_output(
                [provider_path(), operation, "--p", peer],
                input=data,
                text=True,
                env=env,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).strip()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ValueError("Chiffrement NIP-44 impossible.") from None

    def send(self, state: Any, message: Any) -> None:
        """Sends a message to a relay; fails when the pairing was cancelled."""
        if self.cancel.is_set():
            raise InterruptedError("Appairage annulé.")
        state["sock"].send(json.dumps(message, separators=(",", ":")))

    def subscribe(self, state: Any) -> None:
        """Subscribes to the NIP-46 replies addressed to the client key."""
        self.send(state, ["REQ", self.sub, {"kinds": [24133], "#p": [self.client], "since": self.created - 60}])

    def drop(self, relay: Any, reason: str) -> None:
        """Forgets a connection to a relay, with the reason."""
        state = self.connections.pop(relay, None)
        if state:
            try:
                state["sock"].close(timeout=1)
            except Exception:
                pass
        self.diagnostics.append(relay + " : " + reason)

    def receive(self, deadline: float, match: Any, initial: bool = False) -> Any:
        """Waits for a message that matches, until the deadline."""
        import time

        import websocket

        while time.monotonic() < deadline:
            if self.cancel.is_set():
                raise InterruptedError("Appairage annulé.")
            if not self.connections:
                raise RuntimeError("Aucun relais NIP-46 disponible. " + " ; ".join(self.diagnostics))
            for relay, state in list(self.connections.items()):
                if state["ready"] and initial:
                    continue
                try:
                    raw = state["sock"].recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except (OSError, websocket.WebSocketException) as exc:
                    self.drop(relay, type(exc).__name__)
                    continue
                if not raw:
                    self.drop(relay, "connexion interrompue")
                    continue
                if len(raw) > 1024 * 1024:
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, list) or not msg:
                    continue
                if msg[0] == "AUTH" and len(msg) == 2 and isinstance(msg[1], str):
                    event = {
                        "kind": 22242,
                        "content": "",
                        "tags": [["relay", relay], ["challenge", msg[1]]],
                        "created_at": int(time.time()),
                    }
                    signed = sign_with_prompt(
                        provider_path(),
                        event,
                        self.secret_key,
                        {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")},
                        timeout=15,
                    )
                    verify_signed(event, signed, self.client)
                    state["auth_id"] = signed["id"]
                    state["authenticated"] = False
                    self.send(state, ["AUTH", signed])
                    continue
                if msg[0] == "OK" and len(msg) >= 4 and msg[1] == state.get("auth_id"):
                    if msg[2] is not True:
                        self.drop(relay, "AUTH refusée : " + str(msg[3])[:180])
                        continue
                    state["authenticated"] = True
                    if state.get("retry_sub"):
                        state["retry_sub"] = False
                        self.subscribe(state)
                    if state.get("retry_event"):
                        self.send(state, ["EVENT", state.pop("retry_event")])
                    continue
                if msg[0] == "CLOSED" and len(msg) >= 3 and msg[1] == self.sub:
                    reason = str(msg[2])
                    if reason.startswith("auth-required:") and not state.get("sub_retried"):
                        state["sub_retried"] = True
                        state["retry_sub"] = True
                        if state.get("authenticated"):
                            state["retry_sub"] = False
                            self.subscribe(state)
                        continue
                    self.drop(relay, "abonnement refusé : " + reason[:180])
                    continue
                if (
                    msg[0] == "OK"
                    and len(msg) >= 4
                    and state.get("event")
                    and msg[1] == state["event"]["id"]
                    and msg[2] is not True
                ):
                    reason = str(msg[3])
                    if reason.startswith("auth-required:") and not state.get("event_retried"):
                        state["event_retried"] = True
                        if state.get("authenticated"):
                            self.send(state, ["EVENT", state["event"]])
                        else:
                            state["retry_event"] = state["event"]
                    else:
                        self.drop(relay, "événement refusé : " + reason[:180])
                    continue
                if msg[0] == "EOSE" and len(msg) > 1 and msg[1] == self.sub:
                    state["ready"] = True
                    continue
                if initial or msg[0] != "EVENT" or len(msg) != 3 or msg[1] != self.sub:
                    continue
                ev = msg[2]
                if (
                    not isinstance(ev, dict)
                    or ev.get("kind") != 24133
                    or not isinstance(ev.get("tags"), list)
                    or ["p", self.client] not in ev["tags"]
                ):
                    continue
                peer = ev.get("pubkey", "")
                if (
                    not isinstance(peer, str)
                    or not re.fullmatch(r"[a-f0-9]{64}", peer)
                    or (self.peer and peer != self.peer)
                ):
                    continue
                try:
                    provider_command("verify", data=json.dumps(ev) + "\n")
                    payload = json.loads(self.crypto("decrypt", peer, ev["content"]))
                except (ValueError, RuntimeError, KeyError):
                    continue
                if isinstance(payload, dict) and match and match(payload):
                    return peer, payload
            if initial and self.connections and all(s["ready"] for s in self.connections.values()):
                return
        if initial:
            for relay, state in list(self.connections.items()):
                if not state["ready"]:
                    self.drop(relay, "abonnement non confirmé")
            if self.connections:
                return
        raise RuntimeError("Délai dépassé : vérifier Amber et les relais. " + " ; ".join(self.diagnostics))

    def request(self, method: str, params: Any, timeout: int = 180) -> Any:
        """Sends a NIP-46 request and returns its result; fails after timeout seconds."""
        import secrets
        import time

        import websocket

        request_id = secrets.token_hex(16)
        body = {"id": request_id, "method": method, "params": params}
        event = {
            "kind": 24133,
            "content": self.crypto("encrypt", self.peer, json.dumps(body, separators=(",", ":"))),
            "tags": [["p", self.peer]],
            "created_at": int(time.time()),
        }
        signed = sign_with_prompt(
            provider_path(),
            event,
            self.secret_key,
            {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")},
            timeout=15,
        )
        verify_signed(event, signed, self.client)
        for relay, state in list(self.connections.items()):
            state["event"] = signed
            state["event_retried"] = False
            state.pop("retry_event", None)
            try:
                self.send(state, ["EVENT", signed])
            except (OSError, websocket.WebSocketException) as exc:
                self.drop(relay, type(exc).__name__)
        deadline = time.monotonic() + timeout
        while True:
            _, reply = self.receive(deadline, lambda x: x.get("id") == request_id)
            if reply.get("result") == "auth_url":
                from urllib.parse import urlsplit

                url = reply.get("error", "")
                if not isinstance(url, str) or len(url) > 4096 or any(ord(c) < 33 or ord(c) == 127 for c in url):
                    raise ValueError("URL d’authentification invalide")
                u = urlsplit(url)
                if u.scheme != "https" or not u.hostname or u.username or u.password:
                    raise ValueError("Authentification externe : URL HTTPS requise")
                self.auth_notice(url)
                continue  # same request ID, no retransmission
            if reply.get("error"):
                raise RuntimeError("Le signataire a refusé la demande ou signalé une erreur.")
            return reply.get("result")

    def open_relays(self) -> None:
        """Connects to the relays of the session."""
        import secrets
        import time

        if self.cancel.is_set() or not self.secret_key:
            raise RuntimeError("Session Amber fermée ; refaire l’appairage.")
        self.close_connections()
        self.diagnostics = []
        self.sub = secrets.token_hex(12)
        self.created = int(time.time())
        for relay in self.relays:
            if self.cancel.is_set():
                raise InterruptedError("Appairage annulé.")
            try:
                sock = nostr_socket(relay, timeout=5)
                state = {"sock": sock, "ready": False}
                self.connections[relay] = state
                sock.settimeout(0.3)
                self.subscribe(state)
            except Exception as exc:
                self.drop(relay, type(exc).__name__ + " : " + str(exc)[:180])
        self.receive(time.monotonic() + 15, None, initial=True)

    def switch_relays(self) -> None:
        """Asks the signer for its relays and keeps them."""
        try:
            result = self.request("switch_relays", [], timeout=5)
            if result in (None, "null", ""):
                return
            if isinstance(result, str):
                result = json.loads(result)
            if not isinstance(result, list):
                raise ValueError("Liste de relais NIP-46 invalide")
            new = qr_relays(result)
            if new == self.relays:
                return
            self.relays = new
            self.open_relays()
        except (RuntimeError, ValueError, OSError):
            if not self.connections:
                self.open_relays()

    @classmethod
    def restore(cls, record: dict, auth_notice: Any = None, offline: bool = False) -> "QRSigner":
        """Rebuilds a signer from a saved session record."""
        remote = cls(record["relays"], auth_notice=auth_notice)
        try:
            if "transport_key" not in record:
                raise ValueError("Ancienne session chiffrée : effacer localement puis refaire l’appairage Amber.")
            remote.secret_key = record["transport_key"]
            if not isinstance(remote.secret_key, str) or not re.fullmatch(r"[a-f0-9]{64}", remote.secret_key):
                raise ValueError("Clé de transport invalide.")
            remote.client = provider_command("key", "public", data=remote.secret_key + "\n")
            remote.peer = record["peer"]
            remote.pubkey = record["pubkey"]
            if not all(re.fullmatch(r"[a-f0-9]{64}", v) for v in (remote.client, remote.peer, remote.pubkey)):  # type: ignore[arg-type]
                raise ValueError("Session distante invalide")
            if remote.client != record["client"]:
                raise ValueError("Clé de transport incohérente")
            remote.paired = True
            remote.persistent = True
            if offline:
                return remote
            remote.open_relays()
            if remote.request("get_public_key", []) != remote.pubkey:
                raise ValueError("Le signataire a changé d’identité")
            remote.switch_relays()
            remote.paired = True
            remote.persistent = True
            remote.close_connections()
            return remote
        except BaseException:
            remote.close()
            raise

    @classmethod
    def from_bunker(cls, uri: str, auth_notice: Any = None) -> "QRSigner":
        """Builds a signer from a bunker address."""
        import secrets
        import time
        from urllib.parse import parse_qs, urlsplit

        u = urlsplit(validate_bunker(uri))
        query = parse_qs(u.query)
        remote = cls(query["relay"], auth_notice=auth_notice)
        try:
            remote.peer = u.netloc
            remote.open_relays()
            ack = remote.request(
                "connect",
                [
                    remote.peer,
                    query.get("secret", [""])[0],
                    "sign_event:2003,sign_event:5",
                    json.dumps({"name": "VercinGGtoriX"}),
                ],
            )
            if ack not in ("ack", query.get("secret", [""])[0]) or not ack:
                raise ValueError("Connexion bunker non confirmée.")
            remote.pubkey = remote.request("get_public_key", [])
            if not isinstance(remote.pubkey, str) or not re.fullmatch(r"[a-f0-9]{64}", remote.pubkey):
                raise ValueError("Clé publique distante invalide.")
            remote.sign(
                {
                    "kind": 2003,
                    "content": "VercinGGtoriX — vérification locale " + secrets.token_hex(16),
                    "tags": [],
                    "created_at": int(time.time()),
                }
            )
            remote.switch_relays()
            remote.paired = True
            remote.close_connections()
            return remote
        except BaseException:
            remote.close()
            raise

    def pair(self, ready: Any) -> "QRSigner":
        """Pairs with the signer: shows the pairing address and waits for the approval."""
        import secrets
        import time

        try:
            self.open_relays()
            self.relays = list(self.connections)  # Amber only knows the relays advertised in the QR.
            self.uri = qr_uri(self.client, self.relays, self.token)
            ready(self.uri)
            self.peer, _ = self.receive(
                time.monotonic() + 180, lambda x: x.get("result") == self.token and not x.get("error")
            )
            self.token = ""
            self.uri = ""
            pub = self.request("get_public_key", [])
            if not isinstance(pub, str) or not re.fullmatch(r"[a-f0-9]{64}", pub):
                raise ValueError("Clé publique distante invalide.")
            self.pubkey = pub
            self.sign(
                {
                    "kind": 2003,
                    "content": "VercinGGtoriX — vérification locale " + secrets.token_hex(16),
                    "tags": [],
                    "created_at": int(time.time()),
                }
            )
            self.switch_relays()
            self.paired = True
            self.close_connections()
            return self
        except BaseException:
            self.close()
            raise

    def sign(self, event: dict, timeout: int = 180) -> dict:
        """Asks the signer to sign an event."""
        with self.lock:
            if self.cancel.is_set() or not self.secret_key:
                raise RuntimeError("Session Amber fermée ; refaire l’appairage.")
            if not self.paired:
                # The initial challenge uses the subscription established during pairing.
                result = self.request(
                    "sign_event", [json.dumps(event, separators=(",", ":"), ensure_ascii=False)], timeout
                )
                return verify_signed(event, json.loads(result), self.pubkey)
            try:
                # No idle sockets between requests: relays may close idle TCP connections
                # or expect WebSocket pongs. Renew subscriptions with the same client key,
                # not a new account or a new connection approval in Amber.
                self.open_relays()
                result = self.request(
                    "sign_event", [json.dumps(event, separators=(",", ":"), ensure_ascii=False)], timeout
                )
                return verify_signed(event, json.loads(result), self.pubkey)
            except Exception as exc:
                # Don't silently resend a signature request with an uncertain result.
                # Preserve the authenticated session for a deliberate user retry.
                if isinstance(exc, (OSError, RuntimeError)):
                    raise RuntimeError(
                        str(exc) + " — Session Amber conservée ; réessayer la signature ou reconnecter Amber."
                    ) from None
                raise
            finally:
                self.close_connections()


REMOTE_EPHEMERAL_CHOICE = False  # True during an explicit « Session éphémère » login: nothing is written


def persist_new_remote(remote: Any) -> str:
    """A new NIP-46 connection is kept by default (setting `remote_persistent_default`, true unless changed): leaving the
    application no longer logs it out. Nothing is done when another session is already saved. Returns a message on failure."""
    cfg = publication_settings()
    if (
        REMOTE_EPHEMERAL_CHOICE
        or getattr(remote, "persistent", False)
        or not cfg.get("remote_persistent_default", True)
        or cfg.get("remote_session")
    ):
        return ""
    try:
        save_remote_session()
    except Exception as exc:
        return "Session distante non conservée : " + identity_error(exc)
    return ""


def activate_qr(remote: Any, notify: Callable[[str], Any] | None = None) -> str:
    """Makes a paired QR signer the identity of the session; returns a notice or an empty text."""
    import atexit

    atexit.register(remote.close)
    clear_session()
    SESSION_IDENTITY.update(mode="3", npub=remote.pubkey, remote=remote)
    notice = persist_new_remote(remote)
    if notice and notify:
        notify(notice)
    return notice


def save_remote_session() -> None:
    """Keeps the remote session across restarts (encrypted, mode 0600)."""
    remote = SESSION_IDENTITY.get("remote")
    if not isinstance(remote, QRSigner) or not remote.paired or not remote.secret_key:
        raise ValueError("Aucune session distante active.")
    cfg = publication_settings()
    cfg["remote_session"] = {
        "transport_key": remote.secret_key,
        "client": remote.client,
        "peer": remote.peer,
        "pubkey": remote.pubkey,
        "relays": list(remote.relays),
    }
    cfg["remote_autostart"] = True
    save_publication_settings(cfg)
    remote.persistent = True


def restore_remote_session(auth_notice: Any = None, notify: Callable[[str], Any] | None = None) -> Any:
    """Reconnects the kept remote session."""
    cfg = publication_settings()
    if not cfg.get("remote_session"):
        raise ValueError("Aucune session distante enregistrée.")
    remote = QRSigner.restore(cfg["remote_session"], auth_notice)
    activate_qr(remote, notify)
    cfg["remote_autostart"] = True
    cfg["remote_session"]["relays"] = list(remote.relays)
    save_publication_settings(cfg)
    return remote


def revoke_remote_session() -> Any:
    """Revokes and forgets the kept remote session."""
    cfg = publication_settings()
    record = cfg.get("remote_session")
    remote = SESSION_IDENTITY.get("remote")
    # If stored and active are different, revoke the stored one explicitly.
    if record and (not isinstance(remote, QRSigner) or remote.client != record["client"]):
        try:
            remote = QRSigner.restore(record, offline=True)
        except Exception:
            raise RuntimeError(
                "Session enregistrée non accessible ; utiliser l’effacement local ou révoquer dans Amber."
            ) from None
    if not isinstance(remote, QRSigner):
        raise ValueError("Aucune session distante.")
    result = remote.close(revoke=True)
    if SESSION_IDENTITY.get("remote") is remote:
        SESSION_IDENTITY.clear()
    if record and record["client"] == remote.client:  # type: ignore[union-attr]
        cfg.pop("remote_session", None)
        save_publication_settings(cfg)
    return result


def public_identity(secret: str) -> str:
    """Public key (npub) of a secret key."""
    pub = provider_command("key", "public", data=secret + "\n")
    if not re.fullmatch(r"[a-f0-9]{64}", pub):
        raise ValueError("Clé publique invalide")
    hrp = "npub"
    prefix = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    data = nip49_bits(bytes.fromhex(pub), 8, 5, True)
    check = nip49_polymod(prefix + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(NIP49_ALPHABET[v] for v in data + [(check >> 5 * (5 - i)) & 31 for i in range(6)])


def generate_session() -> dict:
    """Creates an ephemeral identity for the session."""
    secret = provider_command("key", "generate")
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise ValueError("Clé générée invalide")
    return {"secret": secret, "npub": public_identity(secret), "mode": "1"}


def identity_registry(cfg: dict) -> dict:
    """Identities known in the settings."""
    import time

    registry = cfg.setdefault("identities", {})
    if cfg.get("identity"):
        registry.setdefault(
            "Identité précédente", {"encrypted": cfg["identity"], "expires": cfg.get("identity_expires"), "npub": ""}
        )
        cfg.pop("identity", None)
        cfg.pop("identity_expires", None)
        cfg.setdefault("active_identity", "Identité précédente")
    for name in list(registry):
        if registry[name].get("expires") and registry[name]["expires"] <= time.time():
            del registry[name]
    if cfg.get("active_identity") not in registry:
        cfg.pop("active_identity", None)
        cfg["default_identity"] = "1"
    return registry


def active_encrypted(cfg: dict) -> str:
    """Encrypted key of the active identity."""
    return identity_registry(cfg).get(cfg.get("active_identity"), {}).get("encrypted", "")


def remember_identity(cfg: dict, name: str, encrypted: str, npub: str, days: str) -> None:
    """Registers an identity (unique name, duration in days) and makes it the active one."""
    import time

    if not name.strip() or name in identity_registry(cfg):
        raise ValueError("Nom vide ou déjà utilisé")
    if not days.isdecimal():
        raise ValueError("Durée invalide")
    cfg["identities"][name] = {
        "encrypted": encrypted,
        "npub": npub,
        "expires": time.time() + int(days) * 86400 if int(days) else None,
    }
    cfg["active_identity"] = name
    cfg["default_identity"] = "2"
    cfg["remote_autostart"] = False
    save_publication_settings(cfg)


def identity_error(exc: BaseException) -> str:
    """Message for a person for an identity error, without secret."""
    if isinstance(exc, OSError):
        return f"{type(exc).__name__} : {exc.strerror or 'erreur système'}" + (
            f" ({exc.filename})" if exc.filename else ""
        )
    if isinstance(exc, (ValueError, RuntimeError)):
        return str(exc)
    if isinstance(exc, subprocess.TimeoutExpired):
        return "Délai dépassé du fournisseur Nostr."
    return type(exc).__name__


def identity_blocker(action: str, kind: str, active: bool) -> str:
    """Why this button of the identity screen cannot apply to the selected line; empty when it can."""
    if action == "identity-select":
        if not kind:
            return "Connexion : aucune identité sélectionnée dans la liste."
        if active:
            return "Connexion : cette identité est déjà la session active."
    if action == "identity-logout" and not active:
        return "Déconnexion : l’identité sélectionnée n’est pas la session active."
    if action == "identity-remember" and (not active or kind not in ("temporary", "remote-temporary")):
        return "Conserver : ne s’applique qu’à la session active provisoire (éphémère, ou Amber non enregistrée)."
    if action == "identity-revoke" and kind != "remote-saved":
        return "Révoquer : ne s’applique qu’à une session Amber enregistrée."
    return ""


def session_unsaved(session: dict, cfg: dict) -> bool:
    """True when the session holds a local key that no stored identity keeps (it dies with the session)."""
    if session.get("mode") != "1" or not session.get("secret"):
        return False
    return not any(entry.get("npub") == session.get("npub") for entry in identity_registry(cfg).values())


def identity_inventory(cfg: dict, session: dict, profiles: dict) -> tuple:
    """Lists the identities (session, saved, remote) with their profile names."""
    registry = identity_registry(cfg)
    entries = {}
    selected = None

    def add(key: str, kind: str, label: str, active: bool = False, name: str | None = None) -> None:
        nonlocal selected
        entries[key] = {"kind": kind, "label": label, "active": active, "name": name}
        if active:
            selected = key

    mode = session.get("mode")
    for i, (name, record) in enumerate(registry.items()):
        active = (
            mode == "1"
            and bool(session.get("secret"))
            and session.get("npub") == record.get("npub")
            and bool(record.get("npub"))
        )
        add("local:" + str(i), "local", name + " — " + ("connectée" if active else "verrouillée"), active, name)
    remote = session.get("remote")
    saved = cfg.get("remote_session") or {}
    active_remote = mode == "3" and bool(remote) and bool(getattr(remote, "paired", False))
    if saved:
        active = active_remote and getattr(remote, "client", None) == saved.get("client")
        pub = saved.get("pubkey", "")
        add(
            "remote-saved",
            "remote-saved",
            "Distant persistant — "
            + (profiles.get(pub) or pub[:16])
            + " — "
            + ("connecté" if active else "enregistré"),
            active,
        )
    if active_remote and (not saved or getattr(remote, "client", None) != saved.get("client")):
        pub = session.get("npub", "")
        add(
            "remote-temporary",
            "remote-temporary",
            "Distant temporaire — " + (profiles.get(pub) or pub[:16]) + " — connecté",
            True,
        )
    if mode == "1" and session.get("secret") and selected is None:
        pub = session.get("npub", "")
        add("temporary", "temporary", (session.get("label") or "Éphémère") + " — " + pub[:16] + " — connectée", True)
    if selected is None and saved and cfg.get("remote_autostart", True):
        selected = "remote-saved"
    return entries, selected or next(iter(entries), "none")


__all__ = [
    "NIP49_ALPHABET",
    "REMOTE_EPHEMERAL_CHOICE",
    "SESSION_IDENTITY",
    "QRSigner",
    "RemoteSigner",
    "activate_qr",
    "active_encrypted",
    "clear_session",
    "connect_remote",
    "dismiss_identity_result",
    "encrypted_key_valid",
    "generate_session",
    "identity_blocker",
    "identity_error",
    "identity_inventory",
    "identity_registry",
    "new_encrypted_identity",
    "nip49_bits",
    "nip49_crypt",
    "nip49_decode",
    "nip49_encode",
    "nip49_polymod",
    "persist_new_remote",
    "provider_command",
    "provider_path",
    "public_identity",
    "qr_cells",
    "qr_dependencies",
    "qr_fit",
    "qr_matrix",
    "qr_uri",
    "remember_identity",
    "restore_remote_session",
    "revoke_remote_session",
    "save_remote_session",
    "session_unsaved",
    "sign_with_prompt",
    "validate_bunker",
    "verify_signed",
]
