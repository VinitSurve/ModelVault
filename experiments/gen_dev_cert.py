#!/usr/bin/env python3
"""Generate an ephemeral self-signed TLS certificate for Phase 1 LAN PoC testing.

Outputs PEM files (server.crt, server.key) to the given directory (never commit them).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import ipaddress
import pathlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def generate_cert(out_dir: pathlib.Path, ips: list[str], days: int = 7) -> tuple[pathlib.Path, pathlib.Path, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, f"ModelVault-PoC-{ips[0]}"),
    ])
    san_entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
    for ip_str in ips:
        san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )

    cert_path = out_dir / "poc-cert.pem"
    key_path = out_dir / "poc-key.pem"
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)
    key_bytes = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_path.write_bytes(cert_bytes)
    key_path.write_bytes(key_bytes)
    fingerprint = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    return cert_path, key_path, fingerprint


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--ip", action="append", default=["192.168.0.108", "127.0.0.1"])
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    # Deduplicate preserving order
    ips = list(dict.fromkeys(args.ip))
    cert_path, key_path, fp = generate_cert(pathlib.Path(args.out_dir), ips, args.days)
    print(f"cert={cert_path}")
    print(f"key={key_path}")
    print(f"sha256_der={fp}")


if __name__ == "__main__":
    main()
