"""Security tests: auth, scopes, hashing at rest, rotation, revocation, expiration, audit."""

from __future__ import annotations

import datetime


def test_auth_missing_invalid_and_scopes(env):
    c = env["client"]
    assert c.get("/api/v1/models").status_code == 401
    assert c.get("/api/v1/models", headers={"Authorization": "Bearer mv_live_00000000_wrong"}).status_code == 401
    assert c.get("/api/v1/models", headers={"Authorization": "Basic abc"}).status_code == 401

    # Read-only key: can list, cannot manage/infer/audit/keys/status
    assert c.get("/api/v1/models", headers=env["ro_hdr"]).status_code == 200
    assert c.get("/api/v1/status", headers=env["ro_hdr"]).status_code == 403
    assert c.get("/api/v1/keys", headers=env["ro_hdr"]).status_code == 403
    assert c.get("/api/v1/audit", headers=env["ro_hdr"]).status_code == 403
    assert c.post("/api/v1/inference/chat", headers=env["ro_hdr"], json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 403
    audit = c.get("/api/v1/audit?limit=100", headers=env["admin_hdr"])
    assert "auth.forbidden" in {e["event_type"] for e in audit.json()["items"]}


def test_plaintext_key_never_stored_and_lifecycle(env):
    c = env["client"]
    db = env["app"].state.db
    admin_hdr = env["admin_hdr"]

    created = c.post("/api/v1/keys", headers=admin_hdr, json={
        "name": "temp-key",
        "device_id": env["device"]["id"],
        "project_id": env["project"]["id"],
        "scopes": ["models:list", "status:read"],
        "expires_in_days": 30,
    })
    assert created.status_code == 201
    data = created.json()
    pt = data["plaintext_key"]
    assert pt.startswith("mv_live_")

    # Verify DB stores only hash, NEVER plaintext
    with db.session() as conn:
        row = conn.execute("SELECT key_hash FROM api_keys WHERE id = ?;", (data["id"],)).fetchone()
        assert row is not None
        assert pt not in row["key_hash"]
        assert len(row["key_hash"]) == 64  # HMAC-SHA-256 hex

    # List endpoint never returns plaintext_key or key_hash
    keys_list = c.get("/api/v1/keys", headers=admin_hdr).json()["items"]
    entry = next(k for k in keys_list if k["id"] == data["id"])
    assert "plaintext_key" not in entry
    assert "key_hash" not in entry

    # Key works
    temp_hdr = {"Authorization": f"Bearer {pt}"}
    assert c.get("/api/v1/status", headers=temp_hdr).status_code == 200

    # Rotate key (revokes previous)
    rot = c.post(f"/api/v1/keys/{data['id']}/rotate", headers=admin_hdr, json={"revoke_previous": True})
    assert rot.status_code == 200
    rot_data = rot.json()
    assert rot_data["rotated_from_id"] == data["id"]
    assert c.get("/api/v1/status", headers=temp_hdr).status_code == 401
    new_hdr = {"Authorization": f"Bearer {rot_data['plaintext_key']}"}
    assert c.get("/api/v1/status", headers=new_hdr).status_code == 200

    # Rotate key without JSON body (defaults apply)
    rot_no_body = c.post(f"/api/v1/keys/{rot_data['id']}/rotate", headers=admin_hdr)
    assert rot_no_body.status_code == 200
    rot2_data = rot_no_body.json()
    assert rot2_data["rotated_from_id"] == rot_data["id"]
    assert c.get("/api/v1/status", headers=new_hdr).status_code == 401
    new_hdr2 = {"Authorization": f"Bearer {rot2_data['plaintext_key']}"}
    assert c.get("/api/v1/status", headers=new_hdr2).status_code == 200

    # Revoke rotated key
    rev = c.post(f"/api/v1/keys/{rot2_data['id']}/revoke", headers=admin_hdr)
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert c.get("/api/v1/status", headers=new_hdr2).status_code == 401

    # Expired key rejected
    past = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_key = env["app"].state.auth_service.create_api_key(
        device_id=env["device"]["id"], project_id=env["project"]["id"], scopes=["models:list"], name="expired"
    )
    with db.transaction() as conn:
        conn.execute("UPDATE api_keys SET expires_at = ? WHERE id = ?;", (past, exp_key["id"]))
    assert c.get("/api/v1/models", headers={"Authorization": f"Bearer {exp_key['plaintext_key']}"}).status_code == 401

    # Audit events captured and do NOT contain plaintext keys
    audit = c.get("/api/v1/audit?limit=100", headers=admin_hdr)
    assert audit.status_code == 200
    raw_audit = audit.text
    assert pt not in raw_audit
    assert rot_data["plaintext_key"] not in raw_audit
    event_types = {e["event_type"] for e in audit.json()["items"]}
    assert {"auth.failed", "key.created", "key.rotated", "key.revoked"}.issubset(event_types)


def test_device_revocation_cascades_to_keys(env):
    c = env["client"]
    dev = c.post("/api/v1/devices", headers=env["admin_hdr"], json={"name": "guest-mac", "platform": "macos"}).json()
    key = c.post("/api/v1/keys", headers=env["admin_hdr"], json={
        "device_id": dev["id"], "project_id": env["project"]["id"], "scopes": ["models:list"], "name": "guest"
    }).json()
    gh = {"Authorization": f"Bearer {key['plaintext_key']}"}
    assert c.get("/api/v1/models", headers=gh).status_code == 200
    assert c.post(f"/api/v1/devices/{dev['id']}/revoke", headers=env["admin_hdr"]).status_code == 200
    assert c.get("/api/v1/models", headers=gh).status_code == 401


def test_db_backup_and_integrity(env):
    db = env["app"].state.db
    ok, msg = db.integrity_check()
    assert ok and msg == "ok"
    backup = env["tmp_path"] / "backup.db"
    db.backup_to(backup)
    assert backup.exists() and backup.stat().st_size > 0
