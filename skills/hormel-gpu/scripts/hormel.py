"""Hormel-gpu: one bounded AutoDL deployment using the student's own vault."""

import argparse
import base64
import contextlib
import getpass
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shlex
import signal
import socket
import ssl
import sys
import time
import warnings
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = "/root/autodl-fs/Hormel-GPU"
PYTHON = "/opt/txgu-v2/env/bin/python"
RUN = r"gpu-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{10}"
UID = r"[0-9a-f]{15,32}"
SERVICE = "Hormel-gpu/AutoDL-private/v1"
CONFIG = HERE.parent / "lab.json"
ENDPOINTS = {
    "deployment",
    "deployment/list",
    "deployment/container/list",
    "deployment/operate",
}


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def settings(path):
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    require(
        set(cfg)
        == {
            "machine",
            "image",
            "gateway",
            "campus",
            "port_min",
            "port_max",
            "fingerprint",
        },
        "Invalid lab.json keys",
    )
    require(
        re.fullmatch("[0-9a-f]{10}", cfg["machine"])
        and re.fullmatch("[A-Za-z0-9-]{4,80}", cfg["image"]),
        "Invalid machine or image",
    )
    require(re.fullmatch("[a-zA-Z0-9.-]{3,253}", cfg["gateway"]), "Invalid gateway")
    if cfg["campus"]:
        addr = ipaddress.IPv4Address(cfg["campus"])
        require(
            any(
                addr in ipaddress.ip_network(net)
                for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
            ),
            "Invalid campus IP",
        )
    require(1024 <= cfg["port_min"] <= cfg["port_max"] <= 65535, "Invalid port range")
    require(
        re.fullmatch(r"SHA256:[a-zA-Z0-9+/]{43}", cfg["fingerprint"]),
        "Expect verified Ed25519 fingerprint",
    )
    return SimpleNamespace(**cfg)


def vault():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        backend = Keyring()
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        backend = WinVaultKeyring()
    elif sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring

        backend = Keyring()
    else:
        raise RuntimeError("No supported secure credential store")
    require(backend.priority > 0, "Secure OS vault unavailable")
    return backend


def private_input(prompt):
    require(sys.stdin.isatty(), "Use a private interactive terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt).strip()


def validate_profile(secret):
    require(
        set(secret) == {"token", "volume"}
        and (
            secret["volume"] is None or re.fullmatch("[0-9a-f]{64}", secret["volume"])
        ),
        "Invalid volume ID",
    )
    require(re.fullmatch("[!-~]{8,2048}", secret["token"]), "Invalid token format")
    return secret


def api(secret, endpoint, body, method="POST"):
    require(
        endpoint in ENDPOINTS
        and method == ("PUT" if endpoint == "deployment/operate" else "POST"),
        "Unsupported API",
    )
    h = http.client.HTTPSConnection(
        "private.autodl.com", timeout=12, context=ssl.create_default_context()
    )
    try:
        h.request(
            method,
            "/api/v1/dev/" + endpoint,
            json.dumps(body),
            {"Authorization": secret["token"], "Content-Type": "application/json"},
        )
        r = h.getresponse()
        obj = json.loads(r.read())
        require(
            200 <= r.status < 300 and obj.get("code") == "Success",
            "AutoDL " + endpoint + " HTTP " + str(r.status) + " unsuccessful",
        )
        return obj.get("data")
    finally:
        h.close()


def login(profile):
    settings(CONFIG)
    store = vault()
    require(
        not store.get_password(SERVICE, profile),
        "Profile exists. Use a new profile or explicitly remove the old credential in your OS vault.",
    )
    secret = validate_profile(
        {
            "token": private_input("Your private AutoDL token: "),
            "volume": None,
        }
    )
    api(secret, "deployment/list", dict(page_index=1, page_size=1))
    store.set_password(SERVICE, profile, json.dumps(secret))
    print("Saved in system vault. Token accepted for listing only. No GPU requested.")


def get_secret(profile):
    s = vault().get_password(SERVICE, profile)
    require(s, "Run --login first")
    return validate_profile(json.loads(s))


def deployment(secret, uid):
    for pg in range(1, 21):
        data = api(secret, "deployment/list", dict(page_index=pg, page_size=50))
        for d in data.get("list") or []:
            if d["uuid"] == uid:
                return d
        if pg >= data.get("max_page", 1):
            break
    raise RuntimeError("Deployment not found: " + uid)


def get_container(secret, cfg, uid):
    rows = (
        api(
            secret,
            "deployment/container/list",
            dict(deployment_uuid=uid, page_index=1, page_size=10, released=False),
        )["list"]
        or []
    )
    require(len(rows) <= 1, "Unexpected replicas")
    if rows:
        c = rows[0]
        require(
            c["machine_id"] == cfg.machine
            and re.fullmatch(uid + "-" + cfg.machine + "-[0-9a-f]{8}", c["uuid"])
            and c["gpu_num"] == 1
            and 0 <= c["price"] <= 1000,
            "Unexpected GPU, price or host",
        )
        if c["status"] == "running" and (c.get("info") or {}).get("root_password"):
            return c
    return None


def stopped(d):
    return (
        d["status"] in ("stopped", "shutdown", "finished", "in_cache")
        and d["running_num"] == 0
        and d["starting_num"] == 0
    )


def finish(secret, uid, record, grace):
    until = time.monotonic() + grace
    requested = False
    while True:
        try:
            d = deployment(secret, uid)
        except Exception:
            d = None
        if d and stopped(d):
            record(
                {
                    k: d.get(k)
                    for k in (
                        "status",
                        "running_num",
                        "starting_num",
                        "finished_num",
                        "stopped_at",
                    )
                }
            )
            return
        if time.monotonic() >= until:
            if requested:
                raise RuntimeError("Verify shutdown in AutoDL for " + uid)
            requested = True
            until = time.monotonic() + 40
            try:
                api(
                    secret,
                    "deployment/operate",
                    dict(deployment_uuid=uid, operate="stop"),
                    "PUT",
                )
                record("Requested fallback stop for " + uid)
            except Exception:
                print("Stop response uncertain. Rechecking " + uid, flush=True)
        time.sleep(2)


def payload(cfg, name, run, spec):
    root = BASE + "/" + run
    # AutoDL wraps cmd in quotes. Only generated identifiers and bounded integers here.
    if spec.get("fetch"):
        cmd = f"/bin/sleep {spec['download'] + 30}"
    else:
        limit = spec["compute"] + spec["download"] + 12
        cmd = (
            f"for i in {{1..{spec['upload']}}}; do if test -f {root}/ready; then "
            f"/usr/bin/timeout -k 4 {limit} {PYTHON} -I -B {root}/scripts/worker.py; break; fi; sleep 1; done"
        )
    return dict(
        name=name,
        deployment_type="Container",
        reuse_container=False,
        container_template=dict(
            gpu_name_set=["NVIDIA GeForce RTX 4090"],
            gpu_num=1,
            cuda_v=128,
            cpu_num_from=1,
            cpu_num_to=256,
            memory_size_from=1,
            memory_size_to=2048,
            price_from=100,
            price_to=1000,
            image_uuid=cfg.image,
            cmd=cmd,
        ),
    )


def target(cfg, c, route):
    args = shlex.split(c["info"]["ssh_command"])
    require(
        "root@" + cfg.gateway in args and args.count("-p") == 1, "Unexpected SSH domain"
    )
    port = int(args[args.index("-p") + 1])
    require(cfg.port_min <= port <= cfg.port_max, "Unexpected SSH port")
    require(route != "campus" or cfg.campus, "No campus address")
    return (cfg.campus if route == "campus" else cfg.gateway), port


def verify_host(server_key, cfg):
    fp = "SHA256:" + base64.b64encode(
        hashlib.sha256(server_key.asbytes()).digest()
    ).decode().rstrip("=")
    require(
        server_key.get_name() == "ssh-ed25519"
        and hmac.compare_digest(fp, cfg.fingerprint),
        "Host key mismatch. Stop and verify with administrator.",
    )


def account_tag(secret, uid):
    # uid is the ID of the new deployment, not the container ID.
    d = deployment(secret, uid)
    owner = d.get("uid")
    require(type(owner) is int and owner > 0, "Missing AutoDL account identifier")
    return hashlib.sha256(
        f"Hormel-gpu:v2:private.autodl.com:{owner}".encode()
    ).hexdigest()


def verify_mount(hello, uid, run, secret, owner):
    require(
        hello.get("verified") == uid and hello.get("run") == run, "Identity mismatch"
    )
    expected = secret["volume"]
    actual = hello["volume"]
    require(
        actual is None
        or (isinstance(actual, str) and re.fullmatch("[a-f0-9]{64}", actual)),
        "Invalid marker",
    )
    require(
        expected is None
        or (actual is not None and hmac.compare_digest(actual, expected)),
        "Personal volume mismatch. No input sent.",
    )
    require(
        hello["owner"] is None or (actual is not None and hello["owner"] == owner),
        "Personal volume belongs to a different account. No input sent.",
    )


def confirm_volume(p, uid, run, secret, owner, profile, fetch, record):
    hello = read(p)
    verify_mount(hello, uid, run, secret, owner)
    if hello["owner"] is None:
        require(not fetch, "Initialize your volume with a regular job before recovery")
        before = hello["volume"]
        send(p, {"bind": run, "owner": owner})
        hello = read(p)
        verify_mount(hello, uid, run, secret, owner)
        require(
            before is None or before == hello["volume"], "Marker changed during binding"
        )
    require(hello["owner"] == owner and hello["volume"], "Binding was not confirmed")
    if secret["volume"] is None:
        store = vault()
        current = validate_profile(json.loads(store.get_password(SERVICE, profile)))
        pinned = dict(secret, volume=hello["volume"])
        require(
            current == secret or current == pinned, "Profile changed during binding"
        )
        store.set_password(SERVICE, profile, json.dumps(pinned))
        require(
            json.loads(store.get_password(SERVICE, profile)) == pinned,
            "Could not save binding",
        )
        secret.update(pinned)
        record("Saved personal volume binding in the system vault")
    send(p, {"volume_ok": run})


@contextlib.contextmanager
def channel(cfg, c, run, route, secret, fetch, record, owner, profile):
    import paramiko

    addr = target(cfg, c, route)
    sock = None
    for attempt in range(5):
        try:
            sock = socket.create_connection(addr, timeout=5)
            break
        except OSError:
            if attempt == 4:
                raise RuntimeError(
                    "SSH unreachable. Verify selected route before retry."
                ) from None
            time.sleep(2)
    with sock, paramiko.Transport(sock) as transport:
        transport.get_security_options().key_types = ("ssh-ed25519",)
        transport.banner_timeout = 10
        transport.auth_timeout = 10
        transport.start_client(timeout=12)
        verify_host(transport.get_remote_server_key(), cfg)
        transport.auth_password("root", c["info"]["root_password"], fallback=False)
        require(transport.is_authenticated(), "SSH authentication failed")
        transport.set_keepalive(15)
        with transport.open_session(timeout=12) as ch:
            ch.settimeout(20)
            cmd = shlex.join(
                [
                    PYTHON,
                    "-I",
                    "-B",
                    "-c",
                    (HERE / "bind_volume.py").read_text(encoding="utf-8")
                    + "\n"
                    + (HERE / "transfer.py").read_text(encoding="utf-8")
                    + "\nmain(*sys.argv[1:])",
                    run,
                    c["uuid"],
                    "fetch" if fetch else "run",
                ]
            )
            ch.exec_command(cmd)
            p = SimpleNamespace(
                stdin=ch.makefile_stdin("wb", 0),
                stdout=ch.makefile("rb", 65536),
                channel=ch,
            )
            confirm_volume(p, c["uuid"], run, secret, owner, profile, fetch, record)
            record("Verified container identity and personal volume, route " + route)
            yield p


def portable(name):
    return not any(ord(c) < 32 or c in '\\:*?"<>|' for c in name) and all(
        not part.endswith((" ", "."))
        and not re.fullmatch(
            r"(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", part.split(".")[0], re.I
        )
        for part in name.split("/")
    )


def send(p, o):
    p.stdin.write(json.dumps(o).encode() + b"\n")
    p.stdin.flush()


def read(p):
    line = p.stdout.readline(65536)
    require(line, "Transfer interrupted; check remote run before retry")
    return json.loads(line)


def put(p, files, spec, record):
    send(p, spec)
    for name, path in files.items():
        with path.open("rb") as f:
            for b in iter(lambda: f.read(1048576), b""):
                p.stdin.write(b)
    p.stdin.flush()
    require(read(p) == dict(uploaded=len(files)), "Upload not verified")
    record("Uploaded and SHA256 verified " + str(len(files)) + " files")
    send(p, {"start": spec["run"]})
    record("Committed for API startup")


def take(p, run, dest, record, cap):
    status = read(p)
    require(
        status.get("run") == run and type(status.get("returncode")) == int,
        "Invalid completion",
    )
    record(status)
    results = {}
    while True:
        item = read(p)
        if item == {"end": run}:
            break
        name, size = item["name"], item["bytes"]
        rel = PurePosixPath(name)
        require(
            rel.parts
            and not rel.is_absolute()
            and ".." not in rel.parts
            and str(rel) == name
            and (
                name in ("job.json", "logs/" + run + ".md")
                or name.startswith("results/" + run + "/")
            )
            and portable(name),
            "Unsafe result path",
        )
        require(type(size) == int and 0 <= size <= cap, "Download limit exceeded")
        cap -= size
        path = dest / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        require(path.parent.resolve() == path.parent, "Unexpected link")
        h = hashlib.sha256()
        with path.open("xb") as out:
            while size:
                b = p.stdout.read(min(1048576, size))
                require(b, "Short download")
                size -= len(b)
                h.update(b)
                out.write(b)
        require(read(p) == {"sha256": h.hexdigest()}, "Output checksum mismatch")
        results[name] = h.hexdigest()
    require(
        "job.json" in results and "logs/" + run + ".md" in results, "Missing provenance"
    )
    require(status["returncode"] or len(results) > 2, "Empty output")
    with (dest / "verified.json").open("x") as f:
        json.dump(dict(status=status, sha256=results), f, indent=2)
    record("SHA256 verified " + str(len(results)) + " returned files")
    send(p, dict(ack=run))
    require(read(p) == dict(ack=run), "No ACK confirmation")
    return status["returncode"]


def local_spec(a, run):
    files = {}

    def add(name, path):
        require(
            path.is_file()
            and not path.is_symlink()
            and not path.name.startswith(".")
            and portable(path.name),
            "Use portable names for regular files only",
        )
        require(
            path.name.lower()
            not in ("id_rsa", "id_ed25519", "credentials", "credentials.json")
            and path.suffix.lower() not in (".key", ".pem", ".p12", ".env", ".pfx"),
            "Credential-like file",
        )
        require(
            name.casefold() not in {k.casefold() for k in files},
            "Duplicate name: " + name,
        )
        files[name] = path.absolute()

    if a.demo:
        require(
            not (a.entry or a.input or a.support or a.arg),
            "Demo takes no other files or arguments",
        )
        a.entry = HERE / "demo.py"
        a.input = [HERE / "numbers.json"]
    require(a.entry and a.entry.suffix == ".py", "Select --entry FILE.py or --demo")
    add("scripts/worker.py", HERE / "worker.py")
    entry = "scripts/" + a.entry.name
    add(entry, a.entry)
    for f in a.support:
        add("scripts/" + f.name, f)
    for f in a.input:
        add("raw_data/" + f.name, f)
    meta = {}
    for name, f in files.items():
        h = hashlib.sha256()
        with f.open("rb") as src:
            for b in iter(lambda: src.read(1048576), b""):
                h.update(b)
        meta[name] = {"sha256": h.hexdigest(), "bytes": f.stat().st_size}
    spec = dict(
        run=run,
        entry=entry,
        args=a.arg,
        files=meta,
        upload=a.upload,
        compute=a.compute,
        download=a.download,
        reason=a.reason,
    )
    require(len(json.dumps(spec)) < 8000000, "Too many files or arguments")
    return files, spec


def execute(a):
    if os.name == "posix":
        os.umask(0o077)
    require(re.fullmatch("[A-Za-z0-9_-]{1,48}", a.profile), "Invalid profile label")
    if a.login:
        require(not a.submit, "Use --login without --submit")
        return login(a.profile)
    if a.status:
        require(
            not a.submit and re.fullmatch(UID, a.status),
            "Use --status DEPLOYMENT_ID alone",
        )
        d = deployment(get_secret(a.profile), a.status)
        print(
            {
                k: d.get(k)
                for k in (
                    "status",
                    "running_num",
                    "starting_num",
                    "finished_num",
                    "stopped_at",
                )
            }
        )
        return
    run = a.fetch or time.strftime(
        "gpu-%Y%m%dT%H%M%SZ-", time.gmtime()
    ) + secrets.token_hex(5)
    require(re.fullmatch(RUN, run), "Invalid run ID")
    require(
        10 <= a.upload <= 7200
        and 10 <= a.compute <= 86400
        and 10 <= a.download <= 7200
        and a.max_gib > 0,
        "Invalid limit",
    )
    files = {}
    if a.fetch:
        require(not (a.input or a.support or a.arg), "Recovery takes no inputs")
        spec = {"run": run, "download": a.download, "fetch": True}
        seconds = a.download + 30
    else:
        files, spec = local_spec(a, run)
        seconds = a.upload + a.compute + a.download + 16
    print(
        json.dumps(
            dict(
                plan=spec,
                profile=a.profile,
                route=a.route,
                local={k: str(v) for k, v in files.items()},
                command_seconds=seconds,
                virtual_hourly_cap=1,
                estimated_command_cost=round(seconds / 3600, 4),
            ),
            indent=2,
        ),
        flush=True,
    )
    if not a.submit:
        print("Dry run. No network or credential access.")
        return
    require(a.out, "Supply --out DIRECTORY")
    from paramiko import Transport

    require(callable(Transport), "SSH unavailable")
    cfg = settings(CONFIG)
    secret = get_secret(a.profile)
    require(a.route != "campus" or cfg.campus, "No campus address configured")
    name = "Hormel-" + (secrets.token_hex(10) if a.fetch else run[4:])
    body = payload(cfg, name, run, spec)
    dest = a.out.resolve() / run
    dest.mkdir(parents=True, mode=0o700, exist_ok=False)
    (dest / "logs").mkdir()

    def record(s):
        line = time.strftime("%Y-%m-%dT%H:%M:%SZ ", time.gmtime()) + (
            s if isinstance(s, str) else json.dumps(s)
        )
        print(line.encode("ascii", "backslashreplace").decode(), flush=True)
        with (dest / "logs" / "transfer.md").open("a", encoding="utf-8") as f:
            print(line, file=f)

    record("Local " + str(dest))
    record("Remote " + BASE + "/" + run)
    (dest / "submission.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
    (dest / "sources.json").write_text(
        json.dumps({k: str(v) for k, v in files.items()}, indent=2), encoding="utf-8"
    )

    def interrupt(*_):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, interrupt)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interrupt)
    uid = None
    acknowledged = False
    try:
        record("Submitting once " + name)
        try:
            uid = api(secret, "deployment", body)["deployment_uuid"]
            require(
                isinstance(uid, str) and re.fullmatch(UID, uid), "Invalid deployment ID"
            )
        except BaseException:
            record("Creation uncertain. Check AutoDL by name before any retry.")
            raise
        record("Deployment " + uid)
        deadline = time.monotonic() + 120
        while True:
            c = get_container(secret, cfg, uid)
            if c:
                break
            require(
                time.monotonic() < deadline and not stopped(deployment(secret, uid)),
                "Stopped or scheduling deadline reached",
            )
            time.sleep(2)
        record(
            {
                k: c[k]
                for k in (
                    "uuid",
                    "gpu_num",
                    "cpu_num",
                    "memory_size",
                    "price",
                    "started_at",
                )
            }
        )
        owner = account_tag(secret, uid)
        with channel(
            cfg, c, run, a.route, secret, a.fetch, record, owner, a.profile
        ) as p:
            if not a.fetch:
                p.channel.settimeout(a.upload)
                put(p, files, spec, record)
            p.channel.settimeout(a.download if a.fetch else a.compute + a.download + 16)
            rc = take(p, run, dest, record, a.max_gib * 1024**3)
            acknowledged = True
        require(rc == 0, "Remote computation failed. Read the returned log.")
    finally:
        if isinstance(uid, str) and re.fullmatch(UID, uid):
            finish(secret, uid, record, 22 if acknowledged and not a.fetch else 0)
    record("PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--demo",
        action="store_true",
        help="Synthetic v2 Geneformer/scGPT & transfer test",
    )
    group.add_argument("--entry", type=Path, help="One reviewed Python entry point")
    group.add_argument(
        "--fetch", help="Recover a completed run in a new billed container"
    )
    group.add_argument(
        "--login", action="store_true", help="Bind personal vault in a private terminal"
    )
    group.add_argument("--status", help="Read status of a deployment ID")
    parser.add_argument("--profile", default="student")
    parser.add_argument("--route", choices=["campus", "gateway"], default="gateway")
    parser.add_argument("--input", type=Path, action="append", default=[])
    parser.add_argument("--support", type=Path, action="append", default=[])
    parser.add_argument("--arg", action="append", default=[])
    parser.add_argument("--reason", default="Hormel GPU task")
    parser.add_argument(
        "--upload", type=int, default=90, help="Seconds waiting for input"
    )
    parser.add_argument("--compute", type=int, default=165, help="Compute seconds")
    parser.add_argument(
        "--download", type=int, default=70, help="Seconds waiting for receipt"
    )
    parser.add_argument(
        "--max-gib", type=int, default=10, help="Maximum total bytes to receive in GiB"
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--submit", action="store_true", help="Actually create one billed container"
    )
    execute(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(str(e))
    except Exception as e:
        sys.exit("Stopped: " + type(e).__name__)
