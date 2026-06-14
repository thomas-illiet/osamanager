from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from osamanager.api.dependencies import get_application_service
from osamanager.api.router import router
from osamanager.application.service import ApplicationService
from osamanager.domain.errors import ServiceError
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError

API_DESCRIPTION = """
OSAManager exposes a PostgreSQL-backed HTTP API for OpenShift application ownership.
"""

OPENAPI_TAGS = [
    {
        "name": "Health",
        "description": "Lightweight runtime checks for probes and smoke tests.",
    },
    {
        "name": "Applications",
        "description": (
            "Create, inspect, reconcile, and delete OpenShift application ownership records."
        ),
    },
    {
        "name": "Projects",
        "description": (
            "Allocate generated managed projects, attach them to applications, and diagnose "
            "generated namespaces that are not cleanly managed."
        ),
    },
    {
        "name": "Quotas",
        "description": "Manage the hard limits applied by OpenShift ClusterResourceQuota.",
    },
    {
        "name": "Operations",
        "description": "Poll queued, running, and completed asynchronous mutation runs.",
    },
]

SWAGGER_THEME_ASSETS_DIR = Path(__file__).with_name("static")
SWAGGER_THEME_ASSETS_URL = "/swagger-assets"
SWAGGER_THEME_CSS_URL = f"{SWAGGER_THEME_ASSETS_URL}/swagger-redhat.css"

SWAGGER_UI_PARAMETERS = {
    "defaultModelsExpandDepth": 0,
    "displayRequestDuration": True,
    "docExpansion": "list",
    "filter": True,
    "operationsSorter": "method",
    "persistAuthorization": True,
    "tagsSorter": "alpha",
}


def _register_swagger_ui(app: FastAPI) -> None:
    """Serve Swagger UI with the OSAManager Red Hat-inspired stylesheet."""

    app.mount(
        SWAGGER_THEME_ASSETS_URL,
        StaticFiles(directory=SWAGGER_THEME_ASSETS_DIR),
        name="swagger-assets",
    )

    @app.get("/docs", include_in_schema=False)
    def swagger_ui_html() -> HTMLResponse:
        """Return the themed Swagger UI document."""

        if app.openapi_url is None:
            return HTMLResponse("OpenAPI schema is disabled.", status_code=404)

        response = get_swagger_ui_html(
            openapi_url=app.openapi_url,
            title=f"{app.title} - Swagger UI",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_ui_parameters=app.swagger_ui_parameters,
        )
        html = (
            bytes(response.body)
            .decode("utf-8")
            .replace(
                "</head>",
                (
                    f'    <link type="text/css" rel="stylesheet" href="{SWAGGER_THEME_CSS_URL}">\n'
                    "    </head>"
                ),
            )
        )
        return HTMLResponse(html)

    if app.swagger_ui_oauth2_redirect_url is not None:

        @app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
        def swagger_ui_redirect() -> HTMLResponse:
            """Return the Swagger OAuth2 redirect helper page."""

            return get_swagger_ui_oauth2_redirect_html()


def create_app(service: ApplicationService | None = None) -> FastAPI:
    """Build the FastAPI application and optionally inject a test service."""

    app = FastAPI(
        title="OSAManager",
        version="0.1.0",
        summary="Manage business applications and their OpenShift project pools.",
        description=API_DESCRIPTION,
        contact={"name": "OSAManager maintainers"},
        license_info={"name": "Internal project"},
        openapi_tags=OPENAPI_TAGS,
        docs_url=None,
        swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
    )
    _register_swagger_ui(app)

    if service is not None:
        app.dependency_overrides[get_application_service] = lambda: service

    @app.exception_handler(ServiceError)
    async def service_error_handler(
        _request: Request,
        error: ServiceError,
    ) -> JSONResponse:
        """Translate domain errors into the documented HTTP error envelope."""

        return JSONResponse(
            status_code=error.status_code,
            content={"detail": {"message": error.message}},
        )

    @app.exception_handler(KubernetesApiError)
    async def kubernetes_error_handler(
        _request: Request,
        error: KubernetesApiError,
    ) -> JSONResponse:
        """Expose upstream Kubernetes failures without leaking SDK exception types."""

        return JSONResponse(
            status_code=error.http_status_code,
            content={
                "detail": {
                    "message": error.public_message,
                    "reason": error.reason,
                    "upstreamStatus": error.status_code,
                },
            },
        )

    app.include_router(router)
    return app
