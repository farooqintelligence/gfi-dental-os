import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


repository_root = Path(__file__).resolve().parents[1]


class WorkforceApiTests(unittest.TestCase):
    def test_api_authentication_tenant_scope_and_approval_flow(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-api-") as directory:
            dental_path = Path(directory) / "isolated-dental.db"
            workforce_path = Path(directory) / "isolated-workforce.db"
            script = r'''
from fastapi.testclient import TestClient
from app.api.v1.deps import verify_active_dentist
from app.main import app
from app.models.models import User
from app.workforce.handlers import handler_registry

handler_registry.register(
    "test.privileged",
    lambda input_data: {"accepted": True},
    required_permission="reports.export",
    replace=True,
)

with TestClient(app) as client:
    assert client.get("/api/v1/workforce/agents").status_code == 401

    identity = {
        "user": User(
            id=71,
            clinic_id=41,
            email="a@example.test",
            role="CLINIC_ADMIN",
        )
    }
    app.dependency_overrides[verify_active_dentist] = lambda: identity["user"]

    response = client.post("/api/v1/workforce/agents", json={
        "agent_key": "local.echo",
        "display_name": "Clinic Echo",
        "role": "task_executor",
        "instructions": "Echo structured input.",
        "capabilities": [],
        "max_retries": 1,
    })
    assert response.status_code == 201, response.text
    agent_id = response.json()["id"]

    identity["user"] = User(
        id=74,
        clinic_id=41,
        email="tenant-admin@example.test",
        role="TENANT_ADMIN",
    )
    tenant_admin_response = client.post("/api/v1/workforce/agents", json={
        "agent_key": "tenant.echo",
        "display_name": "Tenant Echo",
        "role": "task_executor",
        "instructions": "Echo structured input for this tenant.",
        "capabilities": [],
        "max_retries": 1,
    })
    assert tenant_admin_response.status_code == 201, tenant_admin_response.text

    identity["user"] = User(
        id=71,
        clinic_id=41,
        email="a@example.test",
        role="CLINIC_ADMIN",
    )
    task_response = client.post("/api/v1/workforce/tasks", json={
        "agent_id": agent_id,
        "handler_key": "local.echo",
        "input_data": {"message": "clinic scoped"},
    })
    assert task_response.status_code == 201, task_response.text
    task_id = task_response.json()["id"]

    identity["user"] = User(id=72, clinic_id=99, email="b@example.test")
    assert client.get(f"/api/v1/workforce/tasks/{task_id}").status_code == 404
    assert client.get("/api/v1/workforce/agents").json() == []

    identity["user"] = User(
        id=71,
        clinic_id=41,
        email="a@example.test",
        role="CLINIC_ADMIN",
    )
    privileged_response = client.post("/api/v1/workforce/agents", json={
        "agent_key": "reporting.agent",
        "display_name": "Reporting Agent",
        "role": "reporting",
        "instructions": "Prepare approved reports.",
        "capabilities": ["reports.export"],
    })
    assert privileged_response.status_code == 201, privileged_response.text
    privileged_agent_id = privileged_response.json()["id"]

    grant_response = client.put(
        f"/api/v1/workforce/agents/{privileged_agent_id}/permissions",
        json={"permission": "reports.export", "requires_approval": True},
    )
    assert grant_response.status_code == 200, grant_response.text
    identity["user"] = User(
        id=73,
        clinic_id=41,
        email="dentist@example.test",
        role="DENTIST",
    )
    denied_grant = client.put(
        f"/api/v1/workforce/agents/{privileged_agent_id}/permissions",
        json={"permission": "reports.export", "requires_approval": False},
    )
    assert denied_grant.status_code == 403
    identity["user"] = User(
        id=71,
        clinic_id=41,
        email="a@example.test",
        role="CLINIC_ADMIN",
    )

    privileged_task_response = client.post("/api/v1/workforce/tasks", json={
        "agent_id": privileged_agent_id,
        "handler_key": "test.privileged",
        "input_data": {},
    })
    assert privileged_task_response.status_code == 201, privileged_task_response.text
    privileged_task_id = privileged_task_response.json()["id"]
    assert privileged_task_response.json()["status"] == "awaiting_approval"

    self_approval = client.post(
        f"/api/v1/workforce/tasks/{privileged_task_id}/approval",
        json={"approved": True},
    )
    assert self_approval.status_code == 403

    identity["user"] = User(
        id=72,
        clinic_id=41,
        email="b@example.test",
        role="DENTIST",
    )
    approved = client.post(
        f"/api/v1/workforce/tasks/{privileged_task_id}/approval",
        json={"approved": True, "reason": "Reviewed by another clinic user."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    assert client.get(
        f"/api/v1/workforce/tasks/{privileged_task_id}"
    ).json()["status"] == "pending"
'''
            environment = os.environ.copy()
            environment.update(
                {
                    "APP_ENV": "test",
                    "DATABASE_URL": f"sqlite:///{dental_path}",
                    "GFI_WORKFORCE_DATABASE_URL": f"sqlite:///{workforce_path}",
                    "GFI_INIT_DATABASE": "false",
                    "GFI_INIT_WORKFORCE_DATABASE": "true",
                    "GFI_WORKFORCE_WORKER_ENABLED": "false",
                    "JWT_SECRET_KEY": "isolated-test-jwt-secret-not-for-production",
                }
            )
            process = subprocess.run(
                [sys.executable, "-B", "-c", script],
                cwd=repository_root,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertFalse(dental_path.exists())
            self.assertTrue(workforce_path.exists())

    def test_application_lifespan_starts_single_local_worker(self):
        with tempfile.TemporaryDirectory(
            prefix="gfi-workforce-lifespan-"
        ) as directory:
            dental_path = Path(directory) / "isolated-dental.db"
            workforce_path = Path(directory) / "isolated-workforce.db"
            script = r'''
from fastapi.testclient import TestClient
from app.main import app

with TestClient(app):
    pass
'''
            environment = os.environ.copy()
            environment.update(
                {
                    "APP_ENV": "development",
                    "DATABASE_URL": f"sqlite:///{dental_path}",
                    "GFI_WORKFORCE_DATABASE_URL": f"sqlite:///{workforce_path}",
                    "GFI_INIT_DATABASE": "false",
                    "GFI_INIT_WORKFORCE_DATABASE": "true",
                    "GFI_WORKFORCE_WORKER_ENABLED": "true",
                    "JWT_SECRET_KEY": "isolated-test-jwt-secret-not-for-production",
                }
            )
            process = subprocess.run(
                [sys.executable, "-B", "-c", script],
                cwd=repository_root,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertFalse(dental_path.exists())
            self.assertTrue(workforce_path.exists())


if __name__ == "__main__":
    unittest.main()
