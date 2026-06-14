from typing import Any

from fastapi.testclient import TestClient

from osamanager.application.operations import (
    APPLICATION_ATTACH_PROJECT,
    APPLICATION_CREATE,
    APPLICATION_DELETE,
    APPLICATION_DETACH_PROJECT,
    APPLICATION_RECONCILE,
    APPLICATION_UPDATE_QUOTA,
)


def _json_response_content(response: dict[str, Any]) -> dict[str, Any]:
    """Return JSON media type metadata from one OpenAPI response."""

    return response.get("content", {}).get("application/json", {})


def _assert_success_responses_have_examples(schema: dict[str, Any]) -> None:
    """Verify all documented success responses include Swagger examples."""

    missing_success_examples = []
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            for status_code, response in operation["responses"].items():
                content = _json_response_content(response)
                if status_code.startswith("2") and not (
                    "example" in content or "examples" in content
                ):
                    missing_success_examples.append(f"{method.upper()} {path} {status_code}")

    assert missing_success_examples == []


def _assert_bad_gateway_responses_have_examples(schema: dict[str, Any]) -> None:
    """Verify Kubernetes 502 responses include concrete upstream details."""

    bad_gateway_examples = []
    for operations in schema["paths"].values():
        for operation in operations.values():
            response = operation["responses"].get("502")
            if response is not None:
                example = _json_response_content(response).get("example")
                assert example is not None
                bad_gateway_examples.append(example)

    assert bad_gateway_examples
    for example in bad_gateway_examples:
        assert example["detail"]["upstreamStatus"] == 302
        assert example["detail"]["reason"] == "Unexpected Kubernetes status"


def _assert_registered_projects_openapi(schema: dict[str, Any]) -> None:
    """Verify the global registered-project inventory is documented."""

    operation = schema["paths"]["/projects"]["get"]
    assert operation["tags"] == ["Projects"]
    assert operation["operationId"] == "listRegisteredProjects"
    parameter_names = {parameter["name"] for parameter in operation["parameters"]}
    assert {"state", "limit", "skip"} <= parameter_names
    assert "cursor" not in parameter_names
    state_parameter = next(
        parameter for parameter in operation["parameters"] if parameter["name"] == "state"
    )
    assert state_parameter["in"] == "query"
    assert state_parameter["required"] is False
    assert set(state_parameter["schema"]["enum"]) == {"active", "deleted", "all"}


def test_openapi_documentation_is_enriched(client: TestClient) -> None:
    """Verify the OpenAPI schema exposes the asynchronous operation contract."""

    schema = client.get("/openapi.json").json()

    tags = {tag["name"] for tag in schema["tags"]}
    assert {
        "Applications",
        "Health",
        "Operations",
        "Projects",
        "Quotas",
    } <= tags

    create_operation = schema["paths"]["/applications"]["post"]
    assert create_operation["operationId"] == "createApplication"
    assert create_operation["responses"]["202"]["description"] == "The queued operation run."
    assert (
        "withDisplayName"
        in create_operation["requestBody"]["content"]["application/json"]["examples"]
    )
    examples = create_operation["requestBody"]["content"]["application/json"]["examples"]
    assert examples["minimal"]["value"]["env"] == "prod"
    for example in examples.values():
        value = example["value"]
        assert "projects" not in value
        assert "billing-prod" not in str(value)
    assert "409" in create_operation["responses"]

    list_operation = schema["paths"]["/applications"]["get"]
    assert list_operation["operationId"] == "listApplications"
    list_parameter_names = {parameter["name"] for parameter in list_operation["parameters"]}
    assert {"status", "limit", "skip"} <= list_parameter_names
    status_parameter = next(
        parameter for parameter in list_operation["parameters"] if parameter["name"] == "status"
    )
    assert status_parameter["in"] == "query"
    assert status_parameter["required"] is False

    assert "/operations/{run_id}" in schema["paths"]
    assert "/applications/{name}/namespaces" not in schema["paths"]
    list_projects_operation = schema["paths"]["/applications/{name}/projects"]["get"]
    assert list_projects_operation["operationId"] == "listApplicationProjects"
    attach_operation = schema["paths"]["/applications/{name}/projects"]["post"]
    assert attach_operation["tags"] == ["Projects"]
    assert attach_operation["operationId"] == "attachApplicationProject"
    assert "202" in attach_operation["responses"]
    attach_examples = attach_operation["requestBody"]["content"]["application/json"]["examples"]
    attach_values = [example["value"] for example in attach_examples.values()]
    assert attach_values == [{}]
    for value in attach_values:
        assert "name" not in value
        assert "mode" not in value
    quota_status_operation = schema["paths"]["/applications/{name}/quota/status"]["get"]
    assert quota_status_operation["tags"] == ["Quotas"]
    assert quota_status_operation["operationId"] == "getApplicationQuotaStatus"
    unmanaged_projects_operation = schema["paths"]["/projects/unmanaged"]["get"]
    assert unmanaged_projects_operation["tags"] == ["Projects"]
    assert unmanaged_projects_operation["operationId"] == "listUnmanagedProjects"
    _assert_registered_projects_openapi(schema)

    mutation_routes = [
        ("post", "/applications", APPLICATION_CREATE),
        ("patch", "/applications/{name}/quota", APPLICATION_UPDATE_QUOTA),
        ("post", "/applications/{name}/projects", APPLICATION_ATTACH_PROJECT),
        ("delete", "/applications/{name}/projects/{project}", APPLICATION_DETACH_PROJECT),
        ("post", "/applications/{name}/reconcile", APPLICATION_RECONCILE),
        ("delete", "/applications/{name}", APPLICATION_DELETE),
    ]
    for method, path, operation_name in mutation_routes:
        responses = schema["paths"][path][method]["responses"]
        assert "409" in responses
        response_example = responses["202"]["content"]["application/json"]["example"]
        assert response_example["operation"] == operation_name
        assert response_example["status"] == "queued"
        assert response_example.get("result") is None

    _assert_success_responses_have_examples(schema)
    _assert_bad_gateway_responses_have_examples(schema)


def test_swagger_docs_use_redhat_theme(client: TestClient) -> None:
    """Verify Swagger UI serves the custom Red Hat-inspired theme."""

    docs_response = client.get("/docs")
    theme_response = client.get("/swagger-assets/swagger-redhat.css")

    assert docs_response.status_code == 200
    assert "/swagger-assets/swagger-redhat.css" in docs_response.text
    assert '"defaultModelsExpandDepth": 0' in docs_response.text
    assert "SwaggerUIBundle" in docs_response.text

    assert theme_response.status_code == 200
    assert "--rh-red: #ee0000" in theme_response.text
