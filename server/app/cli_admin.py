"""Server-side bootstrap & administration CLI (init DB, backup, bootstrap admin key, dev TLS cert)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import ipaddress
import json
import pathlib

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.core.config import Settings
from app.database.db import Database
from app.security.keys import ALL_SCOPES
from app.services.auth_service import AuthService


def _gen_cert(out_dir: pathlib.Path, ips: list[str], days: int) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"ModelVault-{ips[0]}")])
    san: list[x509.GeneralName] = [x509.DNSName("localhost")]
    for ip_str in dict.fromkeys(ips):
        san.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path = out_dir / "server-cert.pem"
    key_path = out_dir / "server-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    fp = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    return {"cert": str(cert_path), "key": str(key_path), "sha256_der": fp}


def main() -> None:
    parser = argparse.ArgumentParser(prog="modelvault-server", description="ModelVault server admin & runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="Create storage dirs and apply SQLite migrations")

    bp = sub.add_parser("backup-db", help="Create a consistent SQLite backup")
    bp.add_argument("--dest", required=True)

    boot = sub.add_parser("bootstrap", help="Create initial admin device, default project, and full-scope API key")
    boot.add_argument("--device-name", default="admin-console")
    boot.add_argument("--platform", default="windows")
    boot.add_argument("--project-name", default="default")
    boot.add_argument("--key-name", default="bootstrap-admin")

    cert_p = sub.add_parser("gen-cert", help="Generate self-signed SAN TLS certificate for local LAN HTTPS")
    cert_p.add_argument("--out-dir", required=True)
    cert_p.add_argument("--ip", action="append", required=True)
    cert_p.add_argument("--days", type=int, default=365)

    run_p = sub.add_parser("serve", help="Run the ModelVault API server with Uvicorn")
    run_p.add_argument("--host", default="")
    run_p.add_argument("--port", type=int, default=0)

    args = parser.parse_args()
    settings = Settings()
    settings.ensure_dirs()
    db = Database(settings.db_path, settings.migrations_dir)

    if args.cmd == "init-db":
        applied = db.migrate()
        ok, msg = db.integrity_check()
        print(json.dumps({"storage_dir": str(settings.storage_dir), "db_path": str(settings.db_path), "applied_migrations": applied, "integrity": msg}, indent=2))
    elif args.cmd == "backup-db":
        db.migrate()
        dest = db.backup_to(pathlib.Path(args.dest))
        print(json.dumps({"backup_path": str(dest)}, indent=2))
    elif args.cmd == "bootstrap":
        db.migrate()
        svc = AuthService(db, key_pepper=settings.key_pepper, env=settings.env)
        try:
            dev = svc.get_device(args.device_name)
        except Exception:
            dev = svc.create_device(name=args.device_name, platform=args.platform)
        try:
            proj = svc.get_project(args.project_name)
        except Exception:
            proj = svc.create_project(name=args.project_name, description="Default ModelVault project")
        key = svc.create_api_key(
            device_id=dev["id"],
            project_id=proj["id"],
            scopes=sorted(ALL_SCOPES),
            name=args.key_name,
        )
        print(json.dumps(key, indent=2))
        print("\nWARNING: Save plaintext_key now in your credential manager/Keychain. It will NOT be shown again.")
    elif args.cmd == "gen-cert":
        ips = ["127.0.0.1", *args.ip]
        print(json.dumps(_gen_cert(pathlib.Path(args.out_dir), ips, args.days), indent=2))
    elif args.cmd == "serve":
        host = args.host or settings.host
        port = args.port or settings.port
        kwargs = {}
        if settings.tls_cert and settings.tls_key:
            kwargs["ssl_certfile"] = settings.tls_cert
            kwargs["ssl_keyfile"] = settings.tls_key
        uvicorn.run("app.main:create_app", factory=True, host=host, port=port, **kwargs)


if __name__ == "__main__":
    main()
