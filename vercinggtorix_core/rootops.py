# SPDX-License-Identifier: GPL-3.0-or-later
"""Operations that need root, run through the fixed list of sudo commands: admin calls, maintenance, backups."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import config
from .text import clean


def admin_call(operation: str, payload: dict | None = None, timeout: int = 3600) -> Any:
    """Run one fixed privileged operation through sudo and return its result."""
    if operation not in config.ADMIN_OPERATIONS:
        raise ValueError("Opération inconnue")
    try:
        done = subprocess.run(
            ["sudo", "-n", "--", config.ADMIN_PATH, "--admin", operation],
            input=json.dumps(payload or {}),
            text=True,
            capture_output=True,
            timeout=timeout,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"},
        )
    except FileNotFoundError:
        raise RuntimeError("sudo absent : relancer « ./vercinggtorix.sh install ».") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("Délai dépassé pour l'opération root ; vérifier l'état du service.") from None
    answer = None
    for line in reversed(done.stdout.splitlines()):
        try:
            answer = json.loads(line)
        except ValueError:
            continue
        break
    if isinstance(answer, dict) and answer.get("ok") is True and done.returncode == 0:
        return answer.get("result")
    if isinstance(answer, dict) and isinstance(answer.get("error"), str):
        raise RuntimeError(clean(answer["error"])[:500])
    raise RuntimeError(config.ADMIN_DENIED)


def run_as_interface_user() -> int:
    """Started as root: hand over to the ordinary user chosen at installation."""
    import pwd

    try:
        user = Path(config.UI_USER_FILE).read_text().strip()
    except OSError:
        user = ""
    try:
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user):
            raise KeyError(user)
        account = pwd.getpwnam(user)
        if account.pw_uid == 0:
            raise KeyError(user)
    except KeyError:
        print(
            "vercinggtorix : l'interface ne tourne plus en root.\n"
            "Désigner l'utilisateur ordinaire qui la lance : ./vercinggtorix.sh config (rubrique 9),\n"
            "puis relancer « vercinggtorix » (root est alors redirigé vers cet utilisateur).",
            file=sys.stderr,
        )
        return 1
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("TERM", "COLORTERM", "LANG", "LC_ALL", "LC_CTYPE", "PATH", "NO_COLOR")
    }
    env.update(HOME=account.pw_dir, USER=user, LOGNAME=user, SHELL=account.pw_shell or "/bin/sh")
    try:
        os.chdir(account.pw_dir)
    except OSError:
        os.chdir("/")
    os.execve("/usr/sbin/runuser", ["runuser", "-u", user, "--", config.ADMIN_PATH, *sys.argv[1:]], env)


def backups_kept(path: str = "/etc/vercinggtorix/maintenance.conf") -> int:
    """Nombre de sauvegardes horodatées conservées (0 : toutes)."""
    try:
        for line in Path(path).read_text().splitlines():
            if line.startswith("KEEP_BACKUPS=") and line[13:].isdigit():
                return int(line[13:])
    except OSError:
        pass
    return 3


__all__ = ["admin_call", "backups_kept", "run_as_interface_user"]
