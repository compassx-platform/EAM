from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.services.compassx_users import CompassxUserError


def test_standalone_profile_uses_app_user_and_person_groups(client: TestClient):
    admin = client.get("/api/auth/me")
    assert admin.status_code == 200, admin.text
    body = admin.json()
    assert body["display_name"] == "Alex Admin"
    assert body["email"] == "admin@compassx.io"
    assert body["actor_id"] == "admin@compassx.io"
    assert body["person_id"] == "ADMIN"
    assert body["groups"] == []
    assert "Admin" in body["roles"]
    assert body["active"] is True

    alice = client.get("/api/auth/me", headers={"X-Actor-Id": "alice.safety@compassx.io"})
    assert alice.status_code == 200, alice.text
    alice_body = alice.json()
    assert alice_body["display_name"] == "Alice Vance (Safety Officer)"
    assert alice_body["email"] == "alice.safety@compassx.io"
    assert alice_body["actor_id"] == "alice.safety@compassx.io"
    assert alice_body["person_id"] == "ALICE.SAFETY"
    assert alice_body["groups"] == ["MAINT_CREW_B"]
    assert "Safety Officer" in alice_body["roles"]


def test_fallback_profile_uses_person_or_actor_id(client: TestClient):
    person_only = client.get("/api/auth/me", headers={"X-Actor-Id": "ALICE.SAFETY"})
    assert person_only.status_code == 200, person_only.text
    person_body = person_only.json()
    assert person_body["display_name"] == "Alice Vance (Safety Officer)"
    assert person_body["person_id"] == "ALICE.SAFETY"
    assert person_body["groups"] == ["MAINT_CREW_B"]

    unknown = client.get("/api/auth/me", headers={"X-Actor-Id": "NO.SUCH.PERSON"})
    assert unknown.status_code == 200, unknown.text
    unknown_body = unknown.json()
    assert unknown_body["display_name"] == "NO.SUCH.PERSON"
    assert unknown_body["person_id"] is None
    assert unknown_body["groups"] == []


def test_compassx_profile_uses_live_user_and_groups(client: TestClient):
    me = {
        "id": "user-1",
        "email": "alice.safety@compassx.io",
        "display_name": "Alice From CompassX",
        "account_role": "account_viewer",
        "status": "active",
    }
    groups = [
        {"id": "g1", "name": "Workspace Admins", "source": "account", "member_count": 2},
        {"id": "g2", "name": "Operators", "source": "account", "member_count": 4},
    ]

    def fake_actor(token, workspace_id, workspace_slug):
        assert token == "user-jwt"
        return "alice.safety@compassx.io", ["workspace_admin"], me

    def fake_groups(token, workspace_slug):
        assert token == "user-jwt"
        return groups

    with patch("backend.routers.auth.actor_from_compassx", side_effect=fake_actor), patch(
        "backend.routers.auth.fetch_my_groups", side_effect=fake_groups
    ):
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Compassx-User-Token": "user-jwt",
                "X-Workspace-Id": "ws-1",
                "X-Workspace-Slug": "default",
            },
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Alice From CompassX"
    assert body["email"] == "alice.safety@compassx.io"
    assert body["actor_id"] == "alice.safety@compassx.io"
    assert body["person_id"] == "ALICE.SAFETY"
    assert body["groups"] == ["Workspace Admins", "Operators"]
    assert body["roles"] == ["workspace_admin"]
    assert body["active"] is True


def test_compassx_profile_keeps_identity_when_groups_fail(client: TestClient):
    me = {
        "id": "user-2",
        "email": "unmatched.user@example.com",
        "display_name": "Unmatched User",
        "account_role": "account_viewer",
        "status": "active",
    }

    def fake_actor(token, workspace_id, workspace_slug):
        return "unmatched.user@example.com", ["account_viewer"], me

    with patch("backend.routers.auth.actor_from_compassx", side_effect=fake_actor), patch(
        "backend.routers.auth.fetch_my_groups",
        side_effect=CompassxUserError(502, "CompassX returned invalid JSON"),
    ):
        response = client.get(
            "/api/auth/me",
            headers={
                "X-Compassx-User-Token": "user-jwt",
                "X-Workspace-Id": "ws-1",
                "X-Workspace-Slug": "default",
            },
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Unmatched User"
    assert body["email"] == "unmatched.user@example.com"
    assert body["person_id"] is None
    assert body["groups"] == []
    assert body["roles"] == ["account_viewer"]
