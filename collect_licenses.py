#!/usr/bin/env python3
"""Collect original notices from the exact Go packages selected for build."""
import hashlib
import re
import json
import pathlib
import shutil
import sys

def objects(stream):
    decoder = json.JSONDecoder()
    while stream.strip():
        stream = stream.lstrip()
        obj, end = decoder.raw_decode(stream)
        yield obj
        stream = stream[end:]

def collect(packages, output, goroot):
    output.mkdir(parents=True, exist_ok=True)
    modules = {}
    for package in packages:
        if package.get("Error") or package.get("DepsErrors"):
            raise ValueError("Incomplete Go package graph")
        module = package.get("Module")
        if not module or module.get("Main"):
            continue
        actual = module.get("Replace") or module
        root = pathlib.Path(actual["Dir"])
        modules[module["Path"]] = (module.get("Version", ""), root)
    rows = ["Module\tVersion\tNotice files"]
    for name, (version, root) in sorted(modules.items()):
        destination = output / "modules" / name
        count = 0
        for file in sorted(root.rglob("*")):
            if not file.is_file() or file.is_symlink():
                continue
            if not file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "COPYRIGHT", "PATENTS", "AUTHORS")):
                continue
            target = destination / file.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
            count += 1
        rows.append(f"{name}\t{version}\t{count}")
    for name in ("LICENSE", "PATENTS", "AUTHORS", "CONTRIBUTORS"):
        src = goroot / name
        if src.is_file():
            dest = output / "go" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    if not (output / "go" / "LICENSE").is_file():
        match = re.fullmatch(r"go-(\d+\.\d+)", goroot.name)
        if match:
            seen = set()
            for package in ("golang-"+match[1]+"-go", "golang-"+match[1]+"-src"):
                src = pathlib.Path("/usr/share/doc") / package / "copyright"
                if src.is_file():
                    digest = hashlib.sha256(src.read_bytes()).digest()
                    if digest in seen: continue
                    seen.add(digest)
                    dest = output / "go" / (package+"-copyright")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src,dest)
        if not (output / "go").exists() or not list((output / "go").glob("*copyright")):
            print("WARNING: Go standard library license not found", file=sys.stderr)
    for row in rows[1:]:
        if row.endswith("\t0"): print("WARNING: missing module notice: "+row, file=sys.stderr)
    (output / "modules.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (output / "README.txt").write_text(
        "Collected notices, not a license compatibility determination. A zero count requires investigation.\n"
        "Review nested notices, source requirements, C/system dependencies and toolchain separately.\n",
        encoding="utf-8")

if __name__ == "__main__":
    collect(objects(sys.stdin.read()), pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
