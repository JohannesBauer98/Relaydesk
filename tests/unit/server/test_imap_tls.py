"""Loopback-only IMAP conversation with an ephemeral TLS certificate."""

import os
import socketserver
import ssl
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from server.integrations import mail


def certificate(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(minutes=5))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    path = Path(directory) / "cert.pem"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keyfile = Path(directory) / "key.pem"
    keyfile.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(path, keyfile)
    return ctx, str(path)


class Inbox(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"* OK IMAP4rev1 test\r\n")
        while line := self.rfile.readline():
            tag, cmd, *_ = line.split()
            self.server.commands.append(line)
            if cmd == b"CAPABILITY":
                self.wfile.write(b"* CAPABILITY IMAP4rev1\r\n")
            elif cmd == b"EXAMINE":
                self.wfile.write(
                    b"* 1 EXISTS\r\n* OK [UIDVALIDITY 17] valid\r\n* OK [UIDNEXT 3] next\r\n"
                )
            elif cmd == b"UID":
                raw = b"From: Inbox <Sender@example.org>\r\nSubject: Status\r\n\r\n"
                self.wfile.write(
                    b'* 1 FETCH (UID 2 INTERNALDATE "20-Dec-2026 10:00:00 +0100" BODY[HEADER.FIELDS (FROM SUBJECT)] {'
                    + str(len(raw)).encode()
                    + b"}\r\n"
                    + raw
                    + b")\r\n"
                )
            elif cmd == b"LOGOUT":
                self.wfile.write(b"* BYE logged out\r\n")
            elif cmd != b"LOGIN":
                self.wfile.write(tag + b" BAD unsupported\r\n")
                continue
            self.wfile.write(tag + b" OK done\r\n")
            if cmd == b"LOGOUT":
                return


class ImapTLS(unittest.TestCase):
    def test_inbox(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            socketserver.TCPServer(("127.0.0.1", 0), Inbox) as server,
        ):
            ctx, ca = certificate(tmp)
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
            server.commands = []
            env = dict(
                MAIL_PROVIDER="imap",
                MAIL_IMAP_HOST="localhost",
                MAIL_IMAP_USERNAME="test",
                MAIL_IMAP_PASSWORD="fixture",
                MAIL_IMAP_PORT=str(server.server_address[1]),
                SSL_CERT_FILE=ca,
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, env):
                    messages, cursor = mail.fetch({"validity": 17, "next": 2})
            finally:
                server.shutdown()
                thread.join(2)
            self.assertEqual(cursor, {"validity": 17, "next": 3, "more": False})
            self.assertEqual(messages[0]["sender"], "sender@example.org")
            self.assertEqual(messages[0]["subject"], "Status")
            self.assertEqual(messages[0]["id"], "17:2")
            self.assertTrue(any(b"BODY.PEEK" in line for line in server.commands))
