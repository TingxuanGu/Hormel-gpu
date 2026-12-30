"""Run on the Hormel personal volume under the AutoDL startup command."""

import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def run(root):
    os.umask(0o077)
    spec = json.loads((root / "job.json").read_text())
    out = root / "results" / root.name
    log = root / "logs" / (root.name + ".md")
    start = time.monotonic()
    rc = 1
    with log.open("x") as f:

        def note(x):
            print(x, file=f, flush=True)

        note("# " + root.name)
        note(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        note(json.dumps(spec, ensure_ascii=False))
        note([platform.platform(), sys.version, sys.executable, platform.node()])
        try:
            for name, info in spec["files"].items():
                if sha(root / name) != info["sha256"]:
                    raise ValueError("Input mismatch: " + name)
            note(
                subprocess.check_output(
                    [
                        "nvidia-smi",
                        "--query-gpu=name,memory.total,driver_version",
                        "--format=csv",
                    ],
                    text=True,
                )
            )
            cmd = [sys.executable, "-B", str(root / spec["entry"])] + spec["args"]
            note(cmd)
            env = dict(
                os.environ,
                HORMEL_RUN_ID=root.name,
                HORMEL_INPUT=str(root / "raw_data"),
                HORMEL_OUTPUT=str(out),
                PYTHONDONTWRITEBYTECODE="1",
                PYTHONUNBUFFERED="1",
            )
            rc = subprocess.run(
                cmd,
                cwd=root,
                stdout=f,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=spec["compute"],
            ).returncode
            if not rc and not any(p.is_file() for p in out.rglob("*")):
                raise RuntimeError("Empty output directory")
        except Exception:
            rc = 1
            traceback.print_exc(file=f)
        note({"returncode": rc, "elapsed_s": round(time.monotonic() - start, 3)})
    staging = root / "status.tmp"
    staging.write_text(json.dumps({"run": root.name, "returncode": rc}))
    staging.rename(root / "done")
    deadline = time.monotonic() + spec["download"]
    while time.monotonic() < deadline and not (root / "ack").is_file():
        time.sleep(0.5)
    return rc


if __name__ == "__main__":
    sys.exit(run(Path(__file__).resolve().parent.parent))
