"""Local-only Paramiko integration using an anonymous socket pair and generated keys."""

import base64
import hashlib
import io
import json
import socket
import threading
import unittest
from unittest.mock import patch

import paramiko
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_client import h, mock_cfg, mock_container, identity, CONTAINER, RUN, VOL


class Server(paramiko.ServerInterface):
    def __init__(self):
        self.ready = threading.Event()

    def check_auth_password(self, username, password):
        if username == "root" and password == mock_container()["info"]["root_password"]:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return (
            paramiko.OPEN_SUCCEEDED
            if kind == "session"
            else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
        )

    def check_channel_exec_request(self, channel, command):
        # Test runs no external command. Verify the request does not carry credentials.
        if (
            RUN.encode() not in command
            or identity()["token"].encode() in command
            or mock_container()["info"]["root_password"].encode() in command
        ):
            return False
        self.ready.set()
        return True


class SecureChannel(unittest.TestCase):
    def test_encrypted_local_stream(self):
        pem = Ed25519PrivateKey.generate().private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.OpenSSH, ser.NoEncryption()
        )
        key = paramiko.Ed25519Key.from_private_key(io.StringIO(pem.decode()))
        cfg = mock_cfg()
        cfg.fingerprint = "SHA256:" + base64.b64encode(
            hashlib.sha256(key.asbytes()).digest()
        ).decode().rstrip("=")
        client, server = socket.socketpair()
        errors = []
        payload = bytes(range(256)) * 257

        def serve():
            try:
                with server, paramiko.Transport(server) as tr:
                    tr.add_server_key(key)
                    auth = Server()
                    tr.start_server(server=auth)
                    ch = tr.accept(10)
                    self.assertTrue(auth.ready.wait(10))
                    ch.settimeout(10)
                    f = ch.makefile("rb")
                    ch.sendall(
                        json.dumps(
                            dict(verified=CONTAINER, run=RUN, volume=VOL, owner=VOL)
                        ).encode()
                        + b"\n"
                    )
                    self.assertEqual(json.loads(f.readline()), {"volume_ok": RUN})
                    self.assertEqual(f.read(len(payload)), payload)
                    ch.sendall(payload[::-1])
                    self.assertEqual(f.read(1), b"!")
                    ch.recv(1)
            except Exception as e:
                errors.append(e)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        with patch.object(socket, "create_connection", return_value=client):
            with h.channel(
                cfg,
                mock_container(),
                RUN,
                "gateway",
                identity(),
                False,
                lambda _: None,
                VOL,
                "student",
            ) as p:
                p.stdin.write(payload)
                self.assertEqual(p.stdout.read(len(payload)), payload[::-1])
                p.stdin.write(b"!")
                p.channel.shutdown_write()
                p.stdout.read(1)
        thread.join(12)
        self.assertFalse(thread.is_alive())
        if errors:
            raise errors[0]
