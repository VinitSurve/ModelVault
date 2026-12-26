"""Server-side bootstrap & administration CLI (init DB, backup, bootstrap admin key, dev TLS cert)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import ipaddress
import json
import pathlib
import secrets
import sys

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.core.config import Settings
from app.database.db import Database
from app.security.audit import record_audit_event
from app.security.keys import ALL_SCOPES
from app.services.auth_service import AuthService

KEYRING_ADMIN_SERVICE = "modelvault-server-admin"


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


def _init_pepper(env_file: pathlib.Path) -> dict[str, str]:
    """Idempotently ensure MODELVAULT_KEY_PEPPER exists in env_file without printing it."""
    env_file.parent.mkdir(parents=True, exist_ok=True)
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.is_file() else []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("MODELVAULT_KEY_PEPPER="):
            val = stripped.split("=", 1)[1].strip()
            if val and not val.startswith("CHANGE_ME"):
                return {"status": "already_present", "env_file": str(env_file)}
    pepper = secrets.token_hex(32)
    out_lines = [l for l in lines if not l.strip().startswith("MODELVAULT_KEY_PEPPER=")]
    out_lines.append(f"MODELVAULT_KEY_PEPPER={pepper}")
    env_file.write_text("\n".join(out_lines) + "\n", encoding="ascii")
    return {"status": "created", "env_file": str(env_file)}


def _has_active_admin_key(svc: AuthService) -> bool:
    import datetime

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for k in svc.list_api_keys():
        if k["status"] != "active" or "keys:manage" not in k["scopes"]:
            continue
        exp = k.get("expires_at")
        if exp and exp <= now:
            continue
        return True
    return False


def _run_bootstrap(
    *,
    db: Database,
    settings: Settings,
    device_name: str,
    platform: str,
    project_name: str,
    key_name: str,
    expires_days: int,
    allow_additional: bool,
    store_keyring: bool,
    allow_plaintext_stdout: bool,
) -> dict:
    db.migrate()
    svc = AuthService(db, key_pepper=settings.key_pepper, env=settings.env)
    if not allow_additional and _has_active_admin_key(svc):
        raise RuntimeError(
            "An active admin key with 'keys:manage' already exists. Pass --allow-additional only if intentional."
        )
    if not store_keyring and not allow_plaintext_stdout and not sys.stdout.isatty():
        raise RuntimeError(
            "Refusing to write plaintext bootstrap key to non-TTY stdout. Use --store-keyring (recommended) or pass --allow-plaintext-stdout."
        )
    try:
        dev = svc.get_device(device_name)
    except Exception:
        dev = svc.create_device(name=device_name, platform=platform)
    try:
        proj = svc.get_project(project_name)
    except Exception:
        proj = svc.create_project(name=project_name, description="Default ModelVault project")

    exp = expires_days if expires_days > 0 else None
    key = svc.create_api_key(
        device_id=dev["id"],
        project_id=proj["id"],
        scopes=sorted(ALL_SCOPES),
        name=key_name,
        expires_in_days=exp,
    )
    if store_keyring:
        import keyring

        plaintext = key.pop("plaintext_key")
        account = f"{device_name}:{key['prefix']}"
        try:
            keyring.set_password(KEYRING_ADMIN_SERVICE, account, plaintext)
        except Exception as exc:
            svc.revoke_api_key(key["id"])
            raise RuntimeError(
                f"Failed to store bootstrap key in OS keyring; newly created key {key['prefix']} was revoked."
            ) from exc
        key["keyring_service"] = KEYRING_ADMIN_SERVICE
        key["keyring_account"] = account

    record_audit_event(
        db,
        event_type="bootstrap.key_created",
        api_key_id=key["id"],
        device_id=dev["id"],
        project_id=proj["id"],
        resource_type="api_key",
        resource_id=key["id"],
        details={
            "prefix": key["prefix"],
            "expires_at": key["expires_at"],
            "stored_in_keyring": store_keyring,
        },
    )
    return key


def main() -> None:
    parser = argparse.ArgumentParser(prog="modelvault-server", description="ModelVault server admin & runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="Create storage dirs and apply SQLite migrations")

    ip = sub.add_parser("init-pepper", help="Idempotently generate MODELVAULT_KEY_PEPPER into .env without printing it")
    ip.add_argument("--env-file", default=".env")

    bp = sub.add_parser("backup-db", help="Create a consistent SQLite backup")
    bp.add_argument("--dest", required=True)

    boot = sub.add_parser("bootstrap", help="Create initial guarded admin device, default project, and short-lived API key")
    boot.add_argument("--device-name", default="admin-console")
    boot.add_argument("--platform", default="windows")
    boot.add_argument("--project-name", default="default")
    boot.add_argument("--key-name", default="bootstrap-admin")
    boot.add_argument("--expires-days", type=int, default=7, help="Expiry in days (default 7; 0 for no expiry)")
    boot.add_argument("--allow-additional", action="store_true", help="Allow creating another active keys:manage key")
    boot.add_argument("--store-keyring", action="store_true", help="Store plaintext key directly in OS credential store instead of printing it")
    boot.add_argument("--allow-plaintext-stdout", action="store_true", help="Explicitly allow printing plaintext key when stdout is not a TTY")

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
    elif args.cmd == "init-pepper":
        print(json.dumps(_init_pepper(pathlib.Path(args.env_file)), indent=2))
    elif args.cmd == "backup-db":
        db.migrate()
        dest = db.backup_to(pathlib.Path(args.dest))
        print(json.dumps({"backup_path": str(dest)}, indent=2))
    elif args.cmd == "bootstrap":
        try:
            key = _run_bootstrap(
                db=db,
                settings=settings,
                device_name=args.device_name,
                platform=args.platform,
                project_name=args.project_name,
                key_name=args.key_name,
                expires_days=args.expires_days,
                allow_additional=args.allow_additional,
                store_keyring=args.store_keyring,
                allow_plaintext_stdout=args.allow_plaintext_stdout,
            )
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        print(json.dumps(key, indent=2))
        if "plaintext_key" in key:
            print("\nWARNING: Save plaintext_key now in your credential manager/Keychain. It will NOT be shown again.")
    elif args.cmd == "gen-cert":
        ips = [*args.ip, "127.0.0.1"]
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
