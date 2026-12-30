"""Offline enrollment, re-entry and wrong-volume checks. Never call AutoDL."""

import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from test_client import h, bind_volume as disk, RUN, VOL, CONTAINER, identity

OWNER = "c" * 64


def wire(*states):
    data = b"".join(
        json.dumps(dict(s, verified=CONTAINER, run=RUN)).encode() + b"\n"
        for s in states
    )
    return SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(data))


def confirm(stream, secret, fetch=False):
    h.confirm_volume(
        stream, CONTAINER, RUN, secret, OWNER, "student", fetch, lambda _: None
    )


class Enrollment(TestCase):
    def test_config_in_skill(self):
        self.assertEqual(h.CONFIG, h.HERE.parent / "lab.json")
        config = h.settings(h.CONFIG)
        self.assertEqual(len(vars(config)), 7)
        self.assertNotIn("token", vars(config))

    def test_missing_owner_fails_closed(self):
        for value in [None, 0, True, ""]:
            with (
                patch.object(h, "deployment", return_value={"uid": value}),
                self.assertRaises(RuntimeError),
            ):
                h.account_tag(identity(), "a" * 15)

    def test_validate_mount_source(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()

            def line(path):
                return f"10 15 8:1 {path} {root} rw - ext4 /dev/test rw"

            disk.check_mount(root, line("/users/example"))
            for invalid in (
                "",
                "/",
                "/users",
                "/users/foo/bar",
                "/users/..",
                "/other/x",
            ):
                with self.assertRaises(RuntimeError):
                    disk.check_mount(root, line(invalid))
            with self.assertRaises(RuntimeError):
                disk.check_mount(root, line("/users/one") + "\n" + line("/users/two"))

    def test_first_and_next_job(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            before = disk.inspect_volume(root)
            after = disk.bind(root, OWNER, before)
            self.assertEqual(after["owner"], OWNER)
            self.assertIsNone(before["volume"])
            secret = dict(identity(), volume=None)
            values = {"student": json.dumps(secret)}
            store = SimpleNamespace(
                get_password=lambda s, p: values[p],
                set_password=lambda s, p, v: values.__setitem__(p, v),
            )
            p = wire(before, after)
            with patch.object(h, "vault", return_value=store):
                confirm(p, secret)
            self.assertEqual(json.loads(values["student"])["volume"], after["volume"])
            self.assertEqual(
                [json.loads(x) for x in p.stdin.getvalue().splitlines()],
                [{"owner": OWNER, "bind": RUN}, {"volume_ok": RUN}],
            )
            self.assertNotIn(secret["token"].encode(), p.stdin.getvalue())
            p = wire(after)
            with patch.object(h, "vault", side_effect=AssertionError):
                confirm(p, secret)
            self.assertEqual(json.loads(p.stdin.getvalue()), {"volume_ok": RUN})
            with self.assertRaises(RuntimeError):
                disk.bind(root, "d" * 64, after)
            self.assertEqual(after, disk.inspect_volume(root))
            (root / disk.MARK).write_bytes(b"z" * 32)
            with self.assertRaises(RuntimeError):
                disk.inspect_volume(root)

    def test_old_pin_and_marker(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / disk.MARK).write_bytes(b"x" * 32)
            before = disk.inspect_volume(root)
            after = disk.bind(root, OWNER, before)
            self.assertEqual(after["volume"], hashlib.sha256(b"x" * 32).hexdigest())
            p = wire(before, after)
            confirm(p, dict(identity(), volume=before["volume"]))
            self.assertIn(b"volume_ok", p.stdin.getvalue())

    def test_no_overwrite_or_wrong_binding(self):
        empty = dict(owner=None, volume=None)
        other = dict(owner="e" * 64, volume=VOL)
        for state, bound, fetch in [
            (empty, True, False),
            (other, False, False),
            (empty, False, True),
        ]:
            p = wire(state)
            with self.assertRaises(RuntimeError):
                confirm(p, dict(identity(), volume=VOL if bound else None), fetch)
            self.assertEqual(p.stdin.getvalue(), b"")
        p = wire(empty, other)
        with self.assertRaises(RuntimeError):
            confirm(p, dict(identity(), volume=None))
        self.assertNotIn(b"volume_ok", p.stdin.getvalue())

    def test_vault_failure_blocks_upload(self):
        p = wire(dict(owner=OWNER, volume=VOL))
        with (
            patch.object(h, "vault", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            confirm(p, dict(identity(), volume=None))
        self.assertEqual(p.stdin.getvalue(), b"")
