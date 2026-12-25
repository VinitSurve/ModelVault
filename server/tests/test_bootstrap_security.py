"""Tests for hardened bootstrap, pepper generation, cert CN/SAN, and keyring handoff."""

from __future__ import annotations

import pathlib
import sys
import types
from unittest.mock import patch

import pytest
from cryptography import x509
from cryptography.x509.oid import NameOID

from app.cli_admin import KEYRING_ADMIN_SERVICE, _gen_cert, _init_pepper, _run_bootstrap
from app.core.config import Settings
from app.database.db import Database
from app.services.auth_service import AuthService


def _make_db_settings(tmp_path: pathlib.Path) -> tuple[Database, Settings]:
    storage = tmp_path / "models"
    storage.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        storage_dir=storage,
        db_path=tmp_path / "test.db",
        key_pepper="test-pepper-0123456789abcdef",
        env="production",
    )
    migrations_dir = pathlib.Path(__file__).resolve().parents[1] / "migrations"
    db = Database(settings.db_path, migrations_dir)
    db.migrate()
    return db, settings


def test_init_pepper_creates_silently_and_is_idempotent(tmp_path: pathlib.Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MODELVAULT_PORT=8443\nMODELVAULT_KEY_PEPPER=CHANGE_ME_LOCAL\n", encoding="ascii")

    res1 = _init_pepper(env_file)
    assert res1["status"] == "created"
    assert "pepper" not in str(res1).lower() or "MODELVAULT" not in str(res1)
    content1 = env_file.read_text(encoding="ascii")
    pepper_lines = [l for l in content1.splitlines() if l.startswith("MODELVAULT_KEY_PEPPER=")]
    assert len(pepper_lines) == 1
    pepper1 = pepper_lines[0].split("=", 1)[1]
    assert len(pepper1) == 64
    assert all(c in "0123456789abcdef" for c in pepper1)

    res2 = _init_pepper(env_file)
    assert res2["status"] == "already_present"
    assert env_file.read_text(encoding="ascii") == content1


def test_gen_cert_sets_lan_ip_as_cn_and_includes_sans(tmp_path: pathlib.Path) -> None:
    out = _gen_cert(tmp_path / "certs", ["192.168.0.108", "127.0.0.1"], days=30)
    cert = x509.load_pem_x509_certificate(pathlib.Path(out["cert"]).read_bytes())
    cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    assert cn == "ModelVault-192.168.0.108"
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    ips = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    dns = san.get_values_for_type(x509.DNSName)
    assert "192.168.0.108" in ips
    assert "127.0.0.1" in ips
    assert "localhost" in dns


def test_bootstrap_refuses_non_tty_stdout_without_flag(tmp_path: pathlib.Path) -> None:
    db, settings = _make_db_settings(tmp_path)
    with patch("sys.stdout.isatty", return_value=False):
        with pytest.raises(RuntimeError, match="non-TTY stdout"):
            _run_bootstrap(
                db=db,
                settings=settings,
                device_name="win-admin",
                platform="windows",
                project_name="personal",
                key_name="boot",
                expires_days=7,
                allow_additional=False,
                store_keyring=False,
                allow_plaintext_stdout=False,
            )


def test_bootstrap_store_keyring_omits_plaintext_and_audits(tmp_path: pathlib.Path) -> None:
    db, settings = _make_db_settings(tmp_path)
    stored: dict[tuple[str, str], str] = {}
    fake_keyring = types.SimpleNamespace(
        set_password=lambda svc, acct, secret: stored.__setitem__((svc, acct), secret)
    )
    with patch.dict(sys.modules, {"keyring": fake_keyring}):
        res = _run_bootstrap(
            db=db,
            settings=settings,
            device_name="win-admin",
            platform="windows",
            project_name="personal",
            key_name="boot",
            expires_days=7,
            allow_additional=False,
            store_keyring=True,
            allow_plaintext_stdout=False,
        )

    assert "plaintext_key" not in res
    assert res["expires_at"] is not None
    assert res["keyring_service"] == KEYRING_ADMIN_SERVICE
    assert res["keyring_account"] == f"win-admin:{res['prefix']}"
    secret = stored[(KEYRING_ADMIN_SERVICE, res["keyring_account"])]
    assert secret.startswith(res["prefix"])

    # Audit event exists and contains no secret
    with db.session() as conn:
        row = conn.execute(
            "SELECT event_type, details_json FROM audit_events WHERE event_type = 'bootstrap.key_created'"
        ).fetchone()
    assert row is not None
    assert secret not in row["details_json"]

    # Duplicate active admin key refused without --allow-additional
    with patch.dict(sys.modules, {"keyring": fake_keyring}):
        with pytest.raises(RuntimeError, match="already exists"):
            _run_bootstrap(
                db=db,
                settings=settings,
                device_name="win-admin-2",
                platform="windows",
                project_name="personal",
                key_name="boot-2",
                expires_days=7,
                allow_additional=False,
                store_keyring=True,
                allow_plaintext_stdout=False,
            )


def test_bootstrap_revokes_key_if_keyring_write_fails(tmp_path: pathlib.Path) -> None:
    db, settings = _make_db_settings(tmp_path)

    def _boom(_svc: str, _acct: str, _secret: str) -> None:
        raise OSError("keyring locked")

    fake_keyring = types.SimpleNamespace(set_password=_boom)
    with patch.dict(sys.modules, {"keyring": fake_keyring}):
        with pytest.raises(RuntimeError, match="revoked"):
            _run_bootstrap(
                db=db,
                settings=settings,
                device_name="win-admin",
                platform="windows",
                project_name="personal",
                key_name="boot",
                expires_days=7,
                allow_additional=False,
                store_keyring=True,
                allow_plaintext_stdout=False,
            )

    svc = AuthService(db, key_pepper=settings.key_pepper, env=settings.env)
    keys = svc.list_api_keys()
    assert len(keys) == 1
    assert keys[0]["status"] == "revoked"
