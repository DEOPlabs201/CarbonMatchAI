"""Flask routes and JSON API endpoints for CarbonMatchAI."""

from __future__ import annotations

import csv
import hashlib
import io
import threading
import uuid
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, jsonify, render_template, request
from pydantic import ValidationError

from carbonmatch.config import cfg
from carbonmatch.epd.loader import (
    EPDFetchStopped,
    LiveEPDFetchError,
    fetch_live_epd_corpus,
    load_epd_corpus,
    resolve_epd_corpus_path,
)
from carbonmatch.epd.schema import EPDRecord
from carbonmatch.epd.sources import get_enabled_sources
from carbonmatch.orchestrate import AssessmentSummary, ManualFactorInput
from carbonmatch.persistence import SQLiteWorkspaceStore
from carbonmatch.storage import (
    build_ifc_storage_key,
    delete_ifc_object,
    download_ifc_bytes,
    s3_enabled,
    upload_ifc_bytes,
)
from carbonmatch.web.openapi import OPENAPI_SPEC, SWAGGER_UI_HTML
from carbonmatch.web.jobs import (
    deserialize_answer,
    get_job,
    is_job_running,
    pause_assessment_job,
    resume_assessment_job,
    serialize_answer,
    start_assessment_job,
    stop_assessment_job,
)

web_bp = Blueprint("web", __name__)
EPD_LOADING_STATUS_LOCK = threading.Lock()
EPD_PAUSE_EVENT = threading.Event()
EPD_PAUSE_EVENT.set()
EPD_STOP_EVENT = threading.Event()
EPD_LOADER_THREAD: threading.Thread | None = None
EPD_LOADING_STATUS: dict[str, object] = {
    "status": "idle",
    "active": False,
    "is_running": False,
    "is_paused": False,
    "pct": 0,
    "text": "",
    "count": 0,
    "source": "",
    "selected_hash": "live",
    "error": None,
}


def _set_epd_loading_status(
    active: bool,
    pct: int,
    text: str,
    *,
    status: str | None = None,
    count: int | None = None,
    source: str | None = None,
    selected_hash: str | None = None,
    error: str | None = None,
) -> None:
    with EPD_LOADING_STATUS_LOCK:
        next_status = status if status is not None else ("running" if active else "idle")
        EPD_LOADING_STATUS.update(
            {
                "status": next_status,
                "active": active,
                "is_running": next_status == "running",
                "is_paused": next_status == "paused",
                "pct": pct,
                "text": text,
                "error": error,
            }
        )
        if count is not None:
            EPD_LOADING_STATUS["count"] = count
        if source is not None:
            EPD_LOADING_STATUS["source"] = source
        if selected_hash is not None:
            EPD_LOADING_STATUS["selected_hash"] = selected_hash


def _get_epd_loading_snapshot() -> dict[str, object]:
    with EPD_LOADING_STATUS_LOCK:
        return dict(EPD_LOADING_STATUS)


def _start_epd_refresh_job(store: SQLiteWorkspaceStore, ws_id: str) -> tuple[dict[str, object], int]:
    global EPD_LOADER_THREAD
    with EPD_LOADING_STATUS_LOCK:
        cur_status = str(EPD_LOADING_STATUS.get("status", "idle"))
        if cur_status == "paused":
            EPD_PAUSE_EVENT.set()
            EPD_LOADING_STATUS.update(
                {
                    "status": "running",
                    "active": True,
                    "is_running": True,
                    "is_paused": False,
                    "text": "Resuming live EPD loading...",
                }
            )
            return dict(EPD_LOADING_STATUS), 200
        if cur_status == "running" and EPD_LOADER_THREAD is not None and EPD_LOADER_THREAD.is_alive():
            return {"error": "Live EPD loading is already running", **dict(EPD_LOADING_STATUS)}, 409

        EPD_STOP_EVENT.clear()
        EPD_PAUSE_EVENT.set()

    selected_hash = "live"
    source_labels = {
        "epd-australasia": "EPD Australasia",
        "oekobaudat": "ÖKOBAUDAT",
        "ec3": "EC3",
    }
    enabled_names = [source_labels.get(s.name, s.name) for s in get_enabled_sources()]
    source_label = f"Live {' + '.join(enabled_names)}" if enabled_names else "Live EPD"
    db_path = cfg.db_path
    _set_epd_loading_status(
        True,
        5,
        "Connecting to live EPD sources...",
        status="running",
        count=0,
        source=source_label,
        selected_hash=selected_hash,
        error=None,
    )

    def _worker() -> None:
        worker_store = SQLiteWorkspaceStore(db_path)
        loaded_count = 0

        def _on_record(rec: EPDRecord) -> None:
            nonlocal loaded_count
            worker_store.save_epd_record(
                rec.model_dump(mode="json"),
                corpus_hash=selected_hash,
                source_name=source_label,
                workspace_id=ws_id,
            )
            loaded_count += 1
            with EPD_LOADING_STATUS_LOCK:
                EPD_LOADING_STATUS["count"] = loaded_count

        def _on_progress(pct: int, text: str) -> None:
            with EPD_LOADING_STATUS_LOCK:
                if EPD_LOADING_STATUS.get("status") == "paused":
                    EPD_LOADING_STATUS["pct"] = pct
                    return
                EPD_LOADING_STATUS.update(
                    {
                        "pct": pct,
                        "text": text,
                        "active": True,
                        "is_running": True,
                        "status": "running",
                    }
                )

        try:
            epds = fetch_live_epd_corpus(
                progress_callback=_on_progress,
                on_record=_on_record,
                pause_event=EPD_PAUSE_EVENT,
                stop_event=EPD_STOP_EVENT,
            )
            _set_epd_loading_status(
                False,
                100,
                "Live EPD loading complete",
                status="completed",
                count=len(epds),
                source=source_label,
                selected_hash=selected_hash,
                error=None,
            )
        except EPDFetchStopped:
            _set_epd_loading_status(
                False,
                int(_get_epd_loading_snapshot().get("pct", 0)),
                "Live EPD loading stopped",
                status="stopped",
                count=loaded_count,
                source=source_label,
                selected_hash=selected_hash,
                error=None,
            )
        except LiveEPDFetchError as exc:
            _set_epd_loading_status(
                False,
                100,
                f"EPD loading failed: {exc}",
                status="error",
                count=loaded_count,
                source=source_label,
                selected_hash=selected_hash,
                error=str(exc),
            )
        except Exception as exc:
            _set_epd_loading_status(
                False,
                int(_get_epd_loading_snapshot().get("pct", 0)),
                f"EPD loading error: {exc}",
                status="error",
                count=loaded_count,
                source=source_label,
                selected_hash=selected_hash,
                error=str(exc),
            )

    EPD_LOADER_THREAD = threading.Thread(target=_worker, daemon=True)
    EPD_LOADER_THREAD.start()
    return _get_epd_loading_snapshot(), 202


def _build_review_queue(
    pending_reviews: dict[str, dict[str, Any]],
    review_answers: dict[str, dict[str, Any]],
    *,
    unsaved_first: bool = True,
    unsaved_only: bool = False,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for key, req in pending_reviews.items():
        saved = key in review_answers
        if unsaved_only and saved:
            continue
        items.append(
            {
                "key": key,
                "saved": saved,
                "answer": review_answers.get(key),
                **req,
            }
        )
    if unsaved_first:
        items.sort(key=lambda item: (item["saved"], item["key"]))
    return items


def _resolve_target_corpus_hash(
    store: SQLiteWorkspaceStore, requested_hash: str | None
) -> str:
    if requested_hash and requested_hash.strip():
        return requested_hash.strip()
    corpora = store.list_epd_corpora()
    if corpora:
        return str(corpora[0]["corpus_hash"])
    return "live"


def _get_store() -> SQLiteWorkspaceStore:
    return SQLiteWorkspaceStore(cfg.db_path)


def _format_workspace_payload(
    store: SQLiteWorkspaceStore, workspace_id: str
) -> dict[str, Any] | None:
    data = store.load_workspace(workspace_id)
    if data is None:
        return None
    summary = (
        AssessmentSummary.model_validate_json(data["summary_json"])
        if data.get("summary_json")
        else None
    )
    ifc_bytes = data.get("ifc_bytes")
    ifc_storage_key = data.get("ifc_storage_key")
    ifc_size_bytes = data.get("ifc_size_bytes") or (len(ifc_bytes) if ifc_bytes else 0)
    corpora = store.list_epd_corpora()
    epd_count = corpora[0]["record_count"] if corpora else 0
    pending_reviews = data.get("pending_reviews", {})
    review_answers = data.get("review_answers", {})
    review_queue = _build_review_queue(
        pending_reviews,
        review_answers,
        unsaved_first=True,
        unsaved_only=False,
    )
    unsaved_review_count = sum(1 for item in review_queue if not item["saved"])
    return {
        "workspace_id": workspace_id,
        "name": data.get("name"),
        "ifc_name": data.get("ifc_name"),
        "ifc_size_bytes": ifc_size_bytes,
        "ifc_storage_key": ifc_storage_key,
        "has_ifc": bool(ifc_bytes or ifc_storage_key),
        "epd_count": epd_count,
        "active_run_id": data.get("active_run_id"),
        "run_status": data.get("run_status") or "idle",
        "last_error": data.get("error_text"),
        "pending_reviews": pending_reviews,
        "review_answers": review_answers,
        "review_queue": review_queue,
        "unsaved_review_count": unsaved_review_count,
        "approved_proxy_targets": sorted(data.get("approved_proxy_targets", set())),
        "proxy_review_targets": _compute_proxy_targets(
            summary, data.get("approved_proxy_targets", set())
        ),
        "validation_summary": summary.validation_summary if summary else {},
        "passed_validations": summary.passed_validations if summary else [],
        "failure_modes": summary.failure_modes if summary else {},
        "resolved_material_count": summary.resolved_material_count if summary else 0,
        "unresolved_material_count": summary.unresolved_material_count if summary else 0,
        "material_resolution_summary": (
            summary.material_resolution_summary if summary else {}
        ),
        "events": data.get("events", []),
        "summary": summary.model_dump(mode="json") if summary else None,
        "is_running": is_job_running(workspace_id),
    }


def _compute_proxy_targets(
    summary: AssessmentSummary | None, approved: set[str]
) -> list[str]:
    if summary is None:
        return []
    return [
        f"{p.global_id}#{p.portion_index}"
        for p in summary.portions
        if p.ifc_class == "IfcBuildingElementProxy"
        and f"{p.global_id}#{p.portion_index}" not in approved
        and p.assigned_factor is not None
    ]


@web_bp.get("/")
def index() -> str:
    return render_template("index.html", max_ifc_mb=cfg.max_ifc_size_mb)


@web_bp.get("/api/openapi.json")
def openapi_spec() -> Response:
    return jsonify(OPENAPI_SPEC)


@web_bp.get("/api/docs")
def swagger_ui() -> Response:
    return Response(SWAGGER_UI_HTML, mimetype="text/html")


@web_bp.get("/api/workspaces")
def list_workspaces() -> Response:
    store = _get_store()
    workspaces = store.list_workspaces()
    if not workspaces:
        ws_id = uuid.uuid4().hex
        store.create_workspace(ws_id)
        workspaces = store.list_workspaces()
    return jsonify({"workspaces": workspaces})


@web_bp.post("/api/workspaces")
def create_workspace() -> Response:
    store = _get_store()
    ws_id = uuid.uuid4().hex
    store.create_workspace(ws_id)
    payload = _format_workspace_payload(store, ws_id)
    return jsonify(payload), 201


@web_bp.get("/api/workspaces/<workspace_id>")
def get_workspace(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    payload = _format_workspace_payload(store, workspace_id)
    if payload is None:
        return jsonify({"error": "Workspace not found"}), 404
    return jsonify(payload)


@web_bp.patch("/api/workspaces/<workspace_id>")
def rename_workspace(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    body = request.get_json(silent=True) or {}
    name = str(body.get("name", "")).strip()
    if not name:
        return jsonify({"error": "Workspace name is required"}), 400
    if not store.rename_workspace(workspace_id, name):
        return jsonify({"error": "Workspace not found"}), 404
    payload = _format_workspace_payload(store, workspace_id)
    return jsonify(payload)


@web_bp.delete("/api/workspaces/<workspace_id>")
def delete_workspace(workspace_id: str) -> Response | tuple[Response, int]:
    if is_job_running(workspace_id):
        return jsonify({"error": "Cannot delete a workspace while an assessment is running"}), 409
    store = _get_store()
    existing = store.load_workspace(workspace_id)
    if existing is None:
        return jsonify({"error": "Workspace not found"}), 404
    storage_key = existing.get("ifc_storage_key")
    if storage_key:
        delete_ifc_object(str(storage_key))
    store.delete_workspace(workspace_id)
    return jsonify({"deleted": True, "workspace_id": workspace_id})


@web_bp.post("/api/workspaces/<workspace_id>/ifc")
def upload_ifc(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    if not store.workspace_exists(workspace_id):
        return jsonify({"error": "Workspace not found"}), 404

    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify({"error": "No IFC file provided"}), 400
    filename = Path(file.filename).name
    if not filename.lower().endswith(".ifc"):
        return jsonify({"error": "Only .ifc files are supported"}), 400

    ifc_bytes = file.read()
    if len(ifc_bytes) > cfg.max_ifc_size_mb * 1024 * 1024:
        return (
            jsonify({"error": f"File exceeds {cfg.max_ifc_size_mb} MB limit"}),
            400,
        )

    ifc_hash = hashlib.sha256(ifc_bytes).hexdigest()
    ifc_size = len(ifc_bytes)
    storage_key: str | None = None
    db_ifc_bytes: bytes | None = ifc_bytes
    if s3_enabled():
        storage_key = build_ifc_storage_key(workspace_id, ifc_hash, filename)
        try:
            upload_ifc_bytes(storage_key, ifc_bytes)
        except Exception as exc:
            return jsonify({"error": f"Failed to upload IFC file to S3: {exc}"}), 502
        db_ifc_bytes = None
    store.save_inputs(
        workspace_id,
        fingerprint=ifc_hash,
        ifc_name=filename,
        ifc_bytes=db_ifc_bytes,
        use_uploaded_epd=False,
        epd_name=None,
        epd_bytes=None,
        ifc_storage_key=storage_key,
        ifc_size_bytes=ifc_size,
    )
    payload = _format_workspace_payload(store, workspace_id)
    return jsonify(payload)


@web_bp.post("/api/workspaces/<workspace_id>/assess")
def run_workspace_assessment(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None:
        return jsonify({"error": "Workspace not found"}), 404

    ifc_bytes = data.get("ifc_bytes")
    ifc_storage_key = data.get("ifc_storage_key")
    ifc_name = data.get("ifc_name")
    if not ifc_name or (not ifc_bytes and not ifc_storage_key):
        return jsonify({"error": "Upload an IFC file first"}), 400
    if not ifc_bytes and ifc_storage_key:
        try:
            ifc_bytes = download_ifc_bytes(str(ifc_storage_key))
        except Exception as exc:
            return jsonify({"error": f"Failed to download IFC file from S3: {exc}"}), 502

    answers = {
        k: deserialize_answer(v)
        for k, v in data.get("review_answers", {}).items()
    }
    approved_proxies = set(data.get("approved_proxy_targets", set()))
    run_id, err = start_assessment_job(
        store,
        workspace_id=workspace_id,
        ifc_name=ifc_name,
        ifc_bytes=ifc_bytes,
        review_answers=answers,
        approved_proxy_targets=approved_proxies,
    )
    if err:
        return jsonify({"error": err}), 409
    return jsonify({"run_id": run_id, "status": "running"}), 202


@web_bp.post("/api/workspaces/<workspace_id>/assess/pause")
def pause_workspace_assessment(workspace_id: str) -> Response | tuple[Response, int]:
    ok, err = pause_assessment_job(workspace_id)
    if not ok:
        return jsonify({"error": err}), 409
    return jsonify({"workspace_id": workspace_id, "status": "paused"})


@web_bp.post("/api/workspaces/<workspace_id>/assess/resume")
def resume_workspace_assessment(workspace_id: str) -> Response | tuple[Response, int]:
    ok, err = resume_assessment_job(workspace_id)
    if not ok:
        return jsonify({"error": err}), 409
    return jsonify({"workspace_id": workspace_id, "status": "running"})


@web_bp.post("/api/workspaces/<workspace_id>/assess/stop")
def stop_workspace_assessment(workspace_id: str) -> Response | tuple[Response, int]:
    ok, err = stop_assessment_job(workspace_id)
    if not ok:
        return jsonify({"error": err}), 409
    return jsonify({"workspace_id": workspace_id, "status": "stopped"})


@web_bp.get("/api/workspaces/<workspace_id>/status")
def get_assessment_status(workspace_id: str) -> Response | tuple[Response, int]:
    job = get_job(workspace_id)
    if job is not None:
        with job.lock:
            return jsonify(
                {
                    "status": job.status,
                    "is_running": job.status == "running",
                    "is_paused": job.status == "paused",
                    "is_stopped": job.status == "stopped",
                    "run_id": job.run_id,
                    "pct": round(job.pct * 100, 1),
                    "progress_text": job.progress_text,
                    "events": list(job.events),
                    "active_agent": job.active_agent,
                    "active_model": job.active_model,
                    "active_is_llm": job.active_is_llm,
                    "thinking_text": job.thinking_text[-1500:],
                    "stream_text": job.stream_text[-1500:],
                    "error": job.error,
                }
            )
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None:
        return jsonify({"error": "Workspace not found"}), 404
    run_status = data.get("run_status") or "idle"
    return jsonify(
        {
            "status": run_status,
            "is_running": False,
            "is_paused": False,
            "is_stopped": run_status == "stopped",
            "run_id": data.get("active_run_id"),
            "pct": 100.0 if run_status == "completed" else 0.0,
            "progress_text": "",
            "events": data.get("events", []),
            "active_agent": "",
            "active_model": "",
            "active_is_llm": False,
            "thinking_text": "",
            "stream_text": "",
            "error": data.get("error_text"),
        }
    )


@web_bp.get("/api/workspaces/<workspace_id>/reviews")
def list_workspace_reviews(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None:
        return jsonify({"error": "Workspace not found"}), 404
    unsaved_first = request.args.get("unsaved_first", "true").lower() not in ("false", "0", "no")
    unsaved_only = request.args.get("unsaved_only", "false").lower() in ("true", "1", "yes")
    pending = data.get("pending_reviews", {})
    answers = data.get("review_answers", {})
    queue = _build_review_queue(
        pending,
        answers,
        unsaved_first=unsaved_first,
        unsaved_only=unsaved_only,
    )
    all_items = _build_review_queue(pending, answers, unsaved_first=True, unsaved_only=False)
    unsaved_count = sum(1 for item in all_items if not item["saved"])
    return jsonify(
        {
            "review_queue": queue,
            "total": len(all_items),
            "unsaved_count": unsaved_count,
            "saved_count": len(all_items) - unsaved_count,
        }
    )


@web_bp.post("/api/workspaces/<workspace_id>/reviews")
def save_review_decision(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None:
        return jsonify({"error": "Workspace not found"}), 404

    body = request.get_json(silent=True) or {}
    pending = dict(data.get("pending_reviews", {}))
    answers = dict(data.get("review_answers", {}))
    approved_proxies = set(data.get("approved_proxy_targets", set()))

    action = body.get("action")
    if action == "approve_proxy":
        target = str(body.get("target", "")).strip()
        if not target:
            return jsonify({"error": "Missing proxy target"}), 400
        approved_proxies.add(target)
    else:
        key = str(body.get("key", "")).strip()
        kind = str(body.get("kind", "")).strip()
        if not key:
            return jsonify({"error": "Missing review key"}), 400
        if kind == "manual_factor":
            try:
                val = float(body.get("value"))
            except (TypeError, ValueError):
                return jsonify({"error": "Enter a valid numeric factor"}), 400
            unit = str(body.get("unit", "")).strip()
            source = str(body.get("source", "")).strip() or None
            if not unit:
                return jsonify({"error": "Unit is required"}), 400
            answers[key] = serialize_answer(
                ManualFactorInput(value=val, unit=unit, source=source)
            )
        elif kind == "analogue_epds":
            selected = body.get("selected", [])
            if not selected or len(selected) > 8:
                return jsonify({"error": "Select between 1 and 8 EPDs"}), 400
            answers[key] = serialize_answer(",".join(str(x) for x in selected))
        else:
            val_str = str(body.get("value", "")).strip()
            if not val_str:
                return jsonify({"error": "Enter a material class"}), 400
            answers[key] = serialize_answer(val_str)

    store.save_review_state(
        workspace_id,
        pending=pending,
        answers=answers,
        approved_proxy_targets=approved_proxies,
    )
    payload = _format_workspace_payload(store, workspace_id)
    return jsonify(payload)


@web_bp.get("/api/workspaces/<workspace_id>/export/json")
def export_json(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None or not data.get("summary_json"):
        return jsonify({"error": "No assessment summary available"}), 404
    return Response(
        data["summary_json"],
        mimetype="application/json",
        headers={
            "Content-Disposition": "attachment; filename=carbonmatch-assessment.json"
        },
    )


@web_bp.get("/api/workspaces/<workspace_id>/export/csv")
def export_csv(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    data = store.load_workspace(workspace_id)
    if data is None or not data.get("summary_json"):
        return jsonify({"error": "No assessment summary available"}), 404
    summary = AssessmentSummary.model_validate_json(data["summary_json"])
    output = io.StringIO()
    fieldnames = [
        "Element",
        "IFC Class",
        "Container",
        "Portion",
        "Material",
        "Quantity",
        "Factor basis",
        "Factor",
        "Unit",
        "Tier",
        "GWP (kgCO2e)",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for p in summary.portions:
        writer.writerow(
            {
                "Element": p.name or p.global_id,
                "IFC Class": p.ifc_class,
                "Container": p.container or "",
                "Portion": p.portion_index,
                "Material": p.resolved_material,
                "Quantity": p.quantity_display,
                "Factor basis": p.assigned_factor.basis.kind if p.assigned_factor else "Unresolved",
                "Factor": p.assigned_factor.value if p.assigned_factor else "",
                "Unit": p.assigned_factor.unit if p.assigned_factor else "",
                "Tier": p.assigned_factor.tier if p.assigned_factor else "",
                "GWP (kgCO2e)": p.gwp_kgco2e if p.gwp_kgco2e is not None else "",
            }
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=carbonmatch-portions.csv"
        },
    )


@web_bp.get("/api/epds")
def list_epds() -> Response:
    store = _get_store()
    corpora = store.list_epd_corpora()
    if corpora:
        selected_hash = corpora[0]["corpus_hash"]
        records = store.list_epd_records(selected_hash)
    else:
        corpus_path = resolve_epd_corpus_path()
        records = [epd.model_dump(mode="json") for epd in load_epd_corpus(corpus_path)]
        selected_hash = store.save_epd_corpus(
            None,
            source_name=str(corpus_path),
            records=records,
        )
        corpora = store.list_epd_corpora()
    return jsonify(
        {
            "corpora": corpora,
            "selected_hash": selected_hash,
            "records": records,
        }
    )


@web_bp.post("/api/epds")
def create_epd() -> Response | tuple[Response, int]:
    store = _get_store()
    body = request.get_json(silent=True) or {}
    corpus_hash = _resolve_target_corpus_hash(
        store, body.pop("corpus_hash", None) or request.args.get("corpus_hash")
    )
    source_name = str(body.get("source") or "Manual EPD Entry").strip()
    try:
        epd = EPDRecord.model_validate(body)
    except ValidationError as exc:
        return jsonify({"error": "Invalid EPD record", "details": exc.errors()}), 400
    if store.get_epd_record(corpus_hash, epd.epd_id) is not None:
        return jsonify({"error": f"EPD '{epd.epd_id}' already exists in corpus '{corpus_hash}'"}), 409
    record = epd.model_dump(mode="json")
    store.save_epd_record(record, corpus_hash=corpus_hash, source_name=source_name)
    return jsonify({"corpus_hash": corpus_hash, "record": record}), 201


@web_bp.patch("/api/epds/<epd_id>")
@web_bp.put("/api/epds/<epd_id>")
def update_epd(epd_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    body = request.get_json(silent=True) or {}
    corpus_hash = _resolve_target_corpus_hash(
        store, body.pop("corpus_hash", None) or request.args.get("corpus_hash")
    )
    existing = store.get_epd_record(corpus_hash, epd_id)
    if existing is None:
        return jsonify({"error": f"EPD '{epd_id}' not found in corpus '{corpus_hash}'"}), 404
    merged = {**existing, **body, "epd_id": epd_id}
    try:
        epd = EPDRecord.model_validate(merged)
    except ValidationError as exc:
        return jsonify({"error": "Invalid EPD record", "details": exc.errors()}), 400
    record = epd.model_dump(mode="json")
    store.save_epd_record(
        record,
        corpus_hash=corpus_hash,
        source_name=str(record.get("source") or "Updated EPD"),
    )
    return jsonify({"corpus_hash": corpus_hash, "record": record})


@web_bp.delete("/api/epds/<epd_id>")
def delete_epd(epd_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    body = request.get_json(silent=True) or {}
    corpus_hash = _resolve_target_corpus_hash(
        store, body.get("corpus_hash") or request.args.get("corpus_hash")
    )
    if not store.delete_epd_record(corpus_hash, epd_id):
        return jsonify({"error": f"EPD '{epd_id}' not found in corpus '{corpus_hash}'"}), 404
    return jsonify({"deleted": True, "epd_id": epd_id, "corpus_hash": corpus_hash})


@web_bp.post("/api/epds/refresh")
@web_bp.post("/api/epds/refresh/start")
def refresh_epds() -> Response | tuple[Response, int]:
    store = _get_store()
    body = request.get_json(silent=True) or {}
    ws_id = body.get("workspace_id")
    if not ws_id or not store.workspace_exists(ws_id):
        ws_list = store.list_workspaces()
        ws_id = ws_list[0]["workspace_id"] if ws_list else uuid.uuid4().hex
        if not ws_list:
            store.create_workspace(ws_id)
    payload, code = _start_epd_refresh_job(store, ws_id)
    return jsonify(payload), code


@web_bp.post("/api/epds/refresh/pause")
def pause_epd_refresh() -> Response | tuple[Response, int]:
    with EPD_LOADING_STATUS_LOCK:
        if EPD_LOADING_STATUS.get("status") != "running":
            return jsonify({"error": f"Cannot pause EPD loading in status '{EPD_LOADING_STATUS.get('status')}'"}), 409
        EPD_PAUSE_EVENT.clear()
        EPD_LOADING_STATUS.update(
            {
                "status": "paused",
                "active": True,
                "is_running": False,
                "is_paused": True,
                "text": "Live EPD loading paused",
            }
        )
        return jsonify(dict(EPD_LOADING_STATUS))


@web_bp.post("/api/epds/refresh/resume")
def resume_epd_refresh() -> Response | tuple[Response, int]:
    with EPD_LOADING_STATUS_LOCK:
        if EPD_LOADING_STATUS.get("status") != "paused":
            return jsonify({"error": f"Cannot resume EPD loading in status '{EPD_LOADING_STATUS.get('status')}'"}), 409
        EPD_PAUSE_EVENT.set()
        EPD_LOADING_STATUS.update(
            {
                "status": "running",
                "active": True,
                "is_running": True,
                "is_paused": False,
                "text": "Resuming live EPD loading...",
            }
        )
        return jsonify(dict(EPD_LOADING_STATUS))


@web_bp.post("/api/epds/refresh/stop")
def stop_epd_refresh() -> Response | tuple[Response, int]:
    with EPD_LOADING_STATUS_LOCK:
        if EPD_LOADING_STATUS.get("status") not in ("running", "paused"):
            return jsonify({"error": f"Cannot stop EPD loading in status '{EPD_LOADING_STATUS.get('status')}'"}), 409
        EPD_STOP_EVENT.set()
        EPD_PAUSE_EVENT.set()
        EPD_LOADING_STATUS.update(
            {
                "status": "stopped",
                "active": False,
                "is_running": False,
                "is_paused": False,
                "text": "Stopping live EPD loading...",
            }
        )
        return jsonify(dict(EPD_LOADING_STATUS))


@web_bp.get("/api/epds/loading")
def get_epd_loading_status() -> Response:
    return jsonify(_get_epd_loading_snapshot())


@web_bp.get("/api/workspaces/<workspace_id>/runs")
def list_workspace_runs(workspace_id: str) -> Response | tuple[Response, int]:
    store = _get_store()
    if not store.workspace_exists(workspace_id):
        return jsonify({"error": "Workspace not found"}), 404
    runs = store.list_runs(workspace_id)
    return jsonify({"runs": runs})


@web_bp.get("/api/workspaces/<workspace_id>/runs/<run_id>")
def get_workspace_run(
    workspace_id: str, run_id: str
) -> Response | tuple[Response, int]:
    store = _get_store()
    run = store.load_run(workspace_id, run_id)
    if run is None:
        return jsonify({"error": "Run not found"}), 404
    summary = (
        AssessmentSummary.model_validate_json(run["summary_json"]).model_dump(
            mode="json"
        )
        if run.get("summary_json")
        else None
    )
    return jsonify(
        {
            "run_id": run["run_id"],
            "status": run["status"],
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
            "error_text": run["error_text"],
            "events": run["events"],
            "summary": summary,
        }
    )
