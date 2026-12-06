from __future__ import annotations

import hashlib
import json
from pathlib import Path


def code(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:8]


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def install_payload(repo: str, commit: str, subpath: str, files: list, replaces: tuple = ()) -> dict:
    payload = {"action": "install", "repo": repo, "commit": commit, "path": subpath,
               "files": sorted([list(f) for f in files])}
    if replaces:
        payload["replaces"] = list(replaces)  # (path, tree hash) of the folder --replace would trash
    return payload


def tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file() and not p.is_symlink():
            h.update(str(p.relative_to(folder)).encode() + b"\0" + file_sha256(p).encode() + b"\n")
    return h.hexdigest()


def remove_payload(folders: list) -> dict:
    return {"action": "remove", "folders": sorted([[str(f), tree_hash(Path(f))] for f in folders])}
