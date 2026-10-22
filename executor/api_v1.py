"""Two routes attached to the original FastAPI app. No worker Bearer reuse."""
import os
from fastapi import APIRouter, HTTPException, Request
from producer.contract_v1 import ContractError
from executor.intake_v1 import Intake, MAX_UPLOAD


def router(store: Intake) -> APIRouter:
    routes = APIRouter()

    async def body(request, limit):
        if request.url.scheme != "https":
            raise HTTPException(status_code=400, detail="https_required")
        if request.headers.get("content-encoding", "identity") != "identity":
            raise HTTPException(status_code=415, detail="content_encoding_not_supported")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                raise HTTPException(status_code=413, detail="request_byte_limit")
            data.extend(chunk)
        return bytes(data)

    def safe(operation, raw):
        try:
            return operation(raw)
        except ContractError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        except ImportError:
            raise HTTPException(status_code=503, detail="ed25519_dependency_unavailable") from None

    @routes.post("/api/research/package")
    async def package(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/zip":
            raise HTTPException(status_code=415, detail="application_zip_required")
        return safe(store.package, await body(request, MAX_UPLOAD))

    @routes.post("/api/research/daily_summary")
    async def summary(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            raise HTTPException(status_code=415, detail="application_json_required")
        return safe(store.summary, await body(request, 50_000))

    return routes


def attach(app, project_root):
    # Deployment calls once; a second attachment would make routes ambiguous.
    # Use the public flattened schema: recent FastAPI keeps included routers as
    # lazy objects without a .path attribute. This also sees nested collisions.
    paths = set(app.openapi().get("paths", {}))
    if paths & {"/api/research/package", "/api/research/daily_summary"}:
        raise RuntimeError("research_routes_already_present")
    app.include_router(router(Intake(project_root / "14_ledgers/research_intake_v1")))
    app.openapi_schema = None


def application():
    """Opt-in factory for the original protected launcher, not a second API.

    Deployment must first pin this source in that launcher's existing authority.
    No server is started here and the existing app/listener/TLS remain shared.
    """
    if os.environ.get("QF_RESEARCH_INTAKE_V1") != "1":
        raise RuntimeError("explicit_research_intake_enablement_required")
    # Preserve the actual production factory and all its existing auth/gates.
    # Importing only main.app would silently drop the current qualified wrapper.
    from qf_current_eligible_api_entry_r8_r2 import create_app
    from main import PROJECT_ROOT
    app = create_app()
    attach(app, PROJECT_ROOT)
    return app
