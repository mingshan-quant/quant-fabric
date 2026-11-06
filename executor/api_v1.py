"""Signed research routes and an independent ASGI factory; no Worker Bearer."""
import os
import json
import sqlite3
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from producer.contract_v1 import ContractError
from executor.intake_v1 import Intake, MAX_UPLOAD
from executor.pairing_v1 import Pairing


def _board_artifacts(release):
    """Choose one fixed release layout; request data never supplies a path."""
    release = Path(release)
    layouts = (release / "core", release / "producer/windows_runtime")
    present = [path for path in layouts if path.exists() or path.is_symlink()]
    if len(present) != 1:
        raise ValueError("board_fixed_release_layout")
    selected = present[0]
    for path in (selected / "dashboard/board.py", selected / "dashboard/view_contract.py"):
        current = release
        for part in path.relative_to(release).parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("board_fixed_release_symlink")
        if not path.is_file():
            raise ValueError("board_fixed_release_file")
    metadata = release / "board_release_v1.json"
    if metadata.is_symlink():
        raise ValueError("board_fixed_release_symlink")
    return {"board.py": selected / "dashboard/board.py",
            "view_contract.py": selected / "dashboard/view_contract.py",
            "board_release_v1.json": metadata}


def router(store: Intake, discovery=None, *, research_result_capacity=False) -> APIRouter:
    if research_result_capacity is not False and research_result_capacity != store.research_result_capacity:
        raise ContractError('research_result_capacity_policy_mismatch')
    routes = APIRouter()
    pairing = Pairing(store)
    # Freeze discovery once. Optional read delivery later supplies the exact same
    # metadata object as its frozen index; live disk edits cannot rewrite a version.
    if discovery is None:
        discovery = {}
    try:
        from executor.read_projection_v1 import _file_snapshot
        from producer.contract_v1 import sha256
        base = Path(__file__).resolve().parents[1] / "producer"
        legacy = _file_snapshot(base / "contract_vectors_v1.json")
        shared = _file_snapshot(base / "cross_contract_vectors_v1.json")
        discovery.update(legacy=legacy, cross={
            "file": "cross_contract_vectors_v1.json", "bytes": len(shared),
            "sha256": sha256(shared),
            "source_commit": os.environ.get("QF_RESEARCH_READ_SOURCE_COMMIT", "UNKNOWN")})
    except (OSError, ContractError, ValueError):
        discovery["unavailable"] = True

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
            if str(e) in ('intake_admission_busy_retry', 'retention_consumer_busy_retry', 'intake_turnover_busy_retry'):
                raise HTTPException(status_code=503, detail=str(e), headers={'Retry-After': '5'}) from None
            raise HTTPException(status_code=422, detail=str(e)) from None
        except ImportError:
            raise HTTPException(status_code=503, detail="ed25519_dependency_unavailable") from None
        except sqlite3.IntegrityError as e:
            if (getattr(e, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_TRIGGER
                    and str(e) == "producer_new_writes_frozen"):
                raise HTTPException(status_code=422, detail="producer_new_writes_frozen") from None
            raise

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

    @routes.post("/api/research/result")
    async def research_result(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            raise HTTPException(status_code=415, detail="application_json_required")
        from executor.research_result_v1 import MAX_RESULT_BYTES
        return safe(store.research_result, await body(request, MAX_RESULT_BYTES))

    @routes.get("/api/research/pairing")
    async def pairing_info(request: Request):
        if request.url.scheme != "https":
            raise HTTPException(status_code=400, detail="https_required")
        if discovery.get("unavailable"):
            raise HTTPException(status_code=503, detail="shared_vector_unavailable")
        raw = discovery["legacy"]
        from producer.contract_v1 import sha256
        result = pairing.info()
        from producer.pairing_client_v1 import pairing_description
        result.update(**pairing_description(), contract_vectors=json.loads(raw),
                      contract_vectors_sha256=sha256(raw),
                      proxy_guidance="Use existing 214 public CA; Hub direct/no-proxy separate from exchange proxy; never read Worker Bearer or disable TLS verification")
        result["cross_contract_vectors"] = dict(discovery["cross"])
        return result

    @routes.post("/api/research/pairing")
    async def pairing_receive(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            raise HTTPException(status_code=415, detail="application_json_required")
        return safe(pairing.receive, await body(request, 50_000))

    return routes


def attach(app, project_root, *, research_result_capacity=False):
    # Deployment calls once; a second attachment would make routes ambiguous.
    # Use the public flattened schema: recent FastAPI keeps included routers as
    # lazy objects without a .path attribute. This also sees nested collisions.
    paths = set(app.openapi().get("paths", {}))
    if paths & {"/api/research/package", "/api/research/daily_summary", "/api/research/result", "/api/research/pairing"}:
        raise RuntimeError("research_routes_already_present")
    from executor.research_result_v1 import LEGACY_CAPACITY
    store = Intake(project_root / "14_ledgers/research_intake_v1",
        research_result_capacity=(LEGACY_CAPACITY if research_result_capacity is False else research_result_capacity))
    app.state.research_result_capacity = (False if research_result_capacity is False else
        research_result_capacity.to_document() if research_result_capacity is not None else None)
    feedback = None
    app.state.research_feedback_status = 'DISABLED'
    if os.environ.get('QF_RESEARCH_FEEDBACK_V1') == '1':
        try:
            from executor.read_delivery_v1 import open_delivery
            feedback = open_delivery(store, project_root)
            app.state.research_feedback_status = 'READY'
        except (ContractError, OSError, ValueError, sqlite3.Error):
            app.state.research_feedback_status = 'UNAVAILABLE_CHECK_FIXED_POLICY'
    # Deployment opt-in only after Main has independently checked the reader
    # inventory and adopted compatible archived-payload readers. Missing or
    # unknown policy leaves only the full-package branch backpressured.
    app.state.research_turnover_status = "DISABLED"
    if os.environ.get("QF_RESEARCH_TURNOVER_V1") == "1":
        try:
            consumer = Path(os.environ.get("QF_RESEARCH_CONSUMER_DB", ""))
            if (not consumer.is_absolute()
                    or not consumer.is_relative_to(project_root / "14_ledgers")
                    or consumer.name != "consumer.sqlite3" or ".." in consumer.parts):
                raise ValueError("turnover_consumer_path_boundary")
            selections=[project_root / "09_configs/research_executor_v1/native_runtime.json"]
            live_selection=project_root/'09_configs/research_executor_v1/native_live_runtime.json'
            if live_selection.exists():selections.append(live_selection)
            store.enable_turnover(consumer_directory=consumer.parent,
                consumer_inventory_sha256=os.environ.get("QF_RESEARCH_CONSUMER_INVENTORY_SHA256", ""),
                selection_files=selections,
                selection_writer_inventory=Path(os.environ.get("QF_RESEARCH_SELECTION_WRITER_INVENTORY", "")),
                selection_writer_inventory_sha256=os.environ.get("QF_RESEARCH_SELECTION_WRITER_INVENTORY_SHA256", ""))
            app.state.research_turnover_status = "READY"
        except (ContractError, OSError, ValueError):
            app.state.research_turnover_status = "UNAVAILABLE_CHECK_READER_AND_WRITER_ADOPTION"
    discovery = {}
    app.include_router(router(store, discovery))
    app.openapi_schema = None
    engineering_root = None
    app.state.research_engineering_status = "DISABLED"
    if os.environ.get("QF_RESEARCH_ENGINEERING_V1") == "1":
        try:
            from executor.engineering_policy_v1 import PolicySourceReceiver, PRODUCER
            from executor.engineering_inventory_v1 import InventoryReviewReceiver
            from executor.engineering_source_v1 import source_router
            from executor.read_projection_v1 import _file_snapshot
            release = Path(__file__).resolve().parents[1]
            directory = project_root / "14_ledgers/research_engineering_v1"
            source_receiver = PolicySourceReceiver(directory, store.key,
                _file_snapshot(release / "source_file_policy.json"),
                source_commit=os.environ.get("QF_RESEARCH_READ_SOURCE_COMMIT", ""))
            inventory_receiver = InventoryReviewReceiver(directory, store.key, producer_id=PRODUCER)
            app.include_router(source_router(source_receiver, inventory_receiver=inventory_receiver))
            app.openapi_schema = None
            engineering_root = directory
            app.state.research_engineering_status = source_receiver.policy["policy_state"]
        except Exception:
            # An unavailable engineering handoff cannot take down original intake.
            # No exception values, paths, source text or credentials are logged.
            app.state.research_engineering_status = "UNAVAILABLE_CHECK_FIXED_RELEASE"
    # Observation/delivery are optional and cannot stop original intake startup.
    # Only Main's fixed release files are eligible; no request supplies a path.
    app.state.research_read_status = "DISABLED"
    if os.environ.get("QF_RESEARCH_READ_V1") == "1":
        try:
            from executor.read_projection_v1 import attach_read_routes
            release = Path(__file__).resolve().parents[1]
            artifacts = {
                "PIPELINE.md": release / "PIPELINE.md",
                "status_v1.py": release / "producer/status_v1.py",
                "status_v1.schema.json": release / "producer/status_v1.schema.json",
                "status_v1.sample.json": release / "producer/status_v1.sample.json",
                "status_v1.counterexamples.json": release / "producer/status_v1.counterexamples.json",
                "contract_v1.py": release / "producer/contract_v1.py",
                "summary_v2.py": release / "producer/summary_v2.py",
                "contract_vectors_v1.json": release / "producer/contract_vectors_v1.json",
                "manifest_v1.schema.json": release / "producer/manifest_v1.schema.json",
                "INTERFACE.md": release / "producer/INTERFACE.md",
                "git-index.json": release / "git-index.json",
                "pairing_client_v1.py": release / "producer/pairing_client_v1.py",
                "cross_contract_vectors_v1.json": release / "producer/cross_contract_vectors_v1.json",
                "research_activity_v1.py": release / "producer/research_activity_v1.py",
            }
            if os.environ.get("QF_RESEARCH_ENGINEERING_V1") == "1":
                artifacts.update({
                    "engineering_inventory_v1.py": release / "producer/engineering_inventory_v1.py",
                    "engineering_client_v1.py": release / "producer/engineering_client_v1.py",
                    "engineering_client_v1.zip": release / "engineering_client_v1.zip",
                    "source_file_policy.json": release / "source_file_policy.json",
                    "execution_compatibility_v1.json": release / "execution_compatibility_v1.json",
                    "ENGINEERING_HANDOFF.md": release / "producer/ENGINEERING_HANDOFF.md",
                })
            # A fixed, bounded release is delivered through the same registered
            # producer GET. Downloading does not install or execute its contents.
            if os.environ.get("QF_PRODUCER_CORE_DELIVERY_V1") == "1":
                artifacts["producer_core_v1.zip"] = release / "producer_core_v1.zip"
                # Fixed prerequisite only; the existing authenticated GET
                # never installs or executes it. Old releases remain readable.
                if (release / "feedback_state_component_v1.zip").is_file():
                    artifacts["feedback_state_component_v1.zip"] = release / "feedback_state_component_v1.zip"
                if (release / "history_runtime_component_v1.zip").is_file():
                    artifacts["history_runtime_component_v1.zip"] = release / "history_runtime_component_v1.zip"
                if (release / "continuing_runtime_component_v1.zip").is_file():
                    artifacts["continuing_runtime_component_v1.zip"] = release / "continuing_runtime_component_v1.zip"
                if (release / "l0_runtime_component_v1.zip").is_file():
                    artifacts["l0_runtime_component_v1.zip"] = release / "l0_runtime_component_v1.zip"
                if (release / "state_runtime_v1.zip").is_file():
                    artifacts["state_runtime_v1.zip"] = release / "state_runtime_v1.zip"
                if (release / "cost_runtime_v1.zip").is_file():
                    artifacts["cost_runtime_v1.zip"] = release / "cost_runtime_v1.zip"
                patch_names = ("outbox_fairness_v1.zip", "outbox_fairness_v1.json")
                patch_present = [(release / name).is_file() for name in patch_names]
                if any(patch_present):
                    if not all(patch_present):
                        raise ValueError("outbox_patch_pair_required")
                    artifacts.update({
                        "outbox_fairness_v1.zip": release / "outbox_fairness_v1.zip",
                        "outbox_fairness_v1.json": release / "outbox_fairness_v1.json",
                    })
                if (release / "l0_downstream_runtime_v1.zip").is_file():
                    artifacts["l0_downstream_runtime_v1.zip"] = release / "l0_downstream_runtime_v1.zip"
                if (release / "cost_quote_runtime_v2.zip").is_file():
                    artifacts["cost_quote_runtime_v2.zip"] = release / "cost_quote_runtime_v2.zip"
                artifacts["r41_runtime_policy_v1.json"] = release / "r41_runtime_policy_v1.json"
                artifacts["eth_test_short_v3.py"] = release / "producer/eth_test_short_v3.py"
                artifacts["OPERATING_SOP.md"] = release / "OPERATING_SOP.md"
                artifacts["START_HERE.md"] = release / "START_HERE.md"
                artifacts["PROJECT_EXPERIENCE.md"] = release / "PROJECT_EXPERIENCE.md"
            # A separate opt-in component uses the same signed, fixed GETs.
            # Installing this read-only board never reinstalls producer Core.
            if os.environ.get("QF_READONLY_BOARD_DELIVERY_V1") == "1":
                board_artifacts = _board_artifacts(release)
                artifacts.update({
                    "board.py": board_artifacts["board.py"],
                    "view_contract.py": board_artifacts["view_contract.py"],
                    "board_release_v1.json": board_artifacts["board_release_v1.json"],
                })
            consumer_db = None
            configured = os.environ.get("QF_RESEARCH_CONSUMER_DB", "")
            if configured:
                consumer_db = Path(configured)
                if (not consumer_db.is_absolute()
                        or not consumer_db.is_relative_to(project_root / "14_ledgers")
                        or ".." in consumer_db.parts):
                    raise ValueError("consumer_read_path_boundary")
            index = attach_read_routes(app, store.db, artifact_files=artifacts, consumer_db=consumer_db,
                               engineering_root=engineering_root,
                               read_scope_policy=feedback.owners if feedback is not None else None,
                               source_commit=os.environ.get("QF_RESEARCH_READ_SOURCE_COMMIT", ""))
            row = index["files"]["cross_contract_vectors_v1.json"]
            discovery["cross"] = {**row, "file": "cross_contract_vectors_v1.json",
                                  "source_commit": index["source_commit"]}
            app.state.research_read_status = "READY"
        except Exception:
            # Keep an explicit unavailable state; do not log source contents,
            # exception arguments, environment values, or credentials.
            app.state.research_read_status = "UNAVAILABLE_CHECK_FIXED_RELEASE"
    if feedback is not None:
        from executor.read_delivery_v1 import attach_routes
        attach_routes(app, feedback)


def _application_shell(*, health_only=False):
    from datetime import datetime, timezone
    import time
    from fastapi import FastAPI
    from executor.api_config_v1 import API_VERSION
    app = FastAPI(title="Quant Fabric Research API", version=API_VERSION,
        openapi_url=None if health_only else "/openapi.json",
        docs_url=None if health_only else "/docs",
        redoc_url=None if health_only else "/redoc")
    started = time.monotonic()

    @app.get("/health")
    def health():
        # Existing process-health contract, not trading/reconciliation evidence.
        return {"status": "ok", "service": "cloud-hub-api", "version": API_VERSION,
                "time": datetime.now(timezone.utc).isoformat(),
                "uptime_seconds": round(max(0, time.monotonic() - started), 1)}

    return app


def health_application():
    """Existing plain listener: health only, without configuration or DB I/O.

    No research router is attached even if a proxy rewrites the ASGI scheme.
    """
    return _application_shell(health_only=True)


def application():
    """Opt-in factory for the fixed research listener and its existing TLS.

    The controlled launcher pins this source and its configuration. No server,
    Worker application, task dispatcher, or legacy startup is loaded here.
    """
    if os.environ.get("QF_RESEARCH_INTAKE_V1") != "1":
        raise RuntimeError("explicit_research_intake_enablement_required")
    from executor.api_config_v1 import project_root
    root = project_root()
    # Capacity stays a fixed release document, never a request or remote grant.
    capacity = False
    capacity_sha256 = os.environ.get("QF_RESEARCH_RESULT_CAPACITY_SHA256")
    if capacity_sha256 is not None:
        from producer.contract_v1 import HEX64, strict_json, sha256
        from executor.research_result_v1 import Capacity
        from executor.read_projection_v1 import _file_snapshot
        if not HEX64.fullmatch(capacity_sha256):
            raise ContractError("research_result_capacity_release_pin")
        path = root / "09_configs/research_intake_v1/result_capacity_v1.json"
        if not 0 < path.stat().st_size <= 4096:
            raise ContractError("research_result_capacity_release_bound")
        raw = _file_snapshot(path)
        if sha256(raw) != capacity_sha256:
            raise ContractError("research_result_capacity_release_pin")
        capacity = Capacity.from_document(strict_json(raw, limit=4096))
    app = _application_shell()
    attach(app, root, research_result_capacity=capacity)
    app.state.research_result_capacity_sha256 = capacity_sha256
    if capacity_sha256 is not None:
        import logging
        logging.getLogger(__name__).warning(
            "qf_result_capacity_loaded pid=%d policy_sha256=%s", os.getpid(), capacity_sha256)
    return app
