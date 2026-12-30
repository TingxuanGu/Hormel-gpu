"""Offline tests. No GitHub secret, AutoDL account, keychain or GPU needed."""

import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


S = Path(__file__).resolve().parents[1] / "skills" / "hormel-gpu" / "scripts"
sys.path.insert(0, str(S))
import hormel as h
import bind_volume
import transfer

RUN = "gpu-20260101T000000Z-abcdef1234"
ID = "a" * 15
MACHINE = "f" * 10
VOL = "a" * 64
CONTAINER = ID + "-" + MACHINE + "-01234567"


def mock_cfg():
    return SimpleNamespace(
        machine=MACHINE,
        image="base-image-test",
        gateway="unit.invalid",
        campus="",
        port_min=20000,
        port_max=20001,
        fingerprint="SHA256:" + "a" * 43,
    )


def mock_container():
    return dict(
        machine_id=MACHINE,
        uuid=CONTAINER,
        gpu_num=1,
        cpu_num=20,
        memory_size=1024,
        status="running",
        price=1000,
        started_at="synthetic",
        info={
            "root_password": "offline-placeholder",
            "ssh_command": "ssh -p 20001 root@unit.invalid",
        },
    )


def identity():
    return dict(token="fake-offline-only", volume=VOL)


def args(tmp):
    return SimpleNamespace(
        entry=None,
        input=[],
        support=[],
        arg=[],
        demo=True,
        profile="student",
        login=False,
        status=None,
        fetch=None,
        submit=True,
        out=tmp,
        upload=30,
        compute=30,
        download=30,
        max_gib=1,
        reason="offline",
        route="gateway",
    )


class Checks(unittest.TestCase):
    def test_dry_no_secret(self):
        with (
            patch.object(h, "get_secret", side_effect=AssertionError),
            patch.object(h, "api", side_effect=AssertionError),
        ):
            a = args(None)
            a.submit = False
            with contextlib.redirect_stdout(io.StringIO()):
                h.execute(a)
        self.assertIn(
            b"Dry run",
            subprocess.check_output(
                [sys.executable, "-I", "-B", str(S / "hormel.py"), "--demo"]
            ),
        )

    def test_account_mismatch_before_send(self):
        with self.assertRaisesRegex(RuntimeError, "volume mismatch"):
            h.verify_mount(
                dict(verified=CONTAINER, run=RUN, volume="b" * 64, owner=VOL),
                CONTAINER,
                RUN,
                identity(),
                VOL,
            )
        with self.assertRaisesRegex(RuntimeError, "Identity"):
            h.verify_mount(
                dict(verified="other", run=RUN, volume=VOL, owner=VOL),
                CONTAINER,
                RUN,
                identity(),
                VOL,
            )
        h.verify_mount(
            dict(verified=CONTAINER, run=RUN, volume=VOL, owner=VOL),
            CONTAINER,
            RUN,
            identity(),
            VOL,
        )

    def test_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            a = root / "a"
            b = root / "b"
            a.mkdir()
            b.mkdir()
            first = bind_volume.bind(a, VOL, bind_volume.inspect_volume(a))
            self.assertEqual(first, bind_volume.bind(a, VOL, first))
            self.assertNotEqual(
                first, bind_volume.bind(b, VOL, bind_volume.inspect_volume(b))
            )

    def test_paths(self):
        for f in ("..", "../x", "/tmp/x", "x/../../y"):
            with self.assertRaises(ValueError):
                transfer.safe(f)
        for f in ("C:/x", "x\\..\\foo", "x:alternate", "CON.txt", "aux", "x.", "x "):
            self.assertFalse(h.portable(f))
        self.assertTrue(h.portable("结果/表达矩阵.h5ad"))
        a = args(None)
        a.demo = False
        a.entry = S / "demo.py"
        a.input = [S / "numbers.json"] * 2
        with self.assertRaises(RuntimeError):
            h.local_spec(a, RUN)

    def test_host_key(self):
        k = SimpleNamespace(asbytes=lambda: b"key", get_name=lambda: "ssh-ed25519")
        cfg = mock_cfg()
        with self.assertRaises(RuntimeError):
            h.verify_host(k, cfg)
        cfg.fingerprint = "SHA256:" + base64.b64encode(
            hashlib.sha256(b"key").digest()
        ).decode().rstrip("=")
        h.verify_host(k, cfg)

    def test_gateway(self):
        c = mock_container()
        self.assertEqual(h.target(mock_cfg(), c, "gateway"), ("unit.invalid", 20001))
        c["info"]["ssh_command"] = "ssh -p 22 root@unit.invalid"
        with self.assertRaises(RuntimeError):
            h.target(mock_cfg(), c, "gateway")

    def test_wrong_host_or_price(self):
        for field, val in [("price", 1100), ("gpu_num", 2), ("machine_id", "other")]:
            with patch.object(
                h,
                "api",
                return_value={"list": [dict(mock_container(), **{field: val})]},
            ):
                with self.assertRaises(RuntimeError):
                    h.get_container(identity(), mock_cfg(), ID)

    def test_output_digest_and_paths(self):
        for name in [
            "results/" + RUN + "/x",
            "results/" + RUN + "/../../x",
            "results/" + RUN + "/C:bad",
        ]:
            lines = [
                {"run": RUN, "returncode": 0},
                {"name": name, "bytes": 0},
                {"sha256": "wrong"},
            ]
            p = SimpleNamespace(
                stdout=io.BytesIO(
                    b"".join(json.dumps(o).encode() + b"\n" for o in lines)
                ),
                stdin=io.BytesIO(),
            )
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(RuntimeError):
                    h.take(p, RUN, Path(d).resolve(), lambda _: None, 300)
                self.assertFalse((Path(d) / "verified.json").exists())
                self.assertFalse(p.stdin.getvalue())

    def test_early_abort_stop_only_own_task(self):
        stopped = {"status": "stopped", "running_num": 0, "starting_num": 0}
        attempts = []

        def api(secret, endpoint, body, method="POST"):
            attempts.append((endpoint, body, method))
            if endpoint == "deployment":
                return {"deployment_uuid": ID}
            if endpoint == "deployment/container/list":
                return {"list": [dict(mock_container(), price=2000)]}
            if endpoint == "deployment/list":
                return {
                    "list": [
                        dict(
                            stopped,
                            uuid=ID,
                            status="stopped" if len(attempts) > 4 else "running",
                        )
                    ]
                }

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(h, "api", side_effect=api),
            patch.object(h, "settings", return_value=mock_cfg()),
            patch.object(h, "get_secret", return_value=identity()),
            patch.object(h.time, "sleep"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, "price"):
                h.execute(args(Path(d)))
        self.assertEqual(
            [e for e in attempts if e[2] == "PUT"],
            [("deployment/operate", {"deployment_uuid": ID, "operate": "stop"}, "PUT")],
        )
        self.assertEqual(len([e for e in attempts if e[0] == "deployment"]), 1)

    def test_no_duplicate_if_response_lost(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(h, "api", side_effect=TimeoutError) as api,
            patch.object(h, "settings", return_value=mock_cfg()),
            patch.object(h, "get_secret", return_value=identity()),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(TimeoutError):
                h.execute(args(Path(d)))
            self.assertEqual(api.call_count, 1)

    def test_command_constraints(self):
        _, spec = h.local_spec(args(None), RUN)
        spec["args"] = ["$(touch nope)", "it's", '"']
        p = h.payload(mock_cfg(), "dummy", RUN, spec)
        t = p["container_template"]
        self.assertEqual(
            (p["deployment_type"], t["gpu_num"], t["price_to"]), ("Container", 1, 1000)
        )
        self.assertTrue(all(c not in t["cmd"] for c in ("$", "'", '"', "nope")))
        self.assertFalse(
            h.stopped(dict(status="stopped", running_num=1, starting_num=0))
        )

    def test_credential_scoping(self):
        creds = {}
        v = SimpleNamespace(
            get_password=lambda s, p: creds.get((s, p)),
            set_password=lambda s, p, x: creds.__setitem__((s, p), x),
        )
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(h, "CONFIG", Path(d) / "lab.json"),
            patch.object(h, "vault", return_value=v),
            patch.object(h, "settings", return_value=mock_cfg()),
            patch.object(h, "api", return_value={}),
            patch.object(
                h, "private_input", side_effect=["a" * 20, "b" * 20]
            ) as prompts,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            h.login("first")
            h.login("second")
            self.assertNotEqual(h.get_secret("first"), h.get_secret("second"))
            self.assertEqual(prompts.call_count, 2)
            self.assertIsNone(h.get_secret("first")["volume"])
            self.assertFalse(h.CONFIG.exists())
            with self.assertRaises(RuntimeError):
                h.get_secret("unknown")

    def test_binary_roundtrip_and_corruption(self):
        # Run the actual wire protocol over anonymous pipes. Stub only the GPU workload.
        server = (
            (S / "transfer.py").read_text(encoding="utf-8")
            + """
root=Path(sys.argv[1]).resolve()
receive(root,read())
transmit(root)
send(read())
"""
        )
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d).resolve()
            a = args(tmp)
            a.demo = False
            a.entry = S / "demo.py"
            sample = tmp / "sample 数据.bin"
            sample.write_bytes(os.urandom(1048627))
            a.input = [sample]
            files, spec = h.local_spec(a, RUN)
            root = tmp / "host" / RUN
            cmd = [sys.executable, "-I", "-B", "-c", server, str(root)]
            with subprocess.Popen(cmd, stdin=-1, stdout=-1, stderr=-1) as p:
                h.put(p, files, spec, lambda _: None)
                (root / "logs" / (RUN + ".md")).write_bytes(b"OK")
                (root / "results" / RUN / "returned.bin").write_bytes(
                    (root / "raw_data" / sample.name).read_bytes()
                )
                (root / "pending").write_text(json.dumps({"run": RUN, "returncode": 0}))
                (root / "pending").rename(root / "done")
                self.assertEqual(
                    h.take(p, RUN, tmp / "download", lambda _: None, 3 * 1024 * 1024), 0
                )
                self.assertEqual(p.wait(10), 0)
                self.assertEqual(
                    (tmp / "download" / "results" / RUN / "returned.bin").read_bytes(),
                    sample.read_bytes(),
                )
            sample.write_bytes(b"x" * sample.stat().st_size)
            cmd[-1] = str(tmp / "corrupt" / RUN)
            with subprocess.Popen(cmd, stdin=-1, stdout=-1, stderr=-1) as p:
                with self.assertRaises(RuntimeError):
                    h.put(p, files, spec, lambda _: None)
                self.assertIn(b"Checksum mismatch", p.stderr.read())
                self.assertFalse((Path(cmd[-1]) / "ready").exists())


class RunnerTests(unittest.TestCase):
    def test_python_entry_on_synthetic_input(self):
        import worker

        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / RUN
            for sub in ("logs", "results/" + RUN, "raw_data", "scripts"):
                (root / sub).mkdir(parents=True)
            entry = root / "scripts" / "custom.py"
            entry.write_text(
                """import os
from pathlib import Path
in_file=Path(os.environ['HORMEL_INPUT'])/'values.txt'
target=Path(os.environ['HORMEL_OUTPUT'])/'sum.txt'
target.write_text(str(sum(map(int,in_file.read_text().split()))))
""",
                encoding="utf-8",
            )
            inp = root / "raw_data" / "values.txt"
            inp.write_text("3 5 7")
            a = args(root)
            a.demo = False
            a.entry = entry
            a.input = [inp]
            files, spec = h.local_spec(a, RUN)
            (root / "scripts" / "worker.py").write_bytes(
                files["scripts/worker.py"].read_bytes()
            )
            (root / "job.json").write_text(json.dumps(spec))
            (root / "ack").touch()
            with patch.object(
                worker,
                "subprocess",
                SimpleNamespace(
                    check_output=lambda *a, **kw: "Offline device stub",
                    run=subprocess.run,
                    STDOUT=subprocess.STDOUT,
                ),
            ):
                self.assertEqual(worker.run(root), 0)
            self.assertEqual((root / "results" / RUN / "sum.txt").read_text(), "15")
            self.assertEqual(json.loads((root / "done").read_text())["returncode"], 0)

    def test_auto_release_no_extra_stop(self):
        d = {
            "status": "stopped",
            "running_num": 0,
            "starting_num": 0,
            "finished_num": 1,
        }
        with (
            patch.object(h, "deployment", return_value=d),
            patch.object(h, "api") as api,
        ):
            h.finish(identity(), ID, lambda _: None, 22)
            api.assert_not_called()

    def test_platform_backend_loaded(self):
        if sys.platform == "darwin":
            from keyring.backends.macOS import Keyring as impl
        elif sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as impl
        else:
            from keyring.backends.SecretService import Keyring as impl
        with patch.object(impl, "priority", 1):
            self.assertIsInstance(h.vault(), impl)
