import os
from pathlib import Path

os.environ["EPB_DATABASE_URL"] = "sqlite:///./epb_ai_test.sqlite3"
os.environ["EPB_SEED_ADMIN_PASSWORD"] = "admin123"
os.environ["EPB_JWT_SECRET"] = "test-secret-with-at-least-thirty-two-bytes"
os.environ["EPB_INTEGRATION_API_KEY"] = "test-integration-key"

Path("epb_ai_test.sqlite3").unlink(missing_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.realtime import broker  # noqa: E402


def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login/json",
        json={"email": "admin@company.kz", "password": "admin123"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def customer_headers(client: TestClient, bin_value: str, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/customer/auth/register",
        json={
            "bin": bin_value,
            "organizationName": f"Customer {bin_value}",
            "fullName": "Customer Admin",
            "email": email,
            "password": "secret123",
        },
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def reference_region_name(client: TestClient, region_id: str) -> str:
    response = client.get("/api/v1/reference/regions/")
    assert response.status_code == 200
    for item in response.json()["items"]:
        if str(item["value"]) == str(region_id):
            return item["label"]
    raise AssertionError(f"Region {region_id} was not seeded")


def customer_object_payload(region_name: str, **overrides):
    payload = {
        "name": "Customer validation object",
        "type": "factory",
        "hazardIndustry": "oil_gas",
        "hazardType": "Oil and gas",
        "registrationNumber": "OPO-VALIDATION-001",
        "regionId": "06",
        "regionName": region_name,
        "geo": {"latitude": 47.116, "longitude": 51.883},
        "productionSite": "Validation site",
        "workshop": "Validation workshop",
    }
    payload.update(overrides)
    return payload


def test_auth_and_supervisor_contracts():
    with TestClient(app) as client:
        headers = auth_headers(client)

        me = client.get("/api/v1/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["permissions"]

        dashboard = client.get("/api/v1/supervisor/dashboard", headers=headers)
        assert dashboard.status_code == 200
        assert "objectsRequiringAttention" in dashboard.json()

        objects = client.get("/api/v1/supervisor/objects", headers=headers)
        assert objects.status_code == 200
        first_object = objects.json()["items"][0]
        assert isinstance(first_object["riskIndex"], int)
        assert first_object["status"] in {"green", "yellow", "red"}

        map_objects = client.get("/api/v1/supervisor/objects/map", headers=headers)
        assert map_objects.status_code == 200
        assert "objects" in map_objects.json()

        details = client.get(
            f"/api/v1/supervisor/objects/{first_object['id']}", headers=headers
        )
        assert details.status_code == 200
        assert "equipment" in details.json()


def test_mutations_profile_map_and_integrations():
    with TestClient(app) as client:
        headers = auth_headers(client)

        patch = client.patch(
            "/api/v1/supervisor/objects/obj-kaz-001",
            headers=headers,
            json={"riskIndex": 82, "isAcknowledged": True},
        )
        assert patch.status_code == 200
        assert patch.json()["riskIndex"] == 82
        assert patch.json()["isAcknowledged"] is True

        equipment = client.post(
            "/api/v1/supervisor/objects/obj-kaz-001/equipment",
            headers=headers,
            json={"name": "Test valve", "criticality": "medium"},
        )
        assert equipment.status_code == 200
        assert any(item["name"] == "Test valve" for item in equipment.json()["equipment"])

        prescription = client.post(
            "/api/v1/supervisor/prescriptions/presc-2026-0002/status",
            headers=headers,
            json={"status": "resolved", "comment": "done"},
        )
        assert prescription.status_code == 200
        assert prescription.json()["status"] == "resolved"

        inspection = client.post(
            "/api/v1/supervisor/inspections",
            headers=headers,
            json={
                "objectId": "obj-kaz-001",
                "plannedDate": "2026-06-20",
                "trigger": "scheduled",
            },
        )
        assert inspection.status_code == 201
        assert inspection.json()["objectId"] == "obj-kaz-001"

        profile_map = client.get("/api/v1/objects/map/", headers=headers)
        assert profile_map.status_code == 200
        assert profile_map.json()["type"] == "FeatureCollection"

        imported = client.post(
            "/api/v1/integrations/objects/import",
            headers={"X-API-Key": "test-integration-key"},
            json={
                "name": "External object",
                "regionId": "06",
                "regionName": "Атырауская область",
                "ownerId": "org-ext",
                "ownerName": "External Org",
                "geo": {"latitude": 47.1, "longitude": 51.9},
                "riskIndex": 72,
            },
        )
        assert imported.status_code == 201
        assert imported.json()["items"][0]["status"] == "red"


def test_customer_platform_contracts():
    with TestClient(app) as client:
        register = client.post(
            "/api/v1/customer/auth/register",
            json={
                "bin": "123456789012",
                "organizationName": "ТОО Customer Contract",
                "fullName": "Customer Admin",
                "email": "customer@example.kz",
                "password": "secret123",
            },
        )
        assert register.status_code == 201
        access_token = register.json()["access_token"]
        customer_headers = {"Authorization": f"Bearer {access_token}"}

        organization = client.patch(
            "/api/v1/customer/organization",
            headers=customer_headers,
            json={
                "legalAddress": {
                    "country": "Казахстан",
                    "regionId": "7",
                    "regionName": "Атырауская область",
                    "fullAddress": "Атырау, промышленная зона",
                },
                "contactPhone": "+7 700 000 00 00",
                "contactEmail": "customer@example.kz",
                "directorName": "Customer Director",
                "safetyResponsibleName": "Customer Safety",
            },
        )
        assert organization.status_code == 200
        assert organization.json()["status"] == "filled"

        created_object = client.post(
            "/api/v1/customer/objects",
            headers=customer_headers,
            json={
                "name": "Customer contract object",
                "type": "factory",
                "hazardIndustry": "oil_gas",
                "hazardType": "Добыча нефти и газа",
                "registrationNumber": "OPO-CUSTOMER-001",
                "regionId": "06",
                "regionName": "Атырауская область",
                "geo": {"latitude": 47.116, "longitude": 51.883},
                "productionSite": "Customer site",
                "workshop": "Customer workshop",
            },
        )
        assert created_object.status_code == 201
        assert created_object.json()["ownerId"] == "bin-123456789012"
        assert created_object.json()["hazardIndustry"] == "oil_gas"
        assert created_object.json()["hazardType"] == "Добыча нефти и газа"
        assert created_object.json()["isNew"] is True

        lookup = client.get(
            "/api/v1/customer/organizations/by-bin/123456789012",
            headers={"X-API-Key": "test-integration-key"},
        )
        assert lookup.status_code == 200
        assert lookup.json()["objectCount"] == 1

        headers = auth_headers(client)
        supervisor_objects = client.get(
            "/api/v1/supervisor/objects?search=Customer%20contract", headers=headers
        )
        assert supervisor_objects.status_code == 200
        assert supervisor_objects.json()["total"] == 1
        supervisor_object = supervisor_objects.json()["items"][0]
        assert supervisor_object["ownerId"] == "bin-123456789012"
        assert supervisor_object["hazardIndustry"] == "oil_gas"

        supervisor_organizations = client.get(
            "/api/v1/supervisor/organizations?search=Customer%20Contract",
            headers=headers,
        )
        assert supervisor_organizations.status_code == 200
        assert supervisor_organizations.json()["total"] == 1
        supervisor_organization = supervisor_organizations.json()["items"][0]
        assert supervisor_organization["id"] == "bin-123456789012"
        assert supervisor_organization["bin"] == "123456789012"
        assert supervisor_organization["objectCount"] == 1

        supervisor_organization_details = client.get(
            "/api/v1/supervisor/organizations/bin-123456789012",
            headers=headers,
        )
        assert supervisor_organization_details.status_code == 200
        assert supervisor_organization_details.json()["objectCount"] == 1
        assert supervisor_organization_details.json()["objects"][0]["id"] == created_object.json()["id"]

        executor_import = client.post(
            "/api/v1/integrations/customer-applications/import",
            headers={"X-API-Key": "test-integration-key"},
            json={
                "id": "executor-app-contract-001",
                "customerBin": "123456789012",
                "objectId": created_object.json()["id"],
                "objectName": created_object.json()["name"],
                "executorId": "executor-contract-001",
                "executorName": "Executor Contract",
                "executorOrganizationName": "Executor LLP",
                "executorRequestId": "REQ-EXECUTOR-001",
                "contractNumber": "CONTRACT-001",
                "documents": [
                    {
                        "id": "executor-doc-contract-001",
                        "fileName": "expert-conclusion.pdf",
                        "documentType": "expert_conclusion",
                        "mimeType": "application/pdf",
                        "size": 2048,
                        "url": "/uploads/executor/expert-conclusion.pdf",
                    }
                ],
            },
        )
        assert executor_import.status_code == 201
        assert executor_import.json()["items"][0]["status"] == "customer_review"
        assert executor_import.json()["documents"][0]["status"] == "customer_review"

        application_revision = client.post(
            "/api/v1/customer/applications/executor-app-contract-001/review",
            headers=customer_headers,
            json={"status": "needs_revision", "comment": "Clarify requested inspection scope"},
        )
        assert application_revision.status_code == 200
        assert application_revision.json()["status"] == "needs_revision"

        application_accept = client.post(
            "/api/v1/customer/applications/executor-app-contract-001/review",
            headers=customer_headers,
            json={"status": "accepted", "comment": "Scope confirmed"},
        )
        assert application_accept.status_code == 200
        assert application_accept.json()["status"] == "accepted_by_customer"

        customer_documents = client.get("/api/v1/customer/documents", headers=customer_headers)
        assert customer_documents.status_code == 200
        imported_document = next(
            item for item in customer_documents.json()["items"] if item["id"] == "executor-doc-contract-001"
        )
        assert imported_document["applicationId"] == "executor-app-contract-001"
        assert imported_document["status"] == "customer_review"

        revision = client.post(
            "/api/v1/customer/documents/executor-doc-contract-001/review",
            headers=customer_headers,
            json={"status": "needs_revision", "comment": "Need corrected signature"},
        )
        assert revision.status_code == 200
        assert revision.json()["status"] == "needs_revision"
        assert revision.json()["comments"][-1]["text"] == "Need corrected signature"

        hidden_for_supervisor = client.get(
            "/api/v1/supervisor/customer-documents",
            headers=headers,
        )
        assert hidden_for_supervisor.status_code == 200
        assert all(item["id"] != "executor-doc-contract-001" for item in hidden_for_supervisor.json()["items"])

        accepted = client.post(
            "/api/v1/customer/documents/executor-doc-contract-001/review",
            headers=customer_headers,
            json={"status": "accepted", "comment": "Document matches requirements"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["status"] == "accepted_by_customer"

        visible_for_supervisor = client.get(
            "/api/v1/supervisor/customer-documents",
            headers=headers,
        )
        assert visible_for_supervisor.status_code == 200
        accepted_document = next(
            item for item in visible_for_supervisor.json()["items"] if item["id"] == "executor-doc-contract-001"
        )
        assert accepted_document["organizationId"] == "bin-123456789012"
        assert accepted_document["objectId"] == created_object.json()["id"]
        assert accepted_document["status"] == "accepted_by_customer"


def test_customer_object_region_geo_validation_and_realtime():
    with TestClient(app) as client:
        region_name = reference_region_name(client, "06")
        headers = customer_headers(
            client,
            bin_value="123456789013",
            email="customer-validation@example.kz",
        )
        base_payload = customer_object_payload(region_name)

        missing_geo = base_payload.copy()
        missing_geo.pop("geo")
        response = client.post("/api/v1/customer/objects", headers=headers, json=missing_geo)
        assert response.status_code == 201
        assert response.json()["regionName"] == region_name

        response = client.post(
            "/api/v1/customer/objects",
            headers=headers,
            json=customer_object_payload(region_name, regionId="999"),
        )
        assert response.status_code == 201
        assert response.json()["regionName"] == region_name

        response = client.post(
            "/api/v1/customer/objects",
            headers=headers,
            json=customer_object_payload(region_name, regionName="Wrong region"),
        )
        assert response.status_code == 422
        assert "regionName" in str(response.json()["detail"])

        response = client.post(
            "/api/v1/customer/objects",
            headers=headers,
            json=customer_object_payload(
                region_name,
                geo={"latitude": 48.2, "longitude": 67.3},
            ),
        )
        assert response.status_code == 201
        assert response.json()["geo"] != {"latitude": 48.2, "longitude": 67.3}

        queue = broker.subscribe()
        try:
            created_object = client.post(
                "/api/v1/customer/objects",
                headers=headers,
                json=base_payload,
            )
            assert created_object.status_code == 201
            created_body = created_object.json()
            assert str(created_body["regionId"]).zfill(2) == "06"
            assert created_body["regionName"] == region_name
            assert created_body["geo"] == {"latitude": 47.116, "longitude": 51.883}

            realtime_event = queue.get_nowait()
            assert realtime_event.type == "object.created"
            assert realtime_event.payload["object"]["id"] == created_body["id"]
        finally:
            broker.unsubscribe(queue)

        response = client.patch(
            f"/api/v1/customer/objects/{created_body['id']}",
            headers=headers,
            json=customer_object_payload(region_name, regionName="Wrong region"),
        )
        assert response.status_code == 422
        assert "regionName" in str(response.json()["detail"])

        patched_object = client.patch(
            f"/api/v1/customer/objects/{created_body['id']}",
            headers=headers,
            json=customer_object_payload(
                region_name,
                name="Customer validation object patched",
                geo={"latitude": 47.25, "longitude": 51.85},
            ),
        )
        assert patched_object.status_code == 200
        assert patched_object.json()["geo"] == {"latitude": 47.25, "longitude": 51.85}

        supervisor_headers = auth_headers(client)
        map_objects = client.get(
            "/api/v1/supervisor/objects/map",
            headers=supervisor_headers,
            params={"search": "Customer validation object patched"},
        )
        assert map_objects.status_code == 200
        assert any(item["id"] == created_body["id"] for item in map_objects.json()["objects"])
