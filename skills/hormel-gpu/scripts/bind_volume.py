"""One-time setup inside the student's own ordinary AutoDL instance."""

from pathlib import Path
import hashlib
import os
import secrets
import subprocess


def bind(root):
    os.umask(0o077)
    if root.resolve() != root:
        raise RuntimeError("Unexpected mount location")
    marker = root / ".hormel-gpu-volume-v1"
    if not marker.exists():
        with marker.open("xb") as f:
            f.write(secrets.token_bytes(32))
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size != 32:
        raise RuntimeError("Unexpected marker, contact your administrator")
    return hashlib.sha256(marker.read_bytes()).hexdigest()


if __name__ == "__main__":
    root = Path("/root/autodl-fs")
    subprocess.run(["mountpoint", "-q", str(root)], check=True)
    print("Personal volume ID:", bind(root))
