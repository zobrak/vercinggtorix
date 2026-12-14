# SPDX-License-Identifier: GPL-3.0-or-later
"""Network access for publication: Tor SOCKS endpoint and Nostr sockets. Tor is never bypassed."""

import socket
from pathlib import Path
from typing import Any


def tor_endpoint() -> tuple[str, int] | None:
    """SOCKS5 endpoint of Tor, or None when explicitly off; an unreadable setting is a refusal, Tor is never bypassed."""
    import ipaddress

    path = Path("/etc/vercinggtorix/tor-proxy")
    # Réglage absent ou illisible : jamais de connexion directe implicite.
    try:
        raw = path.read_text().strip()
    except OSError:
        raise ValueError(
            "Réglage Tor absent : relancer ./vercinggtorix.sh config (rubrique Tor). Aucune connexion sans réglage explicite."
        ) from None
    if raw == "off":
        return None
    host, sep, port_text = raw.rpartition(":")
    if not sep:
        raise ValueError("Configuration SOCKS5 invalide.")
    host = str(ipaddress.ip_address(host.strip("[]")))
    port = int(port_text)
    if not 1 <= port <= 65535:
        raise ValueError("Port SOCKS5 invalide.")
    return host, port


def tor_socket(host: str, port: int, timeout: int = 10) -> socket.socket:
    """Opens a TCP connection to host:port through Tor."""
    import secrets
    import socket

    endpoint = tor_endpoint()
    if not endpoint:
        raise RuntimeError("Proxy Tor non configuré.")
    sock = socket.create_connection(endpoint, timeout=timeout)

    def read(n: int) -> bytes:
        data = b""
        while len(data) < n:
            part = sock.recv(n - len(data))
            if not part:
                raise ConnectionError("Réponse SOCKS5 tronquée")
            data += part
        return data

    try:
        sock.sendall(b"\x05\x01\x02")
        if read(2) != b"\x05\x02":
            raise ConnectionError("Méthode SOCKS5 authentifiée refusée")
        user = b"<torS0X>0"
        password = secrets.token_hex(32).encode()
        sock.sendall(bytes([1, len(user)]) + user + bytes([len(password)]) + password)
        if read(2) != b"\x01\x00":
            raise ConnectionError("Authentification SOCKS5 refusée")
        dest = host.encode("idna")
        if not 1 <= len(dest) <= 255 or not 1 <= port <= 65535:
            raise ValueError("Destination SOCKS5 invalide")
        sock.sendall(bytes([5, 1, 0, 3, len(dest)]) + dest + port.to_bytes(2, "big"))
        reply = read(4)
        if reply[:3] != b"\x05\x00\x00":
            raise ConnectionError("CONNECT SOCKS5 refusé")
        size = read(1)[0] if reply[3] == 3 else {1: 4, 4: 16}.get(reply[3])
        if size is None:
            raise ConnectionError("Réponse SOCKS5 invalide")
        read(size + 2)
        return sock
    except BaseException:
        sock.close()
        raise


def nostr_socket(relay: str, timeout: int = 5) -> Any:
    """Opens the WebSocket connection to a relay, through Tor when set."""
    import ssl
    from urllib.parse import urlsplit

    import websocket

    if not tor_endpoint():
        return websocket.create_connection(relay, timeout=timeout)
    u = urlsplit(relay)
    if u.scheme not in ("ws", "wss") or not u.hostname or u.username or u.password:
        raise ValueError("Relais invalide.")
    sock = tor_socket(u.hostname, u.port or (443 if u.scheme == "wss" else 80), timeout)
    try:
        if u.scheme == "wss":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
        return websocket.create_connection(relay, timeout=timeout, socket=sock)
    except BaseException:
        sock.close()
        raise


__all__ = ["nostr_socket", "tor_endpoint", "tor_socket"]
