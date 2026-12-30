"""Personal volume checks embedded in the authenticated SSH session by hormel.py."""

import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile

MARK = ".hormel-gpu-volume-v1"
OWNER = ".hormel-gpu-owner-v2"


def check_mount(root, mountinfo):
    # The lab mounts an ext4 quota subdirectory, never the entire users tree.
    roots = []
    for line in mountinfo.splitlines():
        cols = line.split()
        if len(cols) >= 6 and cols[4] == str(root):
            roots.append(cols[3])
    if (
        root.resolve() != root
        or len(roots) != 1
        or not re.fullmatch(r"/users/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", roots[0])
    ):
        raise RuntimeError("Expected an isolated personal mount")


def read_marker(path, size):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != size:
        raise RuntimeError("Invalid volume marker")
    with os.fdopen(
        os.open(
            path,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0),
        ),
        "rb",
    ) as f:
        value = f.read(size + 1)
    if len(value) != size:
        raise RuntimeError("Invalid volume marker size")
    return value


def install_once(path, data):
    # Publish complete values without overwriting a competing first connection.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    finally:
        Path(tmp.name).unlink()


def inspect_volume(root):
    raw = read_marker(root / MARK, 32)
    owner = read_marker(root / OWNER, 64)
    if owner is not None and (
        raw is None or owner[32:] != hashlib.sha256(raw).digest()
    ):
        raise RuntimeError("Stale or changed personal volume")
    return dict(
        volume=hashlib.sha256(raw).hexdigest() if raw is not None else None,
        owner=owner[:32].hex() if owner is not None else None,
    )


def bind(root, owner, previous):
    if not re.fullmatch("[0-9a-f]{64}", owner):
        raise RuntimeError("Invalid account tag")
    now = inspect_volume(root)
    if now != previous or now["owner"] not in (None, owner):
        raise RuntimeError("Volume changed or already bound")
    if now["volume"] is None:
        install_once(root / MARK, os.urandom(32))
    digest = inspect_volume(root)["volume"]
    if now["volume"] and now["volume"] != digest:
        raise RuntimeError("Marker changed")
    install_once(root / OWNER, bytes.fromhex(owner + digest))
    final = inspect_volume(root)
    if final != dict(volume=digest, owner=owner):
        raise RuntimeError("Volume ownership conflict")
    return final
