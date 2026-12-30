"""Stream a specific run over an authenticated SSH channel. No archive extraction."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import time

# Remote python -c receives both modules together, with no file installation.
if __name__ != "__main__":
    from bind_volume import check_mount, inspect_volume, bind

VOLUME = Path("/root/autodl-fs")
BASE = VOLUME / "Hormel-GPU"


def send(o):
    print(json.dumps(o), flush=True)


def read():
    return json.loads(sys.stdin.buffer.readline(8388608))


def safe(s):
    p = PurePosixPath(s)
    if (
        not p.parts
        or p.is_absolute()
        or ".." in p.parts
        or str(p) != s
        or any(ord(c) < 32 for c in s)
    ):
        raise ValueError("Path")
    return p


def receive(root, spec):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    for d in ("raw_data", "scripts", "results/" + root.name, "logs"):
        (root / d).mkdir(parents=True)
    (root / "job.json").write_text(json.dumps(spec))
    for name, info in spec["files"].items():
        p = safe(name)
        if p.parts[0] not in ("scripts", "raw_data"):
            raise ValueError("Invalid input")
        target = root / p
        target.parent.mkdir(exist_ok=True, parents=True)
        left = info["bytes"]
        h = hashlib.sha256()
        with target.open("xb") as f:
            while left > 0:
                b = sys.stdin.buffer.read(min(left, 1048576))
                if not b:
                    raise EOFError()
                f.write(b)
                h.update(b)
                left -= len(b)
        target.chmod(0o400)
        if h.hexdigest() != info["sha256"]:
            raise ValueError("Checksum mismatch")
    send({"uploaded": len(spec["files"])})
    if read() != {"start": root.name}:
        raise ValueError("No commit")
    (root / "ready").touch(exist_ok=False)
    deadline = time.monotonic() + spec["compute"] + 16
    while not (root / "done").exists():
        if time.monotonic() > deadline:
            raise TimeoutError()
        time.sleep(0.5)


def transmit(root):
    if root.resolve() != root or not (root / "done").is_file():
        raise RuntimeError("Missing completion receipt")
    status = json.loads((root / "done").read_text())
    send(status)
    out = root / "results" / root.name
    files = [root / "logs" / (root.name + ".md"), root / "job.json"]
    for path in sorted(out.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unsupported result")
        if path.is_file():
            files.append(path)
    for path in files:
        if path.resolve() != path or path.stat().st_nlink != 1:
            raise ValueError("Linked output")
        name = path.relative_to(root).as_posix()
        safe(name)
        send({"name": name, "bytes": path.stat().st_size})
        h = hashlib.sha256()
        with path.open("rb") as f:
            for b in iter(lambda: f.read(1048576), b""):
                sys.stdout.buffer.write(b)
                h.update(b)
        send({"sha256": h.hexdigest()})
    send({"end": root.name})


def main(run, uid, mode):
    if os.name == "posix":
        os.umask(0o077)
    if not re.fullmatch("gpu-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{10}", run):
        raise ValueError("run")
    if (
        platform.node() != "autodl-container-" + uid
        and os.getenv("AutoDLContainerUUID") != uid
    ):
        raise RuntimeError("Unexpected container identity")
    subprocess.run(["mountpoint", "-q", str(VOLUME)], check=True)
    check_mount(VOLUME, Path("/proc/self/mountinfo").read_text())
    if BASE.resolve() != BASE:
        raise RuntimeError("Unsafe task directory")
    root = BASE / run
    state = inspect_volume(VOLUME)
    send({"verified": uid, "run": run, **state})
    answer = read()
    if mode == "run" and answer.get("bind") == run and state["owner"] is None:
        state = bind(VOLUME, answer["owner"], state)
        send({"verified": uid, "run": run, **state})
        answer = read()
    if (
        answer != {"volume_ok": run}
        or state["owner"] is None
        or inspect_volume(VOLUME) != state
    ):
        raise RuntimeError("Missing volume confirmation or changed mount")
    if mode == "run":
        receive(root, read())
    transmit(root)
    if read() != {"ack": run}:
        raise ValueError("No receipt")
    if mode == "run":
        (root / "ack").touch(exist_ok=False)
    send({"ack": run})
