import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import collector, config, db, heal, mc, security

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("minio-sync")

STATIC_DIR = Path(__file__).parent / "static"
_INTEGRITY_ASSETS = (
    ("app.js", "js/app.js"),
    ("charts.js", "js/charts.js"),
    ("i18n.js", "js/i18n.js"),
    ("app.css", "css/app.css"),
    ("logo.svg", "logo.svg"),
)
_index_html = None
ALLOWED_FLAGS = {"delete", "delete-marker", "existing-objects", "metadata-sync"}
RANGES = {
    "1h": 3600,
    "6h": 6 * 3600,
    "24h": 24 * 3600,
    "7d": 7 * 24 * 3600,
    "30d": 30 * 24 * 3600,
}
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _index_html
    db.connect()
    try:
        mc.refresh_config()
    except Exception:  # noqa: BLE001
        log.exception("failed to prepare mc config")
    _index_html = build_index_html()
    collector.start()
    yield
    await collector.stop()


app = FastAPI(title=config.APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def static_no_store(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/js/") or path.startswith("/static/css/"):
        response.headers["Cache-Control"] = "no-store"
    return response

operator_dep = security.require_role("operator")
admin_dep = security.require_role("admin")


# ------------------------------------------------------------------ helpers

def build_index_html() -> str:
    manifest = {}
    for key, relative in _INTEGRITY_ASSETS:
        path = STATIC_DIR / relative
        manifest[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    template = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    if "__INTEGRITY_MANIFEST__" not in template:
        log.error("index.html has no integrity manifest placeholder")
    return template.replace("__INTEGRITY_MANIFEST__", json.dumps(manifest))


def index_html() -> str:
    global _index_html
    if _index_html is None:
        _index_html = build_index_html()
    return _index_html


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 6:
        return "…"
    return f"{key[:2]}…{key[-2:]}"


def parse_json(text: str, default):
    try:
        return json.loads(text or "")
    except (TypeError, ValueError):
        return default


def cluster_public(row: dict, include_buckets: bool = False) -> dict:
    snapshot = parse_json(row.get("snapshot_json"), {})
    out = {
        "id": row["id"],
        "name": row["name"],
        "endpoint": row["endpoint"],
        "access_key_masked": mask_key(row["access_key"]),
        "insecure": bool(row["insecure"]),
        "region": row["region"],
        "version": row["version"],
        "mode": row["mode"],
        "status": row["status"],
        "last_error": row["last_error"],
        "last_ok_at": row["last_ok_at"],
        "last_check_at": row["last_check_at"],
        "created_at": row["created_at"],
        "snapshot": snapshot,
    }
    if include_buckets:
        out["buckets"] = [
            {
                "name": b["name"],
                "size_bytes": b["size_bytes"],
                "objects": b["objects"],
                "versions": b["versions"],
                "versioning": b["versioning"],
                "rules_count": b["rules_count"],
                "updated_at": b["updated_at"],
                "usage_changed_at": b["usage_changed_at"] or b["updated_at"],
            }
            for b in db.q(
                "SELECT * FROM buckets WHERE cluster_id=? ORDER BY size_bytes DESC, name",
                (row["id"],),
            )
        ]
    return out


def cluster_ref(cluster_id):
    if not cluster_id:
        return None
    row = db.q1(
        "SELECT id, name, endpoint, status, insecure FROM clusters WHERE id=?",
        (cluster_id,),
    )
    if row:
        return row
    return {"id": cluster_id, "name": f"#{cluster_id}", "endpoint": "",
            "status": "unknown", "insecure": 0}


def _pending_is_stuck(group_id: int, status: dict, settings: dict) -> bool:
    pending = int(status.get("pending_count") or
                  (status.get("metrics") or {}).get("pending_count") or 0)
    if not pending:
        return False
    minutes = int(settings.get("pending_warn_minutes", 15))
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    rows = db.q(
        "SELECT data_json FROM group_samples WHERE group_id=? AND ts>=? ORDER BY ts",
        (group_id, cutoff),
    )
    if len(rows) < 3:
        return False
    first_pending = first_bytes = last_pending = last_bytes = None
    baseline_replicated = None
    replicated_grew = False
    for row in rows:
        data = parse_json(row["data_json"], {})
        pending_count = int(data.get("pending_count") or 0)
        if pending_count <= 0:
            return False
        pending_bytes = int(data.get("pending_bytes") or 0)
        replicated = int(data.get("replicated_count") or 0)
        if first_pending is None:
            first_pending = pending_count
            first_bytes = pending_bytes
            baseline_replicated = replicated
        elif replicated > baseline_replicated:
            replicated_grew = True
        last_pending = pending_count
        last_bytes = pending_bytes
    if replicated_grew:
        return False
    return not (last_pending < first_pending or last_bytes < first_bytes)


def rule_public(row: dict) -> dict:
    return {
        "id": row["id"],
        "bucket": row["bucket"],
        "remote_bucket": row["remote_bucket"],
        "owner": row["owner"],
        "rule_id": row["rule_id"],
        "arn": row["arn"],
        "priority": row["priority"],
        "flags": parse_json(row["flags_json"], []),
        "prefix": row["prefix"],
        "tags": row["tags"],
        "storage_class": row["storage_class"],
        "bandwidth": row["bandwidth"],
        "sync_mode": bool(row["sync_mode"]),
        "enabled": bool(row["enabled"]),
        "missing": bool(row["missing"]),
        "status": parse_json(row["status_json"], {}),
        "last_error": row["last_error"],
        "updated_at": row["updated_at"],
    }


def _site_divergence(sites: list, metrics: dict, source_id: Optional[int] = None) -> dict:
    metrics = metrics or {}
    refs = [site for site in sites if site and site.get("id")]
    empty = {
        "sites": [{"cluster_id": ref["id"], "name": ref["name"]} for ref in refs],
        "buckets": [],
        "total_delta_size": 0,
        "total_delta_objects": 0,
        "missing_buckets": 0,
        "source_objects": 0,
        "replication": {
            "replica_count": int(metrics.get("replica_count") or 0),
            "replica_size": int(metrics.get("replica_bytes") or 0),
            "pending_count": int(metrics.get("pending_count") or 0),
            "pending_bytes": int(metrics.get("pending_bytes") or 0),
            "errors_total": int(metrics.get("errors_total") or 0),
            "errors_last_hour": int(metrics.get("errors_last_hour") or 0),
            "failed_count": int(metrics.get("failed_count") or 0),
            "failed_bytes": int(metrics.get("failed_bytes") or 0),
            "failed_total_count": int(metrics.get("failed_total_count") or 0),
            "failed_bytes_total": int(metrics.get("failed_bytes_total") or 0),
        },
        "diagnosis": {"level": "ok", "text": "Недостаточно данных для сравнения"},
        "updated_at": db.now(),
    }
    if len(refs) < 2:
        return empty

    per_site = {}
    names = set()
    for ref in refs:
        rows = db.q(
            "SELECT name, size_bytes, objects, versions, updated_at"
            " FROM buckets WHERE cluster_id=?",
            (ref["id"],),
        )
        per_site[ref["id"]] = {row["name"]: row for row in rows}
        names.update(per_site[ref["id"]].keys())

    buckets = []
    total_size = 0
    total_objects = 0
    missing_buckets = 0
    for name in sorted(names):
        cells = []
        sizes = []
        objects = []
        missing = []
        for ref in refs:
            row = per_site[ref["id"]].get(name)
            present = row is not None
            size = int(row["size_bytes"]) if row else 0
            count = int(row["objects"]) if row else 0
            versions = int(row["versions"]) if row else 0
            cells.append(
                {
                    "cluster_id": ref["id"],
                    "name": ref["name"],
                    "present": present,
                    "size_bytes": size,
                    "objects": count,
                    "versions": versions,
                    "updated_at": row["updated_at"] if row else "",
                }
            )
            sizes.append(size)
            objects.append(count)
            if not present:
                missing.append(ref["name"])
        delta_size = max(sizes) - min(sizes)
        delta_objects = max(objects) - min(objects)
        if missing:
            missing_buckets += 1
        total_size += delta_size
        total_objects += delta_objects
        buckets.append(
            {
                "bucket": name,
                "sites": cells,
                "delta_size": delta_size,
                "delta_objects": delta_objects,
                "missing": missing,
            }
        )
    buckets.sort(
        key=lambda item: (-item["delta_size"], -item["delta_objects"], item["bucket"])
    )
    primary_id = source_id if source_id in per_site else refs[0]["id"]
    primary_objects = sum(
        int(row["objects"] or 0) for row in per_site[primary_id].values()
    )
    replica_count = int(metrics.get("replica_count") or 0)
    replica_size = int(metrics.get("replica_bytes") or 0)
    pending_count = int(metrics.get("pending_count") or 0)
    pending_bytes = int(metrics.get("pending_bytes") or 0)
    errors_total = int(metrics.get("errors_total") or 0)
    errors_last_hour = int(metrics.get("errors_last_hour") or 0)
    failed_count = int(metrics.get("failed_count") or 0)
    failed_bytes = int(metrics.get("failed_bytes") or 0)
    failed_total_count = int(metrics.get("failed_total_count") or 0)
    failed_bytes_total = int(metrics.get("failed_bytes_total") or 0)
    hour_errors = errors_last_hour + failed_count
    total_errors = errors_total + failed_total_count
    if hour_errors > 0:
        level = "error"
        text = (f"Ошибки репликации за час: {hour_errors} "
                f"(всего: {total_errors})")
    elif pending_count > 0:
        level = "lag"
        text = f"Очередь репликации: {pending_count} объектов ({pending_bytes} байт)"
    elif total_size > 0 or total_objects > 0:
        if primary_objects and replica_count >= primary_objects:
            level = "cache"
            text = (f"Репликация обработала {replica_count} объектов; "
                    "расхождение, вероятно, из-за отставания usage-кэша")
        else:
            level = "check"
            text = (f"Репликация обработала {replica_count} из {primary_objects} "
                    "объектов источника — требуется проверка")
    else:
        level = "ok"
        text = "Расхождений нет"
    return {
        "sites": [{"cluster_id": ref["id"], "name": ref["name"]} for ref in refs],
        "buckets": buckets,
        "total_delta_size": total_size,
        "total_delta_objects": total_objects,
        "missing_buckets": missing_buckets,
        "source_objects": primary_objects,
        "replication": {
            "replica_count": replica_count,
            "replica_size": replica_size,
            "pending_count": pending_count,
            "pending_bytes": pending_bytes,
            "errors_total": errors_total,
            "errors_last_hour": errors_last_hour,
            "failed_count": failed_count,
            "failed_bytes": failed_bytes,
            "failed_total_count": failed_total_count,
            "failed_bytes_total": failed_bytes_total,
        },
        "diagnosis": {"level": level, "text": text},
        "updated_at": db.now(),
    }


_DIAG_ORDER = {"ok": 0, "cache": 1, "lag": 2, "check": 3, "error": 4, "external": 5}


def _diag(level: str, text: str) -> dict:
    return {"level": level, "text": text}


def _chk(label: str, level: str = "ok", hint: str = "", **value) -> dict:
    item = {"label": label, "level": level, "hint": hint}
    item.update(value)
    return item


def _diag_ui_level(level: str) -> str:
    return {
        "ok": "ok",
        "cache": "warn",
        "lag": "warn",
        "check": "bad",
        "error": "bad",
        "external": "warn",
    }.get(level, "muted")


def _site_checklist(divergence: dict, status: dict) -> list:
    repl = divergence.get("replication") or {}
    diag = divergence.get("diagnosis") or {}
    online = int(status.get("sites_online") or 0)
    total = int(status.get("sites_total") or 0)
    errors_hour = (int(repl.get("errors_last_hour") or 0)
                   + int(repl.get("failed_count") or 0))
    errors_total = (int(repl.get("errors_total") or 0)
                    + int(repl.get("failed_total_count") or 0))
    pending_count = int(repl.get("pending_count") or 0)
    items = [
        _chk(
            "Сайты online",
            "ok" if total and online == total else ("bad" if total else "muted"),
            text=f"{online} / {total}",
        ),
        _chk(
            "Ошибки репликации",
            "bad" if errors_hour else ("warn" if errors_total else "ok"),
            text=f"за час {errors_hour} · всего {errors_total}",
            hint="Исторические ошибки не влияют на итог, если за час их нет"
            if errors_total and not errors_hour else "",
        ),
        _chk(
            "Очередь",
            "warn" if pending_count else "ok",
            kind="count_bytes",
            count=pending_count,
            bytes=int(repl.get("pending_bytes") or 0),
        ),
        _chk(
            "Реплицировано",
            kind="count_bytes",
            count=int(repl.get("replica_count") or 0),
            bytes=int(repl.get("replica_size") or 0),
        ),
        _chk(
            "Объектов источника (usage)",
            kind="count",
            count=int(divergence.get("source_objects") or 0),
        ),
        _chk(
            "Расхождение usage",
            "warn" if (divergence.get("total_delta_size") or
                       divergence.get("total_delta_objects")) else "ok",
            kind="count_bytes",
            count=int(divergence.get("total_delta_objects") or 0),
            bytes=int(divergence.get("total_delta_size") or 0),
            hint="Сравнение usage-статистики сайтов",
        ),
        _chk("Итог", _diag_ui_level(diag.get("level")), text=diag.get("text") or "—"),
    ]
    return items


def _bucket_divergence(row: dict, rules: list, status: dict) -> dict:
    source_id = row["source_cluster_id"]
    target_id = row["target_cluster_id"]
    names = sorted({rule["bucket"] for rule in rules})
    empty = {
        "buckets": [],
        "total_delta_size": 0,
        "total_delta_objects": 0,
        "buckets_total": len(names),
        "buckets_divergent": 0,
        "replication": {"replicated_count": 0, "pending_count": 0,
                        "failed_count": 0, "rate_bps": 0},
        "diagnosis": _diag("check", "Недостаточно данных для сравнения"),
        "updated_at": db.now(),
    }
    if not names:
        return empty

    source_status = (db.q1("SELECT status FROM clusters WHERE id=?", (source_id,))
                     or {}).get("status", "")
    target_status = None
    if target_id:
        target_status = (db.q1("SELECT status FROM clusters WHERE id=?", (target_id,))
                         or {}).get("status", "")
    status_buckets = {item.get("bucket"): item
                      for item in (status.get("buckets") or [])}
    external = target_id is None

    buckets = []
    total_size = 0
    total_objects = 0
    replicated_count = 0
    replicated_bytes = 0
    pending_count = 0
    pending_bytes = 0
    failed_count = 0
    rate_bps = 0
    source_objects_total = 0
    source_size_total = 0
    worst = "ok"
    for name in names:
        forward = next(
            (rule for rule in rules
             if rule["bucket"] == name and rule["owner"] == "a"),
            None,
        )
        target_name = (forward or {}).get("remote_bucket") or name
        src = db.q1(
            "SELECT name, size_bytes, objects FROM buckets"
            " WHERE cluster_id=? AND name=?",
            (source_id, name),
        )
        tgt = None
        if target_id:
            tgt = db.q1(
                "SELECT name, size_bytes, objects FROM buckets"
                " WHERE cluster_id=? AND name=?",
                (target_id, target_name),
            )
        bucket_status = status_buckets.get(name) or {}
        bucket_pending = int(bucket_status.get("pending_count") or 0)
        bucket_failed = int(bucket_status.get("failed_count") or 0)
        bucket_replicated = int(bucket_status.get("replicated_count") or 0)
        bucket_replicated_bytes = int(bucket_status.get("replicated_bytes") or 0)
        bucket_pending_bytes = int(bucket_status.get("pending_bytes") or 0)
        src_size = int(src["size_bytes"]) if src else 0
        src_objects = int(src["objects"]) if src else 0
        source_objects_total += src_objects
        source_size_total += src_size
        tgt_size = int(tgt["size_bytes"]) if tgt else 0
        tgt_objects = int(tgt["objects"]) if tgt else 0
        delta_size = abs(src_size - tgt_size) if tgt else src_size
        delta_objects = abs(src_objects - tgt_objects) if tgt else src_objects

        if external:
            diagnosis = _diag("external", "Целевой кластер не подключён — расхождение не проверить")
        elif bucket_status.get("last_error"):
            diagnosis = _diag("error", str(bucket_status["last_error"])[:300])
        elif source_status != "online":
            diagnosis = _diag("error", "Кластер-источник недоступен")
        elif target_status != "online":
            diagnosis = _diag("error", "Кластер-приёмник недоступен")
        elif src is None and tgt is None:
            diagnosis = _diag("check", "Нет статистики по бакету на обоих кластерах")
        elif src is None:
            diagnosis = _diag("check", "Нет статистики по бакету на источнике")
        elif tgt is None:
            diagnosis = _diag("check", "Бакет отсутствует на приёмнике или статистика ещё не собрана")
        elif bucket_failed > 0:
            diagnosis = _diag("error", f"Ошибки репликации: {bucket_failed}")
        elif bucket_pending > 0:
            diagnosis = _diag("lag", f"Очередь репликации: {bucket_pending} объектов")
        elif delta_size > 0 or delta_objects > 0:
            if src_objects and bucket_replicated >= src_objects:
                diagnosis = _diag(
                    "cache",
                    f"Репликация обработала {bucket_replicated} объектов; "
                    "расхождение, вероятно, из-за отставания usage-кэша",
                )
            else:
                diagnosis = _diag(
                    "check",
                    f"Репликация обработала {bucket_replicated} из {src_objects} "
                    "объектов источника — требуется проверка",
                )
        else:
            diagnosis = _diag("ok", "Расхождений нет")

        if _DIAG_ORDER[diagnosis["level"]] > _DIAG_ORDER[worst]:
            worst = diagnosis["level"]
        if diagnosis["level"] != "ok":
            total_size += delta_size
            total_objects += delta_objects
        replicated_count += bucket_replicated
        replicated_bytes += bucket_replicated_bytes
        pending_count += bucket_pending
        pending_bytes += bucket_pending_bytes
        failed_count += bucket_failed
        rate_bps += int(bucket_status.get("rate_bps") or 0)
        buckets.append(
            {
                "bucket": name,
                "target_bucket": target_name,
                "source": {"present": src is not None, "size_bytes": src_size,
                           "objects": src_objects},
                "target": {"present": tgt is not None, "size_bytes": tgt_size,
                           "objects": tgt_objects},
                "delta_size": delta_size,
                "delta_objects": delta_objects,
                "pending_count": bucket_pending,
                "failed_count": bucket_failed,
                "replicated_count": bucket_replicated,
                "diagnosis": diagnosis,
            }
        )

    buckets.sort(key=lambda item: (-_DIAG_ORDER[item["diagnosis"]["level"]],
                                   -item["delta_size"], item["bucket"]))
    divergent = [item for item in buckets if item["diagnosis"]["level"] != "ok"]
    if worst == "ok":
        text = "Расхождений нет"
    elif divergent:
        text = f"{divergent[0]['bucket']}: {divergent[0]['diagnosis']['text']}"
    else:
        text = empty["diagnosis"]["text"]
    missing_rules = sum(1 for rule in rules if rule["missing"])
    source_online = source_status == "online"
    target_online = target_status == "online"
    checklist = [
        _chk("Источник", "ok" if source_online else "bad",
             text="online" if source_online else "offline"),
        _chk(
            "Приёмник",
            "warn" if external else ("ok" if target_online else "bad"),
            text="не подключён" if external else ("online" if target_online else "offline"),
        ),
        _chk(
            "Бакеты",
            "warn" if divergent else "ok",
            text=f"проверено {len(buckets)} · с расхождением {len(divergent)}",
        ),
        _chk("Ошибки репликации", "bad" if failed_count else "ok",
             kind="count", count=failed_count),
        _chk("Очередь", "warn" if pending_count else "ok",
             kind="count_bytes", count=pending_count, bytes=pending_bytes),
        _chk("Реплицировано", kind="count_bytes",
             count=replicated_count, bytes=replicated_bytes),
        _chk("Объектов источника (usage)", kind="count", count=source_objects_total),
        _chk(
            "Расхождение usage",
            "warn" if (total_size or total_objects) else "ok",
            kind="count_bytes", count=total_objects, bytes=total_size,
            hint="Сравнение usage-статистики бакетов",
        ),
        _chk(
            "Правила",
            "bad" if missing_rules else "ok",
            text=f"{len(rules)} · не найдено {missing_rules}",
        ),
        _chk("Итог", _diag_ui_level(worst), text=text),
    ]
    return {
        "buckets": buckets,
        "total_delta_size": total_size,
        "total_delta_objects": total_objects,
        "buckets_total": len(buckets),
        "buckets_divergent": len(divergent),
        "source_objects": source_objects_total,
        "source_size": source_size_total,
        "replication": {
            "replicated_count": replicated_count,
            "replicated_bytes": replicated_bytes,
            "pending_count": pending_count,
            "pending_bytes": pending_bytes,
            "failed_count": failed_count,
            "rate_bps": rate_bps,
        },
        "diagnosis": _diag(worst, text),
        "checklist": checklist,
        "updated_at": db.now(),
    }


def _scanner_checklist(row: dict) -> list:
    ids = []
    if row["type"] == "site":
        ids.append(row["source_cluster_id"])
        ids.extend(parse_json(row["sites_json"], []))
    else:
        ids.append(row["source_cluster_id"])
        if row["target_cluster_id"]:
            ids.append(row["target_cluster_id"])
    items = []
    seen = set()
    for cluster_id in ids:
        try:
            cluster_id = int(cluster_id)
        except (TypeError, ValueError):
            continue
        if cluster_id in seen:
            continue
        seen.add(cluster_id)
        cluster = db.q1(
            "SELECT name, status, snapshot_json FROM clusters WHERE id=?",
            (cluster_id,),
        )
        if not cluster:
            continue
        scanner = parse_json(cluster["snapshot_json"], {}).get("scanner") or {}
        if cluster["status"] != "online":
            level, value = "bad", "кластер offline"
        elif not scanner:
            level, value = "muted", "нет данных"
        elif scanner.get("error"):
            level = "warn"
            value = f"speed={scanner.get('speed') or '—'} · ошибка"
        else:
            level = "ok"
            value = (
                f"speed={scanner.get('speed') or '—'}"
                f" · цикл {int(scanner.get('cycle') or 0)}"
            )
            if scanner.get("ongoing_buckets"):
                value += f" · в работе {int(scanner['ongoing_buckets'])}"
            rate = scanner.get("scan_objects_min")
            if rate is None:
                rate = scanner.get("ops_min") or 0
            value += f" · {int(rate)} объектов/мин"
        hint = ""
        if scanner.get("updated_at"):
            hint = f"обновлено: {scanner['updated_at']}"
        items.append(_chk(f"Сканер: {cluster['name']}", level, text=value, hint=hint))
    return items


def _append_scanner_checklist(divergence: dict, row: dict) -> None:
    scanner_items = _scanner_checklist(row)
    if not scanner_items:
        return
    items = list(divergence.get("checklist") or [])
    if items and items[-1].get("label") == "Итог":
        items = items[:-1] + scanner_items + [items[-1]]
    else:
        items += scanner_items
    divergence["checklist"] = items


def _scheme_batch_active(group: dict) -> bool:
    active_ids = set()
    for key in ("source_cluster_id", "target_cluster_id"):
        cid = group.get(key)
        if not cid:
            continue
        row = db.q1("SELECT snapshot_json FROM clusters WHERE id=?", (cid,))
        snapshot = parse_json(row["snapshot_json"], {}) if row else {}
        for job in ((snapshot.get("batch") or {}).get("jobs") or []):
            status = str(job.get("status") or "").lower()
            if status and not any(
                word in status for word in ("complete", "failed", "cancel")
            ):
                active_ids.add(job.get("id") or "")
    if not active_ids:
        return False
    for row in db.q(
        "SELECT details FROM audit_log WHERE action='scheme_batch_start'"
        " AND object_id=? ORDER BY id DESC LIMIT 50",
        (str(group["id"]),),
    ):
        parts = (row["details"] or "").split()
        if any(part in active_ids for part in parts):
            return True
    return False


def group_public(row: dict, settings: Optional[dict] = None) -> dict:
    settings = settings or db.get_settings()
    rules = db.q(
        "SELECT * FROM scheme_rules WHERE group_id=? ORDER BY bucket, owner, priority",
        (row["id"],),
    )
    status = parse_json(row["status_json"], {})
    sites = []
    divergence = None
    if row["type"] == "site":
        for cluster_id in parse_json(row["sites_json"], []):
            ref = cluster_ref(cluster_id)
            if ref:
                sites.append(ref)
        divergence = _site_divergence(
            sites, status.get("metrics") or {}, row["source_cluster_id"]
        )
        divergence["checklist"] = _site_checklist(divergence, status)
    elif row["type"] == "bucket":
        divergence = _bucket_divergence(row, rules, status)
    if divergence is not None:
        _append_scanner_checklist(divergence, row)
    return {
        "id": row["id"],
        "name": row["name"],
        "type": row["type"],
        "source": cluster_ref(row["source_cluster_id"]),
        "target": cluster_ref(row["target_cluster_id"]),
        "target_endpoint": row["target_endpoint"],
        "direction": row["direction"],
        "sites": sites,
        "divergence": divergence,
        "replicate_ilm_expiry": bool(row["replicate_ilm_expiry"]),
        "enabled": bool(row["enabled"]),
        "status": status,
        "last_error": row["last_error"],
        "rules": [rule_public(rule) for rule in rules],
        "buckets": sorted({rule["bucket"] for rule in rules}),
        "pending_stuck": _pending_is_stuck(row["id"], status, settings),
        "batch_active": (_scheme_batch_active(row)
                         if row["type"] != "site" else False),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "must_change": bool(user["must_change"]),
    }


def cutoff_iso(range_key: str) -> str:
    seconds = RANGES.get(range_key, RANGES["24h"])
    moment = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    return moment.isoformat(timespec="seconds")


def cutoff_iso_from(end_ts: str, range_key: str) -> str:
    seconds = RANGES.get(range_key, RANGES["24h"])
    try:
        end = datetime.fromisoformat((end_ts or "").replace("Z", "+00:00"))
    except ValueError:
        return cutoff_iso(range_key)
    return (end - timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _numeric_keys(rows: list) -> list:
    keys = set()
    for row in rows:
        for key, value in row.items():
            if key == "ts" or isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                keys.add(key)
    return sorted(keys)


def downsample(rows: list, max_points: int = 400, keys: Optional[list] = None) -> list:
    """Keep min/max of every numeric series, so spikes never disappear."""
    if len(rows) <= max_points:
        return rows
    keys = keys or _numeric_keys(rows)
    if not keys:
        step = len(rows) / max_points
        return [rows[int(i * step)] for i in range(max_points)]
    buckets = max(1, max_points // 2)
    selected = {0, len(rows) - 1}
    for key in keys:
        for bucket in range(buckets):
            start = bucket * len(rows) // buckets
            end = (bucket + 1) * len(rows) // buckets
            if end <= start:
                continue
            min_index = max_index = start
            min_value = max_value = None
            for index in range(start, end):
                value = rows[index].get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                if min_value is None or value < min_value:
                    min_value, min_index = value, index
                if max_value is None or value > max_value:
                    max_value, max_index = value, index
            selected.add(min_index)
            selected.add(max_index)
    return [rows[index] for index in sorted(selected)]


def get_cluster(cluster_id: int) -> dict:
    row = db.q1("SELECT * FROM clusters WHERE id=?", (cluster_id,))
    if not row:
        raise HTTPException(404, "Кластер не найден")
    return row


def get_group(group_id: int) -> dict:
    row = db.q1("SELECT * FROM scheme_groups WHERE id=?", (group_id,))
    if not row:
        raise HTTPException(404, "Схема не найдена")
    return row


def fail(result: mc.McResult, prefix: str = "") -> None:
    message = result.error_message()
    raise HTTPException(400, f"{prefix}{message}" if prefix else message)


def _validate_bucket_name(name: str) -> str:
    name = (name or "").strip()
    if not BUCKET_RE.match(name) or ".." in name:
        raise HTTPException(400, "Некорректное имя бакета (3–63 символа: a-z, 0-9, точка, дефис)")
    return name


def _normalize_object_prefix(prefix: str) -> str:
    value = (prefix or "").replace("\\", "/").lstrip("/")
    if len(value) > 2048:
        raise HTTPException(400, "Слишком длинный путь")
    if value and not value.endswith("/"):
        value += "/"
    return value


def _clean_upload_name(raw: str) -> str:
    value = str(raw or "").replace("\\", "/").split("/")[-1].strip()
    if not value or value in (".", "..") or any(ord(ch) < 32 for ch in value):
        raise HTTPException(400, "Некорректное имя файла")
    return value


def _clean_folder_path(raw: str) -> str:
    value = str(raw or "").replace("\\", "/").strip("/")
    parts = [part.strip() for part in value.split("/")]
    if (not parts or any(not part or part in (".", "..") for part in parts)
            or any(ord(ch) < 32 for part in parts for ch in part)):
        raise HTTPException(400, "Некорректное имя папки")
    return "/".join(parts) + "/"


def _normalize_object_path(raw: str) -> str:
    value = str(raw or "").replace("\\", "/").strip().lstrip("/")
    if not value or len(value) > 2048 or any(ord(ch) < 32 for ch in value):
        raise HTTPException(400, "Некорректный путь объекта")
    is_folder = value.endswith("/")
    parts = [part for part in value.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        raise HTTPException(400, "Некорректный путь объекта")
    return "/".join(parts) + ("/" if is_folder else "")


# ------------------------------------------------------------------ auth

class LoginBody(BaseModel):
    username: str
    password: str


class PasswordBody(BaseModel):
    old_password: str
    new_password: str


class UserCreateBody(BaseModel):
    username: str
    password: str
    role: str = "viewer"


class UserPatchBody(BaseModel):
    password: Optional[str] = None
    role: Optional[str] = None


@app.post("/api/login")
def login(body: LoginBody, response: Response):
    user = db.q1("SELECT * FROM users WHERE username=?", (body.username.strip(),))
    if not user or not security.verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Неверный логин или пароль")
    token = security.make_token(user["username"])
    response.set_cookie(
        "mss_session", token, max_age=7 * 24 * 3600, httponly=True, samesite="lax", path="/"
    )
    return {"user": public_user(user)}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("mss_session", path="/")
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(security.current_user)):
    return {"user": public_user(user)}


@app.post("/api/me/password")
def change_password(body: PasswordBody, request: Request,
                    user: dict = Depends(security.current_user)):
    if not security.verify_password(body.old_password, user["password_hash"]):
        raise HTTPException(400, "Текущий пароль неверен")
    if len(body.new_password) < 4:
        raise HTTPException(400, "Новый пароль слишком короткий (минимум 4 символа)")
    db.x(
        "UPDATE users SET password_hash=?, must_change=0, updated_at=? WHERE id=?",
        (security.hash_password(body.new_password), db.now(), user["id"]),
    )
    db.audit(user["username"], "change_password", "user", user["id"], "", client_ip(request))
    return {"ok": True}


# ------------------------------------------------------------------ users

def _validate_role(role: str) -> None:
    if role not in config.ROLES:
        raise HTTPException(400, "Неизвестная роль")


@app.get("/api/users")
def list_users(user: dict = Depends(admin_dep)):
    return [
        {
            "id": u["id"],
            "username": u["username"],
            "role": u["role"],
            "must_change": bool(u["must_change"]),
            "created_at": u["created_at"],
        }
        for u in db.q("SELECT * FROM users ORDER BY id")
    ]


@app.post("/api/users")
def create_user(body: UserCreateBody, request: Request, user: dict = Depends(admin_dep)):
    username = body.username.strip()
    if not re.match(r"^[A-Za-z0-9_.\-]{3,32}$", username):
        raise HTTPException(400, "Логин: 3–32 символа, латиница, цифры, _ . -")
    if len(body.password) < 4:
        raise HTTPException(400, "Пароль слишком короткий (минимум 4 символа)")
    _validate_role(body.role)
    if db.q1("SELECT id FROM users WHERE username=?", (username,)):
        raise HTTPException(400, "Пользователь уже существует")
    user_id = db.x(
        "INSERT INTO users(username, password_hash, role, must_change, created_at, updated_at)"
        " VALUES(?,?,?,0,?,?)",
        (username, security.hash_password(body.password), body.role, db.now(), db.now()),
    )
    db.audit(user["username"], "create_user", "user", user_id, body.role, client_ip(request))
    return {"id": user_id}


@app.patch("/api/users/{user_id}")
def patch_user(user_id: int, body: UserPatchBody, request: Request,
               user: dict = Depends(admin_dep)):
    target = db.q1("SELECT * FROM users WHERE id=?", (user_id,))
    if not target:
        raise HTTPException(404, "Пользователь не найден")
    if body.role is not None:
        _validate_role(body.role)
        if target["role"] == "admin" and body.role != "admin":
            admins = db.q1("SELECT COUNT(*) AS c FROM users WHERE role='admin'")
            if admins["c"] <= 1:
                raise HTTPException(400, "Нельзя снять роль с последнего администратора")
        db.x("UPDATE users SET role=?, updated_at=? WHERE id=?", (body.role, db.now(), user_id))
    if body.password:
        if len(body.password) < 4:
            raise HTTPException(400, "Пароль слишком короткий")
        db.x(
            "UPDATE users SET password_hash=?, must_change=0, updated_at=? WHERE id=?",
            (security.hash_password(body.password), db.now(), user_id),
        )
    db.audit(user["username"], "update_user", "user", user_id, "", client_ip(request))
    return {"ok": True}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, request: Request, user: dict = Depends(admin_dep)):
    if user_id == user["id"]:
        raise HTTPException(400, "Нельзя удалить самого себя")
    target = db.q1("SELECT * FROM users WHERE id=?", (user_id,))
    if not target:
        raise HTTPException(404, "Пользователь не найден")
    if target["role"] == "admin":
        admins = db.q1("SELECT COUNT(*) AS c FROM users WHERE role='admin'")
        if admins["c"] <= 1:
            raise HTTPException(400, "Нельзя удалить последнего администратора")
    db.x("DELETE FROM users WHERE id=?", (user_id,))
    db.audit(user["username"], "delete_user", "user", user_id, target["username"],
             client_ip(request))
    return {"ok": True}


# ------------------------------------------------------------------ settings

@app.get("/api/settings")
def get_settings(user: dict = Depends(admin_dep)):
    return db.get_settings()


@app.put("/api/settings")
def update_settings(payload: dict, request: Request, user: dict = Depends(admin_dep)):
    current = db.get_settings()
    limits = {
        "poll_interval_sec": (5, 3600),
        "bucket_refresh_sec": (10, 86400),
        "retention_days": (1, 3650),
        "free_space_warn_pct": (1, 99),
        "pending_warn_minutes": (1, 1440),
    }
    updates = {}
    for key, (low, high) in limits.items():
        if key in payload and payload[key] is not None:
            try:
                value = int(payload[key])
            except (TypeError, ValueError):
                raise HTTPException(400, f"Некорректное значение {key}")
            if not low <= value <= high:
                raise HTTPException(400, f"{key}: допустимо от {low} до {high}")
            updates[key] = value
    if not updates:
        return current
    db.set_settings(updates)
    db.audit(user["username"], "update_settings", "settings", "", json.dumps(updates),
             client_ip(request))
    collector.trigger()
    return db.get_settings()


# ------------------------------------------------------------------ audit

@app.get("/api/audit")
def audit_log(limit: int = 100, offset: int = 0, user: dict = Depends(admin_dep)):
    limit = max(1, min(500, limit))
    offset = max(0, offset)
    return {
        "items": db.q(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
        ),
        "total": db.q1("SELECT COUNT(*) AS c FROM audit_log")["c"],
    }


# ------------------------------------------------------------------ clusters

class ClusterBody(BaseModel):
    name: str
    endpoint: str
    access_key: str
    secret_key: str
    insecure: bool = False
    region: str = ""


class ClusterPatchBody(BaseModel):
    name: Optional[str] = None
    endpoint: Optional[str] = None
    access_key: Optional[str] = None
    secret_key: Optional[str] = None
    insecure: Optional[bool] = None
    region: Optional[str] = None


@app.get("/api/clusters")
def list_clusters(user: dict = Depends(security.current_user)):
    return [cluster_public(row, include_buckets=False)
            for row in db.q("SELECT * FROM clusters ORDER BY id")]


@app.post("/api/clusters/probe")
def probe_cluster(body: ClusterBody, user: dict = Depends(operator_dep)):
    endpoint = mc.normalize_endpoint(body.endpoint)
    if not endpoint or not body.access_key or not body.secret_key:
        raise HTTPException(400, "Заполните endpoint, access key и secret key")
    try:
        info = mc.test_connection(endpoint, body.access_key, body.secret_key, body.insecure)
    except mc.McError as exc:
        raise HTTPException(400, str(exc))
    return {
        "ok": True,
        "version": info["version"],
        "mode": info["mode"],
        "nodes_total": info["nodes_total"],
        "buckets_count": info["buckets_count"],
    }


@app.post("/api/clusters")
def create_cluster(body: ClusterBody, request: Request, user: dict = Depends(operator_dep)):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Укажите имя кластера")
    if len(name) > 64:
        raise HTTPException(400, "Имя кластера слишком длинное")
    endpoint = mc.normalize_endpoint(body.endpoint)
    if not endpoint:
        raise HTTPException(400, "Укажите endpoint")
    if not re.match(r"^https?://[^\s/]+", endpoint):
        raise HTTPException(400, "Endpoint должен иметь вид http(s)://host:port")
    if not body.access_key or not body.secret_key:
        raise HTTPException(400, "Укажите access key и secret key")
    if db.q1("SELECT id FROM clusters WHERE name=?", (name,)):
        raise HTTPException(400, "Кластер с таким именем уже есть")

    try:
        info = mc.test_connection(endpoint, body.access_key, body.secret_key, body.insecure)
    except mc.McError as exc:
        raise HTTPException(400, f"Не удалось подключиться: {exc}")

    ts = db.now()
    alias = "c" + uuid.uuid4().hex[:8]
    snapshot = {
        "mode": info["mode"],
        "deployment_id": info["deployment_id"],
        "version": info["version"],
        "buckets_count": info["buckets_count"],
        "objects_count": info["objects_count"],
        "versions_count": info["versions_count"],
        "nodes": info["nodes"],
        "nodes_online": info["nodes_online"],
        "nodes_total": info["nodes_total"],
        "drives_online": info["drives_online"],
        "drives_total": info["drives_total"],
        "capacity": info["capacity"],
    }
    cluster_id = db.x(
        "INSERT INTO clusters(name, endpoint, access_key, secret_enc, insecure, region, alias,"
        " version, mode, status, last_ok_at, last_check_at, snapshot_json, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,'online',?,?,?,?,?)",
        (
            name, endpoint, body.access_key, security.encrypt_secret(body.secret_key),
            1 if body.insecure else 0, body.region.strip(), alias, info["version"],
            info["mode"], ts, ts, json.dumps(snapshot), ts, ts,
        ),
    )
    mc.refresh_config()
    db.audit(user["username"], "create_cluster", "cluster", cluster_id, name,
             client_ip(request))
    collector.trigger()
    return cluster_public(db.q1("SELECT * FROM clusters WHERE id=?", (cluster_id,)))


@app.patch("/api/clusters/{cluster_id}")
def patch_cluster(cluster_id: int, body: ClusterPatchBody, request: Request,
                  user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    name = body.name.strip() if body.name is not None else row["name"]
    if not name:
        raise HTTPException(400, "Имя кластера не может быть пустым")
    if name != row["name"] and db.q1("SELECT id FROM clusters WHERE name=? AND id<>?",
                                     (name, cluster_id)):
        raise HTTPException(400, "Кластер с таким именем уже есть")
    endpoint = mc.normalize_endpoint(body.endpoint) if body.endpoint is not None else row["endpoint"]
    access_key = body.access_key or row["access_key"]
    insecure = body.insecure if body.insecure is not None else bool(row["insecure"])
    secret = body.secret_key if body.secret_key else security.decrypt_secret(row["secret_enc"])

    if (endpoint != row["endpoint"] or access_key != row["access_key"]
            or body.secret_key or bool(insecure) != bool(row["insecure"])):
        try:
            mc.test_connection(endpoint, access_key, secret, insecure)
        except mc.McError as exc:
            raise HTTPException(400, f"Не удалось подключиться с новыми параметрами: {exc}")

    db.x(
        "UPDATE clusters SET name=?, endpoint=?, access_key=?, secret_enc=?, insecure=?,"
        " region=?, updated_at=? WHERE id=?",
        (
            name, endpoint, access_key, security.encrypt_secret(secret),
            1 if insecure else 0,
            body.region.strip() if body.region is not None else row["region"],
            db.now(), cluster_id,
        ),
    )
    mc.refresh_config()
    db.audit(user["username"], "update_cluster", "cluster", cluster_id, name,
             client_ip(request))
    collector.trigger()
    return cluster_public(get_cluster(cluster_id))


def _groups_for_cluster(cluster_id: int) -> list:
    groups = db.q("SELECT * FROM scheme_groups")
    out = []
    for group in groups:
        if group["source_cluster_id"] == cluster_id or group["target_cluster_id"] == cluster_id:
            out.append(group)
            continue
        if group["type"] == "site":
            site_ids = parse_json(group["sites_json"], [])
            if cluster_id in site_ids:
                out.append(group)
    return out


def _remove_cluster_ui(cluster_id: int) -> list:
    """Remove a cluster connection and its schemes from the UI/database only."""
    groups = _groups_for_cluster(cluster_id)
    for group in groups:
        db.x("DELETE FROM scheme_rules WHERE group_id=?", (group["id"],))
        db.x("DELETE FROM group_samples WHERE group_id=?", (group["id"],))
        db.x("DELETE FROM scheme_groups WHERE id=?", (group["id"],))
    db.x("DELETE FROM buckets WHERE cluster_id=?", (cluster_id,))
    db.x("DELETE FROM cluster_samples WHERE cluster_id=?", (cluster_id,))
    db.x("DELETE FROM cluster_discovery WHERE cluster_id=?", (cluster_id,))
    db.x("DELETE FROM clusters WHERE id=?", (cluster_id,))
    return groups


@app.delete("/api/clusters/{cluster_id}")
def delete_cluster(cluster_id: int, request: Request, user: dict = Depends(admin_dep)):
    row = get_cluster(cluster_id)
    groups = _remove_cluster_ui(cluster_id)
    mc.refresh_config()
    db.audit(user["username"], "delete_cluster", "cluster", cluster_id, row["name"],
             client_ip(request))
    collector.trigger()
    return {"ok": True, "removed_groups": len(groups)}


@app.post("/api/clusters/{cluster_id}/test")
def test_cluster(cluster_id: int, user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    try:
        info = mc.test_connection(
            row["endpoint"], row["access_key"],
            security.decrypt_secret(row["secret_enc"]), bool(row["insecure"]),
        )
    except mc.McError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "info": info}


@app.post("/api/clusters/{cluster_id}/load/refresh")
async def refresh_cluster_load(cluster_id: int, request: Request,
                               user: dict = Depends(operator_dep)):
    get_cluster(cluster_id)
    load = await collector.refresh_load_now(cluster_id)
    if load is None:
        raise HTTPException(404, "Кластер не найден")
    db.audit(user["username"], "cluster_load_refresh", "cluster", cluster_id,
             "load refresh", client_ip(request))
    return {"ok": True, "load": load}


@app.get("/api/clusters/{cluster_id}/overview")
def cluster_overview(cluster_id: int, user: dict = Depends(security.current_user)):
    row = get_cluster(cluster_id)
    out = cluster_public(row, include_buckets=True)
    out["schemes"] = [group_public(group) for group in _groups_for_cluster(cluster_id)]
    return out


@app.get("/api/clusters/{cluster_id}/history")
def cluster_history(cluster_id: int, range: str = "24h",
                    user: dict = Depends(security.current_user)):
    get_cluster(cluster_id)
    latest = db.q1(
        "SELECT MAX(ts) AS ts FROM cluster_samples WHERE cluster_id=?",
        (cluster_id,),
    )
    if not latest or not latest["ts"]:
        return {"range": range, "points": []}
    rows = db.q(
        "SELECT ts, used_bytes, free_bytes, total_bytes, objects, versions, buckets,"
        " nodes_online, nodes_total, drives_online, drives_total"
        " FROM cluster_samples WHERE cluster_id=? AND ts>=? ORDER BY ts",
        (cluster_id, cutoff_iso_from(latest["ts"], range)),
    )
    return {"range": range, "points": downsample(rows, keys=["used_bytes"])}


class BucketBody(BaseModel):
    name: str


SCANNER_SPEEDS = ("slowest", "slow", "default", "fast", "fastest")


class HealStartBody(BaseModel):
    bucket: str
    prefix: str = ""
    dry_run: bool = False
    scan: str = "normal"
    remove: bool = False


class ScannerSpeedBody(BaseModel):
    speed: str


class ReplicationWorkersBody(BaseModel):
    max_workers: int = Field(ge=1, le=500)
    max_lrg_workers: Optional[int] = Field(default=None, ge=1, le=10)


@app.post("/api/clusters/{cluster_id}/scanner/refresh")
async def refresh_cluster_scanner(cluster_id: int, request: Request,
                                  user: dict = Depends(operator_dep)):
    get_cluster(cluster_id)
    scanner = await collector.refresh_scanner_now(cluster_id)
    if scanner is None:
        raise HTTPException(404, "Кластер не найден")
    db.audit(user["username"], "scanner_refresh", "cluster", cluster_id,
             "scanner refresh", client_ip(request))
    return {"ok": True, "scanner": scanner}


@app.post("/api/clusters/{cluster_id}/heal/refresh")
async def refresh_cluster_heal(cluster_id: int, request: Request,
                               user: dict = Depends(operator_dep)):
    get_cluster(cluster_id)
    info = await heal.refresh_heal_now(cluster_id)
    if info is None:
        raise HTTPException(404, "Кластер не найден")
    db.audit(user["username"], "heal_refresh", "cluster", cluster_id,
             "heal refresh", client_ip(request))
    return {"ok": True, "heal": info}


@app.post("/api/clusters/{cluster_id}/heal")
async def start_cluster_heal(cluster_id: int, body: HealStartBody,
                             request: Request, user: dict = Depends(admin_dep)):
    cluster = get_cluster(cluster_id)
    if cluster["status"] != "online":
        raise HTTPException(400, "Кластер offline")
    bucket = _validate_bucket_name(body.bucket)
    found = db.q1(
        "SELECT name FROM buckets WHERE cluster_id=? AND name=?",
        (cluster_id, bucket),
    )
    if not found:
        raise HTTPException(400, "Бакет не найден")
    prefix = _batch_text(body.prefix or "", 1024, "prefix").lstrip("/")
    scan = (body.scan or "normal").strip().lower()
    if scan not in ("normal", "deep"):
        raise HTTPException(400, "Недопустимая глубина сканирования")
    try:
        task = await heal.start_heal(
            cluster, bucket, prefix, bool(body.dry_run), user["username"],
            scan=scan, remove=bool(body.remove),
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    detail = f"{bucket}"
    if prefix:
        detail += f" prefix={prefix}"
    if body.dry_run:
        detail += " dry-run"
    if scan != "normal":
        detail += f" scan={scan}"
    if body.remove:
        detail += " remove"
    db.audit(user["username"], "heal_start", "cluster", cluster_id,
             detail, client_ip(request))
    return {"ok": True, "task": task}


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/usage/refresh")
async def refresh_bucket_usage(cluster_id: int, bucket: str, request: Request,
                               user: dict = Depends(operator_dep)):
    get_cluster(cluster_id)
    bucket_name = _validate_bucket_name(bucket)
    found = db.q1(
        "SELECT name FROM buckets WHERE cluster_id=? AND name=?",
        (cluster_id, bucket_name),
    )
    if not found:
        raise HTTPException(404, "Бакет не найден")
    refreshed = await collector.refresh_bucket_stats_now(
        cluster_id, bucket_name, freeze=True
    )
    if not refreshed:
        raise HTTPException(502, "Не удалось обновить usage бакета")
    row = db.q1(
        "SELECT name, size_bytes, objects, versions, versioning, rules_count,"
        " updated_at, usage_changed_at FROM buckets"
        " WHERE cluster_id=? AND name=?",
        (cluster_id, bucket_name),
    )
    db.audit(user["username"], "bucket_usage_refresh", "bucket", cluster_id,
             bucket_name, client_ip(request))
    return {
        "ok": True,
        "bucket": {
            "name": row["name"],
            "size_bytes": row["size_bytes"],
            "objects": row["objects"],
            "versions": row["versions"],
            "versioning": row["versioning"],
            "rules_count": row["rules_count"],
            "updated_at": row["updated_at"],
            "usage_changed_at": row["usage_changed_at"] or row["updated_at"],
        },
    }


@app.post("/api/clusters/{cluster_id}/scanner-speed")
def set_scanner_speed(cluster_id: int, body: ScannerSpeedBody, request: Request,
                      user: dict = Depends(admin_dep)):
    row = get_cluster(cluster_id)
    speed = (body.speed or "").strip().lower()
    if speed not in SCANNER_SPEEDS:
        raise HTTPException(400, "Недопустимая скорость сканера")
    result = mc.run(
        ["admin", "config", "set", row["alias"], "scanner", f"speed={speed}"],
        insecure=bool(row["insecure"]),
        timeout=30,
    )
    if not result.ok:
        raise HTTPException(400, result.error_message())
    collector.update_snapshot_field(
        cluster_id, "scanner",
        {"speed": speed, "updated_at": db.now(), "error": ""},
        merge=True,
    )
    collector.invalidate_scanner(cluster_id)
    collector.trigger()
    db.audit(user["username"], "scanner_speed", "cluster", cluster_id,
             f"speed={speed}", client_ip(request))
    return {"ok": True, "speed": speed}


@app.post("/api/clusters/{cluster_id}/replication-workers")
def set_replication_workers(cluster_id: int, body: ReplicationWorkersBody, request: Request,
                            user: dict = Depends(admin_dep)):
    row = get_cluster(cluster_id)
    value = int(body.max_workers)
    lrg_value = int(body.max_lrg_workers) if body.max_lrg_workers is not None else None
    args = [
        "admin", "config", "set", row["alias"], "api",
        f"replication_max_workers={value}",
    ]
    if lrg_value is not None:
        args.append(f"replication_max_lrg_workers={lrg_value}")
    result = mc.run(
        args,
        insecure=bool(row["insecure"]),
        timeout=30,
    )
    if not result.ok:
        fail(result, "Не удалось изменить параметры воркеров репликации: ")
    update = {
        "max_workers": value,
        "updated_at": db.now(),
        "error": "",
    }
    if lrg_value is not None:
        update["max_lrg_workers"] = lrg_value
    snapshot = collector.update_snapshot_field(
        cluster_id, "replication", update, merge=True
    )
    replication = snapshot.get("replication") or {}
    collector.trigger()
    detail = f"replication_max_workers={value}"
    if lrg_value is not None:
        detail += f", replication_max_lrg_workers={lrg_value}"
    db.audit(user["username"], "replication_workers", "cluster", cluster_id,
             detail, client_ip(request))
    return {
        "ok": True,
        "max_workers": value,
        "max_lrg_workers": replication.get("max_lrg_workers"),
    }


def _site_peer_cluster_ids(cluster_id: int) -> list[int]:
    cluster_id = int(cluster_id)
    ids = [cluster_id]
    statuses = {
        int(row["id"]): row["status"]
        for row in db.q("SELECT id, status FROM clusters")
    }
    for group in db.q(
        "SELECT sites_json FROM scheme_groups WHERE type='site' AND enabled=1"
    ):
        members = []
        for value in parse_json(group["sites_json"], []):
            try:
                members.append(int(value))
            except (TypeError, ValueError):
                continue
        if cluster_id not in members:
            continue
        for member in members:
            if member in ids or statuses.get(member) == "offline":
                continue
            ids.append(member)
    return ids


async def _refresh_buckets_with_peers(cluster_id: int, trust_empty: bool = False) -> bool:
    refreshed = False
    for cid in _site_peer_cluster_ids(cluster_id):
        try:
            ok = await collector.sync_bucket_list_now(cid, trust_empty=trust_empty)
            if cid == int(cluster_id):
                refreshed = ok
        except Exception:  # noqa: BLE001 - one peer failure must not block others
            log.exception("bucket refresh failed for cluster %s", cid)
    return refreshed


async def _refresh_bucket_stats_with_peers(cluster_id: int, bucket: str) -> None:
    for cid in _site_peer_cluster_ids(cluster_id):
        try:
            await collector.refresh_bucket_stats_now(cid, bucket)
        except Exception:  # noqa: BLE001 - one peer failure must not block others
            log.exception("bucket stats refresh failed for cluster %s", cid)


@app.post("/api/clusters/{cluster_id}/buckets")
async def create_bucket(cluster_id: int, body: BucketBody, request: Request,
                        user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    name = _validate_bucket_name(body.name)
    result = mc.run(["mb", f"{row['alias']}/{name}"], insecure=bool(row["insecure"]), timeout=25)
    if not result.ok:
        fail(result)
    refreshed = False
    try:
        refreshed = await _refresh_buckets_with_peers(cluster_id)
    except Exception:  # noqa: BLE001 - bucket already created, refresh is best effort
        log.exception("bucket list refresh failed for cluster %s", cluster_id)
    db.audit(user["username"], "create_bucket", "bucket", f"{row['name']}/{name}", "",
             client_ip(request))
    collector.trigger()
    return {"ok": True, "refreshed": refreshed}


class BucketDeleteBody(BaseModel):
    buckets: list[str]
    force: bool = True


@app.post("/api/clusters/{cluster_id}/buckets/delete")
async def delete_buckets(cluster_id: int, body: BucketDeleteBody, request: Request,
                         user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    names = []
    for raw_name in body.buckets:
        name = _validate_bucket_name(raw_name)
        if name not in names:
            names.append(name)
    if not names:
        raise HTTPException(400, "Не выбраны бакеты для удаления")
    deleted = []
    errors = []
    for name in names:
        args = ["rb"]
        if body.force:
            args.append("--force")
        args.append(f"{row['alias']}/{name}")
        result = await mc.run_async(
            args,
            insecure=bool(row["insecure"]),
            timeout=600,
        )
        if result.ok:
            deleted.append(name)
            db.x(
                "DELETE FROM buckets WHERE cluster_id=? AND name=?",
                (cluster_id, name),
            )
            db.audit(
                user["username"], "delete_bucket", "bucket",
                f"{row['name']}/{name}",
                "force=true" if body.force else "empty only",
                client_ip(request),
            )
        else:
            errors.append({"bucket": name, "message": result.error_message()[:500]})
    try:
        await _refresh_buckets_with_peers(cluster_id, trust_empty=True)
    except Exception:  # noqa: BLE001 - deletion result is already known
        log.exception("bucket list refresh failed after delete for cluster %s", cluster_id)
    collector.trigger()
    return {"ok": not errors, "deleted": deleted, "errors": errors}


@app.get("/api/clusters/{cluster_id}/buckets/{bucket}/browse")
async def browse_bucket(cluster_id: int, bucket: str, prefix: str = "",
                        user: dict = Depends(security.current_user)):
    row = get_cluster(cluster_id)
    name = _validate_bucket_name(bucket)
    current = _normalize_object_prefix(prefix)
    target = f"{row['alias']}/{name}/{current}"
    result = await mc.run_async(
        ["ls", target],
        insecure=bool(row["insecure"]),
        timeout=60,
    )
    if not result.ok:
        fail(result, "Не удалось получить список файлов: ")
    items = mc.parse_browse_entries(result.lines, bucket=name, prefix=current)
    stats = db.q1(
        "SELECT size_bytes, objects, versions, versioning, delete_markers"
        " FROM buckets WHERE cluster_id=? AND name=?",
        (cluster_id, name),
    ) or {}
    return {
        "ok": True,
        "cluster_id": cluster_id,
        "bucket": name,
        "prefix": current,
        "items": items,
        "bucket_stats": {
            "size_bytes": int(stats.get("size_bytes") or 0),
            "objects": int(stats.get("objects") or 0),
            "versions": int(stats.get("versions") or 0),
            "delete_markers": int(stats.get("delete_markers") or 0),
            "versioning": stats.get("versioning") or "",
        },
    }


class FolderCreateBody(BaseModel):
    prefix: str = ""
    name: str


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/folders")
async def create_folder(cluster_id: int, bucket: str, body: FolderCreateBody, request: Request,
                        user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    bucket_name = _validate_bucket_name(bucket)
    current = _normalize_object_prefix(body.prefix)
    folder = _clean_folder_path(body.name)
    path = f"{current}{folder}"
    if len(path) > 2048:
        raise HTTPException(400, "Слишком длинный путь")
    result = mc.run(
        ["mb", f"{row['alias']}/{bucket_name}/{path}"],
        insecure=bool(row["insecure"]),
        timeout=60,
    )
    if not result.ok:
        fail(result, "Не удалось создать папку: ")
    try:
        await _refresh_bucket_stats_with_peers(cluster_id, bucket_name)
    except Exception:  # noqa: BLE001 - folder already created, refresh is best effort
        log.exception("bucket stats refresh failed after folder create for cluster %s", cluster_id)
    collector.trigger()
    db.audit(
        user["username"], "create_folder", "folder",
        f"{row['name']}/{bucket_name}/{path}", "", client_ip(request),
    )
    return {"ok": True, "path": path}


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/upload")
async def upload_object(cluster_id: int, bucket: str, request: Request,
                        prefix: str = "", filename: str = "",
                        user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    bucket_name = _validate_bucket_name(bucket)
    current = _normalize_object_prefix(prefix)
    name = _clean_upload_name(filename)
    key = f"{current}{name}"
    if len(key) > 2048:
        raise HTTPException(400, "Слишком длинный путь")
    fd, tmp_path = tempfile.mkstemp(prefix="mss-upload-")
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            async for chunk in request.stream():
                if chunk:
                    out.write(chunk)
                    size += len(chunk)
        result = await mc.run_async(
            ["cp", tmp_path, f"{row['alias']}/{bucket_name}/{key}"],
            insecure=bool(row["insecure"]),
            timeout=3600,
        )
        if not result.ok:
            fail(result, "Не удалось загрузить файл: ")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    try:
        await _refresh_bucket_stats_with_peers(cluster_id, bucket_name)
    except Exception:  # noqa: BLE001 - file already uploaded, refresh is best effort
        log.exception("bucket stats refresh failed after upload for cluster %s", cluster_id)
    collector.trigger()
    db.audit(
        user["username"], "upload_object", "object",
        f"{row['name']}/{bucket_name}/{key}", f"size={size}", client_ip(request),
    )
    return {"ok": True, "path": key, "size": size}


class ObjectDeleteBody(BaseModel):
    paths: list[str]


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/objects/delete")
async def delete_objects(cluster_id: int, bucket: str, body: ObjectDeleteBody, request: Request,
                         user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    bucket_name = _validate_bucket_name(bucket)
    paths = []
    for raw_path in body.paths:
        path = _normalize_object_path(raw_path)
        if path not in paths:
            paths.append(path)
    if not paths:
        raise HTTPException(400, "Не выбраны файлы или папки для удаления")
    deleted = []
    errors = []
    for path in paths:
        args = ["rm"]
        if path.endswith("/"):
            args.extend(["--recursive", "--force"])
        else:
            args.append("--force")
        args.extend(["--versions", f"{row['alias']}/{bucket_name}/{path}"])
        result = await mc.run_async(
            args,
            insecure=bool(row["insecure"]),
            timeout=600,
        )
        if result.ok:
            deleted.append(path)
            db.audit(
                user["username"], "delete_object", "object",
                f"{row['name']}/{bucket_name}/{path}", "", client_ip(request),
            )
        else:
            errors.append({"path": path, "message": result.error_message()[:500]})
    try:
        await _refresh_bucket_stats_with_peers(cluster_id, bucket_name)
    except Exception:  # noqa: BLE001 - deletion result is already known
        log.exception("bucket stats refresh failed after object delete for cluster %s", cluster_id)
    collector.trigger()
    return {"ok": not errors, "deleted": deleted, "errors": errors}


@app.get("/api/clusters/{cluster_id}/buckets/{bucket}/download")
async def download_object(cluster_id: int, bucket: str, path: str = "",
                          user: dict = Depends(security.current_user)):
    row = get_cluster(cluster_id)
    bucket_name = _validate_bucket_name(bucket)
    key = (path or "").replace("\\", "/").lstrip("/")
    if not key or key.endswith("/") or len(key) > 2048:
        raise HTTPException(400, "Некорректный путь объекта")
    name = key.rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32).strip() or "download"
    if name in (".", ".."):
        name = "download"
    tmpdir = tempfile.mkdtemp(prefix="mss-download-")
    local_path = os.path.join(tmpdir, "object.bin")
    result = await mc.run_async(
        ["cp", f"{row['alias']}/{bucket_name}/{key}", local_path],
        insecure=bool(row["insecure"]),
        timeout=3600,
    )
    if not result.ok:
        shutil.rmtree(tmpdir, ignore_errors=True)
        fail(result, "Не удалось скачать файл: ")
    return FileResponse(
        local_path,
        media_type="application/octet-stream",
        filename=name,
        background=BackgroundTask(shutil.rmtree, tmpdir, ignore_errors=True),
    )


class VersioningBody(BaseModel):
    enabled: bool = True


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/versioning")
def set_versioning(cluster_id: int, bucket: str, body: VersioningBody, request: Request,
                   user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    action = "enable" if body.enabled else "suspend"
    result = mc.run(
        ["version", action, f"{row['alias']}/{bucket}"],
        insecure=bool(row["insecure"]),
        timeout=25,
    )
    if not result.ok:
        fail(result)
    db.audit(
        user["username"],
        "versioning_enable" if body.enabled else "versioning_suspend",
        "bucket",
        f"{row['name']}/{bucket}",
        "",
        client_ip(request),
    )
    collector.trigger()
    return {"ok": True}


class LifecycleRuleBody(BaseModel):
    expire_days: Optional[int] = None
    noncurrent_expire_days: Optional[int] = None
    prefix: str = ""
    tags: str = ""
    expire_delete_marker: bool = False
    expire_all_versions: bool = False


def _lifecycle_tags(filter_obj: dict) -> str:
    parts = []
    tag = filter_obj.get("Tag")
    if isinstance(tag, dict):
        parts.append(tag)
    and_filter = filter_obj.get("And") or {}
    tags = and_filter.get("Tags") or and_filter.get("Tag") or []
    if isinstance(tags, dict):
        tags = [tags]
    for item in tags:
        if isinstance(item, dict):
            parts.append(item)
    out = []
    for item in parts:
        key = item.get("Key") or ""
        value = item.get("Value") or ""
        if key:
            out.append(f"{key}={value}")
    return "&".join(out)


def _normalize_lifecycle_rules(data: dict) -> list:
    rules = ((data.get("config") or {}).get("Rules") or [])
    out = []
    for rule in rules:
        expiration = rule.get("Expiration") or {}
        noncurrent = rule.get("NoncurrentVersionExpiration") or {}
        filter_obj = rule.get("Filter") or {}
        prefix = filter_obj.get("Prefix") or ((filter_obj.get("And") or {}).get("Prefix")) or ""
        out.append(
            {
                "id": rule.get("ID") or "",
                "status": rule.get("Status") or "",
                "prefix": prefix,
                "tags": _lifecycle_tags(filter_obj),
                "expire_days": expiration.get("Days"),
                "noncurrent_expire_days": noncurrent.get("NoncurrentDays"),
                "newer_noncurrent": noncurrent.get("NewerNoncurrentVersions") or 0,
                "expire_delete_marker": bool(expiration.get("ExpiredObjectDeleteMarker")),
                "expire_all_versions": bool(
                    expiration.get("ExpiredObjectAllVersions")
                    or expiration.get("ExpireAllObjectVersions")
                ),
            }
        )
    return out


@app.get("/api/clusters/{cluster_id}/buckets/{bucket}/lifecycle")
def get_lifecycle(cluster_id: int, bucket: str,
                  user: dict = Depends(security.current_user)):
    row = get_cluster(cluster_id)
    result = mc.run(
        ["ilm", "rule", "ls", f"{row['alias']}/{bucket}"],
        insecure=bool(row["insecure"]),
        timeout=25,
    )
    if not result.ok:
        message = result.error_message().lower()
        if ("does not exist" in message or "no such lifecycle" in message
                or "noSuchLifecycle".lower() in message):
            return {"rules": []}
        fail(result, "Не удалось получить lifecycle: ")
    return {"rules": _normalize_lifecycle_rules(result.data())}


@app.post("/api/clusters/{cluster_id}/buckets/{bucket}/lifecycle")
def add_lifecycle(cluster_id: int, bucket: str, body: LifecycleRuleBody,
                  request: Request, user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    if body.expire_days is not None and body.expire_days <= 0:
        raise HTTPException(400, "Срок expiry должен быть положительным")
    if body.noncurrent_expire_days is not None and body.noncurrent_expire_days <= 0:
        raise HTTPException(400, "Срок noncurrent expiry должен быть положительным")
    if not any((body.expire_days, body.noncurrent_expire_days,
                body.expire_delete_marker, body.expire_all_versions)):
        raise HTTPException(400, "Укажите хотя бы одно действие lifecycle")
    tags = (body.tags or "").strip()
    if tags:
        _parse_tags(tags)
    prefix = (body.prefix or "").strip()
    args = ["ilm", "add"]
    if prefix:
        args += ["--prefix", prefix]
    if tags:
        args += ["--tags", tags]
    if body.expire_days:
        args += ["--expire-days", str(body.expire_days)]
    if body.noncurrent_expire_days:
        args += ["--noncurrent-expire-days", str(body.noncurrent_expire_days)]
    if body.expire_delete_marker:
        args.append("--expire-delete-marker")
    if body.expire_all_versions:
        args.append("--expire-all-object-versions")
    args.append(f"{row['alias']}/{bucket}")
    result = mc.run(args, insecure=bool(row["insecure"]), timeout=30)
    if not result.ok:
        fail(result, "Не удалось добавить lifecycle-правило: ")
    db.audit(
        user["username"], "lifecycle_add", "bucket", f"{row['name']}/{bucket}",
        f"expire={body.expire_days or '—'} noncurrent={body.noncurrent_expire_days or '—'} "
        f"prefix={prefix or '—'} tags={tags or '—'}",
        client_ip(request),
    )
    collector.trigger()
    return {"ok": True}


@app.delete("/api/clusters/{cluster_id}/buckets/{bucket}/lifecycle/{rule_id}")
def delete_lifecycle(cluster_id: int, bucket: str, rule_id: str,
                     request: Request, user: dict = Depends(operator_dep)):
    row = get_cluster(cluster_id)
    result = mc.run(
        ["ilm", "rm", "--id", rule_id, f"{row['alias']}/{bucket}"],
        insecure=bool(row["insecure"]),
        timeout=25,
    )
    if not result.ok:
        fail(result, "Не удалось удалить lifecycle-правило: ")
    db.audit(user["username"], "lifecycle_delete", "bucket",
             f"{row['name']}/{bucket}", rule_id, client_ip(request))
    collector.trigger()
    return {"ok": True}


# ------------------------------------------------------------------ replication helpers

def _list_rules(cluster: dict, bucket: str) -> list:
    result = mc.run(
        ["replicate", "export", f"{cluster['alias']}/{bucket}"],
        insecure=bool(cluster["insecure"]),
        timeout=25,
    )
    if not result.ok:
        return []
    return mc.parse_replicate_export(result.data())


def _remove_rules_batch(owner: dict, bucket: str, rule_ids) -> mc.McResult:
    """Remove several rules of one bucket.

    MinIO refuses to remove a single rule if another rule shares its remote
    target ARN, so we either remove the whole config (when all rules belong to
    us) or rewrite the replication config without our rules.
    """
    ids_to_remove = {rule_id for rule_id in rule_ids if rule_id}
    if not ids_to_remove:
        return mc.McResult(0)
    alias = owner["alias"]
    insecure = bool(owner["insecure"])
    export = mc.run(["replicate", "export", f"{alias}/{bucket}"],
                    insecure=insecure, timeout=25)
    if not export.ok:
        if "not set" in export.error_message().lower():
            return mc.McResult(0)
        return export
    config_data = export.data().get("config") or {}
    current = config_data.get("Rules") or []
    current_ids = {rule.get("ID") for rule in current if rule.get("ID")}
    ours = ids_to_remove & current_ids
    if not ours:
        return mc.McResult(0)
    if len(ours) == len(current_ids):
        return mc.run(
            ["replicate", "remove", f"{alias}/{bucket}", "--all", "--force"],
            insecure=insecure,
            timeout=30,
        )
    config_data["Rules"] = [rule for rule in current if rule.get("ID") not in ours]
    imported = mc.run(
        ["replicate", "import", f"{alias}/{bucket}"],
        insecure=insecure,
        timeout=25,
        input_text=json.dumps(config_data),
    )
    if not imported.ok:
        return imported
    verify = mc.run(["replicate", "export", f"{alias}/{bucket}"],
                    insecure=insecure, timeout=25)
    if verify.ok:
        remaining = {rule["id"] for rule in mc.parse_replicate_export(verify.data())}
        if ours & remaining:
            return mc.McResult(1, "", "MinIO не удалил правила", [])
    return imported


def _find_rule(owner: dict, bucket: str, target_bucket: str, priority: int):
    for rule in _list_rules(owner, bucket):
        if rule["priority"] != positive(priority):
            continue
        if rule["arn"].endswith(f":{target_bucket}"):
            return rule
    for rule in _list_rules(owner, bucket):
        if rule["priority"] == positive(priority):
            return rule
    return None


def positive(value) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return 1


def _apply_prefix(owner: dict, bucket: str, rule_id: str, prefix: str) -> None:
    if not prefix or not rule_id:
        return
    alias = owner["alias"]
    insecure = bool(owner["insecure"])
    export = mc.run(["replicate", "export", f"{alias}/{bucket}"], insecure=insecure, timeout=25)
    if not export.ok:
        raise mc.McError(export.error_message())
    config_data = (export.data().get("config") or {})
    target_rule = None
    for rule in config_data.get("Rules") or []:
        if rule.get("ID") == rule_id:
            target_rule = rule
            break
    if target_rule is None:
        raise mc.McError("правило не найдено в конфигурации бакета")
    tags = mc._filter_tags(target_rule)
    if tags:
        target_rule["Filter"] = {
            "And": {"Prefix": prefix, "Tag": tags},
            "Tag": {},
            "Prefix": "",
        }
    else:
        target_rule["Filter"] = {"Prefix": prefix, "And": {}, "Tag": {}}
    imported = mc.run(
        ["replicate", "import", f"{alias}/{bucket}"],
        insecure=insecure,
        timeout=25,
        input_text=json.dumps(config_data),
    )
    if not imported.ok:
        raise mc.McError(imported.error_message())
    verify = mc.run(["replicate", "export", f"{alias}/{bucket}"],
                    insecure=insecure, timeout=25)
    if verify.ok:
        for rule in mc.parse_replicate_export(verify.data()):
            if rule["id"] == rule_id and rule["prefix"] != prefix:
                raise mc.McError("MinIO не сохранил префикс правила")


def _replicate_add(owner: dict, target: dict, bucket: str, target_bucket: str,
                   priority: int, template) -> mc.McResult:
    args = [
        "replicate", "add", f"{owner['alias']}/{bucket}",
        "--remote-bucket", f"{target['alias']}/{target_bucket}",
        "--priority", str(priority),
        "--replicate", ",".join(template.flags),
    ]
    if template.tags:
        args += ["--tags", template.tags]
    if template.storage_class:
        args += ["--storage-class", template.storage_class]
    if template.bandwidth:
        args += ["--bandwidth", template.bandwidth]
    if template.sync:
        args += ["--sync"]
    return mc.run(
        args,
        insecure=bool(owner["insecure"] or target["insecure"]),
        timeout=45,
    )


def _parse_tags(tags: str) -> list:
    out = []
    for pair in (tags or "").split("&"):
        pair = pair.strip()
        if not pair:
            continue
        if "=" not in pair:
            raise HTTPException(400, "Теги должны быть в формате key=value&key2=value2")
        key, value = pair.split("=", 1)
        if not key or not value:
            raise HTTPException(400, "Теги должны быть в формате key=value")
        out.append({"Key": key, "Value": value})
    return out


def _normalized_tags(tags: str) -> str:
    return "&".join(sorted(pair.strip() for pair in (tags or "").split("&") if pair.strip()))


def _apply_rule_config(owner: dict, bucket: str, rule_id: str, prefix: str,
                       tags: str, storage_class: str) -> None:
    alias = owner["alias"]
    insecure = bool(owner["insecure"])
    export = mc.run(["replicate", "export", f"{alias}/{bucket}"],
                    insecure=insecure, timeout=25)
    if not export.ok:
        raise mc.McError(export.error_message())
    config_data = export.data().get("config") or {}
    target_rule = None
    for rule in config_data.get("Rules") or []:
        if rule.get("ID") == rule_id:
            target_rule = rule
            break
    if target_rule is None:
        raise mc.McError("правило не найдено в конфигурации бакета")
    tags_list = _parse_tags(tags)
    if prefix and tags_list:
        filter_value = {"And": {"Prefix": prefix, "Tag": tags_list}, "Tag": {}, "Prefix": ""}
    elif prefix:
        filter_value = {"Prefix": prefix, "And": {}, "Tag": {}}
    elif tags_list:
        if len(tags_list) == 1:
            filter_value = {"And": {}, "Tag": tags_list[0], "Prefix": ""}
        else:
            filter_value = {"And": {"Tag": tags_list}, "Tag": {}, "Prefix": ""}
    else:
        filter_value = {"And": {}, "Tag": {}, "Prefix": ""}
    target_rule["Filter"] = filter_value
    destination = target_rule.setdefault("Destination", {})
    destination["StorageClass"] = storage_class or ""
    target_rule.pop("StorageClass", None)
    imported = mc.run(
        ["replicate", "import", f"{alias}/{bucket}"],
        insecure=insecure,
        timeout=25,
        input_text=json.dumps(config_data),
    )
    if not imported.ok:
        raise mc.McError(imported.error_message())
    verify = mc.run(["replicate", "export", f"{alias}/{bucket}"],
                    insecure=insecure, timeout=25)
    if verify.ok:
        for rule in mc.parse_replicate_export(verify.data()):
            if rule["id"] != rule_id:
                continue
            if rule["prefix"] != (prefix or ""):
                raise mc.McError("MinIO не сохранил префикс правила")
            if _normalized_tags(rule["tags"]) != _normalized_tags(tags):
                raise mc.McError("MinIO не сохранил теги правила")
            if storage_class and rule["storage_class"] != storage_class:
                raise mc.McError("MinIO не сохранил storage class")


def _precheck_bucket(source: dict, target: dict, bucket: str) -> dict:
    result = {"source": {}, "target": {}, "ok": True, "messages": []}
    labels = {"source": "источнике", "target": "приёмнике"}
    for key, cluster in (("source", source), ("target", target)):
        res = mc.run(
            ["stat", f"{cluster['alias']}/{bucket}"],
            insecure=bool(cluster["insecure"]),
            timeout=25,
        )
        if res.ok:
            stat = mc.parse_stat(res.data())
            result[key] = {
                "exists": True,
                "versioning": stat["versioning"],
                "rules_count": stat["rules_count"],
            }
            if stat["versioning"] != "Enabled":
                result["ok"] = False
                result["messages"].append(f"На {labels[key]} не включено версионирование")
        else:
            result[key] = {"exists": False, "error": res.error_message()}
            result["ok"] = False
            result["messages"].append(f"Бакет {bucket} не найден на {labels[key]}")
    return result


# ------------------------------------------------------------------ schemes

class RuleTemplateBody(BaseModel):
    flags: list[str] = Field(
        default_factory=lambda: ["delete", "delete-marker", "existing-objects"]
    )
    prefix: str = ""
    tags: str = ""
    storage_class: str = ""
    bandwidth: str = ""
    sync: bool = False
    priority: Optional[int] = None


class SchemeBody(BaseModel):
    type: str = "bucket"
    name: str = ""
    source_id: Optional[int] = None
    target_id: Optional[int] = None
    bucket: Optional[str] = None
    buckets: list[str] = Field(default_factory=list)
    target_bucket: str = ""
    direction: str = "one_way"
    rules: list[RuleTemplateBody] = Field(default_factory=list)
    cluster_ids: list[int] = Field(default_factory=list)
    replicate_ilm_expiry: bool = False


class SchemeActionBody(BaseModel):
    action: str


class BatchStartBody(BaseModel):
    rule_id: int
    prefix: str = ""
    older_than: str = ""
    newer_than: str = ""
    created_after: str = ""
    created_before: str = ""
    retry_attempts: int = Field(default=10, ge=0, le=100)
    retry_delay: str = "500ms"
    snowball_disable: bool = False
    snowball_batch: int = Field(default=100, ge=1, le=100000)
    snowball_inmemory: bool = True
    snowball_compress: bool = False
    snowball_smaller_than: str = "256KiB"
    snowball_skip_errs: bool = False


class BatchCancelBody(BaseModel):
    job_id: str
    cluster_id: int


class GlobalBatchStartBody(BaseModel):
    source_cluster_id: int
    target_cluster_id: int
    bucket: str
    target_bucket: str = ""
    prefix: str = ""
    older_than: str = ""
    newer_than: str = ""
    created_after: str = ""
    created_before: str = ""
    retry_attempts: int = Field(default=10, ge=1, le=100)
    retry_delay: str = "500ms"
    snowball_disable: bool = False
    snowball_batch: int = Field(default=100, ge=1, le=100000)
    snowball_inmemory: bool = True
    snowball_compress: bool = False
    snowball_smaller_than: str = "256KiB"
    snowball_skip_errs: bool = False


class RulePatchBody(BaseModel):
    flags: Optional[list[str]] = None
    prefix: Optional[str] = None
    tags: Optional[str] = None
    storage_class: Optional[str] = None
    bandwidth: Optional[str] = None
    sync: Optional[bool] = None
    priority: Optional[int] = None
    enabled: Optional[bool] = None


class PrecheckBatchBody(BaseModel):
    source_id: int
    target_id: int
    buckets: list[str]


@app.get("/api/discovery")
def discovery_report(user: dict = Depends(operator_dep)):
    return {"clusters": collector.reports()}


@app.post("/api/discovery/scan")
async def discovery_scan(request: Request, user: dict = Depends(operator_dep)):
    reports = await collector.scan_now()
    db.audit(user["username"], "discovery_scan", "cluster", "", "", client_ip(request))
    return {"clusters": reports, "scanned_at": db.now()}


@app.get("/api/schemes")
def list_schemes(user: dict = Depends(security.current_user)):
    settings = db.get_settings()
    return [group_public(row, settings)
            for row in db.q("SELECT * FROM scheme_groups ORDER BY id")]


@app.post("/api/schemes/precheck-batch")
def precheck_batch(body: PrecheckBatchBody, user: dict = Depends(operator_dep)):
    source = get_cluster(body.source_id)
    target = get_cluster(body.target_id)
    if body.source_id == body.target_id:
        raise HTTPException(400, "Источник и приёмник совпадают")
    names = []
    for name in body.buckets:
        name = (name or "").strip()
        if name and name not in names:
            names.append(name)
    if not names:
        raise HTTPException(400, "Список бакетов пуст")
    return {"buckets": {name: _precheck_bucket(source, target, name) for name in names}}


@app.get("/api/schemes/precheck")
def scheme_precheck(source_id: int, target_id: int, bucket: str,
                    user: dict = Depends(operator_dep)):
    source = get_cluster(source_id)
    target = get_cluster(target_id)
    return _precheck_bucket(source, target, bucket)


def _next_priority(owner: dict, bucket: str) -> int:
    rules = _list_rules(owner, bucket)
    return max([rule["priority"] for rule in rules] or [0]) + 1


def _rollback_created(created: list) -> None:
    grouped = {}
    for _side, owner, bucket, rule_id in created:
        key = (owner["id"], bucket)
        entry = grouped.setdefault(
            key, {"owner": owner, "bucket": bucket, "ids": []}
        )
        entry["ids"].append(rule_id)
    for entry in grouped.values():
        _remove_rules_batch(entry["owner"], entry["bucket"], entry["ids"])


def _create_bucket_group(body: SchemeBody, user: dict, request: Request) -> dict:
    if not body.source_id or not body.target_id:
        raise HTTPException(400, "Укажите источник и приёмник")
    if body.source_id == body.target_id:
        raise HTTPException(400, "Источник и приёмник должны быть разными кластерами")
    if body.direction not in ("one_way", "both"):
        raise HTTPException(400, "Неизвестное направление синхронизации")
    source = get_cluster(body.source_id)
    target = get_cluster(body.target_id)

    names = []
    raw_buckets = list(body.buckets or [])
    if body.bucket:
        raw_buckets.append(body.bucket)
    for name in raw_buckets:
        name = _validate_bucket_name(name)
        if name not in names:
            names.append(name)
    if not names:
        raise HTTPException(400, "Добавьте хотя бы один бакет")

    target_bucket = (body.target_bucket or "").strip()
    if target_bucket:
        _validate_bucket_name(target_bucket)
        if len(names) > 1:
            raise HTTPException(400, "Своё имя целевого бакета — только для одного бакета")
        if body.direction == "both":
            raise HTTPException(400, "Своё имя целевого бакета несовместимо с двусторонней схемой")

    templates = body.rules or [RuleTemplateBody()]
    for template in templates:
        original_flags = list(template.flags)
        template.flags = [flag for flag in original_flags if flag in ALLOWED_FLAGS]
        if len(template.flags) != len(original_flags):
            raise HTTPException(400, "Неизвестный флаг репликации")
        if len(template.flags) != len(set(template.flags)):
            raise HTTPException(400, "Флаги правила содержат дубли")
        if template.tags and "delete-marker" in template.flags:
            raise HTTPException(
                400, "MinIO не поддерживает delete-marker вместе с тег-фильтром"
            )
        if template.storage_class and template.storage_class not in (
            "STANDARD", "REDUCED_REDUNDANCY"
        ):
            raise HTTPException(400, "Неизвестный storage class")

    created = []  # (owner_side, owner, bucket, rule_id)
    rule_rows = []
    counters: dict[tuple, int] = {}

    def side_priority(owner: dict, bucket: str, requested: Optional[int]) -> int:
        if requested:
            return positive(requested)
        key = (owner["id"], bucket)
        if key not in counters:
            counters[key] = _next_priority(owner, bucket)
        value = counters[key]
        counters[key] = value + 1
        return value

    try:
        for bucket in names:
            for template in templates:
                target_name = target_bucket or bucket
                priority = side_priority(source, bucket, template.priority)
                result = _replicate_add(source, target, bucket, target_name, priority, template)
                if not result.ok:
                    fail(result, f"{bucket}: не удалось создать правило: ")
                rule = _find_rule(source, bucket, target_name, priority)
                if not rule:
                    raise HTTPException(400, f"{bucket}: правило создано, но не найдено в конфигурации")
                created.append(("a", source, bucket, rule["id"]))
                if template.prefix:
                    _apply_prefix(source, bucket, rule["id"], template.prefix)
                rule_rows.append(
                    {
                        "bucket": bucket, "remote_bucket": target_name, "owner": "a",
                        "rule_id": rule["id"], "arn": rule["arn"], "priority": priority,
                        "template": template,
                    }
                )
                if body.direction == "both":
                    reverse_priority = side_priority(target, bucket, template.priority)
                    reverse = _replicate_add(target, source, bucket, bucket, reverse_priority,
                                             template)
                    if not reverse.ok:
                        fail(reverse, f"{bucket}: не удалось создать обратное правило: ")
                    reverse_rule = _find_rule(target, bucket, bucket, reverse_priority)
                    if not reverse_rule:
                        raise HTTPException(
                            400, f"{bucket}: обратное правило создано, но не найдено"
                        )
                    created.append(("b", target, bucket, reverse_rule["id"]))
                    if template.prefix:
                        _apply_prefix(target, bucket, reverse_rule["id"], template.prefix)
                    rule_rows.append(
                        {
                            "bucket": bucket, "remote_bucket": bucket, "owner": "b",
                            "rule_id": reverse_rule["id"], "arn": reverse_rule["arn"],
                            "priority": reverse_priority, "template": template,
                        }
                    )
    except HTTPException:
        _rollback_created(created)
        raise
    except mc.McError as exc:
        _rollback_created(created)
        raise HTTPException(400, str(exc))

    ts = db.now()
    existing = db.q1(
        "SELECT * FROM scheme_groups WHERE type='bucket' AND source_cluster_id=?"
        " AND target_cluster_id=? ORDER BY id LIMIT 1",
        (source["id"], target["id"]),
    )
    if existing:
        group_id = existing["id"]
        assignments = []
        values = []
        if body.direction == "both" and existing["direction"] != "both":
            assignments.append("direction='both'")
        new_name = (body.name or "").strip()
        if new_name and not existing["name"]:
            assignments.append("name=?")
            values.append(new_name)
        assignments.extend(["enabled=1", "updated_at=?"])
        values.append(ts)
        values.append(group_id)
        db.x(
            f"UPDATE scheme_groups SET {', '.join(assignments)} WHERE id=?",
            tuple(values),
        )
    else:
        group_id = db.x(
            "INSERT INTO scheme_groups(name, type, source_cluster_id, target_cluster_id,"
            " target_endpoint, direction, sites_json, replicate_ilm_expiry, enabled,"
            " status_json, last_error, created_at, updated_at)"
            " VALUES(?, 'bucket', ?, ?, ?, ?, '[]', 0, 1, '{}', '', ?, ?)",
            (
                (body.name or "").strip(), source["id"], target["id"], target["endpoint"],
                body.direction, ts, ts,
            ),
        )
    for item in rule_rows:
        template = item["template"]
        db.x(
            "INSERT INTO scheme_rules(group_id, bucket, remote_bucket, owner, rule_id, arn,"
            " priority, flags_json, prefix, tags, storage_class, bandwidth, sync_mode,"
            " enabled, missing, status_json, last_error, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1,0,'{}','',?,?)",
            (
                group_id, item["bucket"], item["remote_bucket"], item["owner"],
                item["rule_id"], item["arn"], item["priority"],
                json.dumps(template.flags), template.prefix, template.tags,
                template.storage_class, template.bandwidth,
                1 if template.sync else 0, ts, ts,
            ),
        )
    db.audit(
        user["username"], "create_scheme", "scheme", group_id,
        f"{source['name']} -> {target['name']}: {', '.join(names)} ({body.direction})",
        client_ip(request),
    )
    collector.trigger()
    return group_public(db.q1("SELECT * FROM scheme_groups WHERE id=?", (group_id,)))


def _create_site_group(body: SchemeBody, user: dict, request: Request) -> dict:
    cluster_ids = []
    for cluster_id in body.cluster_ids:
        if cluster_id not in cluster_ids:
            cluster_ids.append(cluster_id)
    if len(cluster_ids) < 2:
        raise HTTPException(400, "Для site replication нужно минимум два кластера")
    clusters = [get_cluster(cluster_id) for cluster_id in cluster_ids]
    already = []
    for cluster in clusters:
        info_res = mc.run(
            ["admin", "replicate", "info", cluster["alias"]],
            insecure=bool(cluster["insecure"]),
            timeout=20,
        )
        if not info_res.ok:
            continue
        info = mc.parse_site_info(info_res.data())
        if info["enabled"]:
            already.append(cluster["name"])
    if already:
        collector.trigger()
        raise HTTPException(
            400,
            "Site replication уже настроена для: " + ", ".join(already)
            + ". Схема должна появиться автоматически — обновите страницу через несколько секунд.",
        )
    aliases = [cluster["alias"] for cluster in clusters]
    args = ["admin", "replicate", "add", *aliases]
    if body.replicate_ilm_expiry:
        args.append("--replicate-ilm-expiry")
    result = mc.run(
        args,
        insecure=any(bool(cluster["insecure"]) for cluster in clusters),
        timeout=60,
    )
    if not result.ok:
        fail(result, "Не удалось включить site replication: ")
    ts = db.now()
    group_id = db.x(
        "INSERT INTO scheme_groups(name, type, source_cluster_id, target_cluster_id,"
        " target_endpoint, direction, sites_json, replicate_ilm_expiry, enabled,"
        " status_json, last_error, created_at, updated_at)"
        " VALUES(?, 'site', ?, NULL, '', 'both', ?, ?, 1, '{}', '', ?, ?)",
        (
            (body.name or "").strip(), cluster_ids[0], json.dumps(cluster_ids),
            1 if body.replicate_ilm_expiry else 0, ts, ts,
        ),
    )
    db.audit(
        user["username"], "create_site_scheme", "scheme", group_id,
        ", ".join(cluster["name"] for cluster in clusters), client_ip(request),
    )
    collector.trigger()
    return group_public(db.q1("SELECT * FROM scheme_groups WHERE id=?", (group_id,)))


@app.post("/api/schemes")
def create_scheme(body: SchemeBody, request: Request, user: dict = Depends(operator_dep)):
    if body.type == "site":
        return _create_site_group(body, user, request)
    if body.type != "bucket":
        raise HTTPException(400, "Неизвестный тип схемы")
    return _create_bucket_group(body, user, request)


@app.patch("/api/schemes/{group_id}/rules/{rule_row_id}")
def patch_scheme_rule(group_id: int, rule_row_id: int, body: RulePatchBody,
                      request: Request, user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    if group["type"] != "bucket":
        raise HTTPException(400, "Site replication не имеет правил бакетов")
    rule = db.q1("SELECT * FROM scheme_rules WHERE id=? AND group_id=?",
                 (rule_row_id, group_id))
    if not rule:
        raise HTTPException(404, "Правило не найдено")
    group_source = db.q1("SELECT * FROM clusters WHERE id=?",
                         (group["source_cluster_id"],))
    group_target = (db.q1("SELECT * FROM clusters WHERE id=?",
                          (group["target_cluster_id"],))
                    if group["target_cluster_id"] else None)
    if rule["owner"] == "a":
        owner, remote_cluster = group_source, group_target
    else:
        owner, remote_cluster = group_target, group_source
    if not owner or not rule["rule_id"]:
        raise HTTPException(400, "Кластер-владелец правила не подключён")
    remote_bucket = rule["remote_bucket"] or rule["bucket"]
    remote_arg = (f"{remote_cluster['alias']}/{remote_bucket}" if remote_cluster
                  else rule["arn"])
    if not remote_arg:
        raise HTTPException(400, "Не удалось определить целевую цель правила")

    flags_input = body.flags if body.flags is not None else parse_json(rule["flags_json"], [])
    flags = [flag for flag in flags_input if flag in ALLOWED_FLAGS]
    if len(flags) != len(flags_input):
        raise HTTPException(400, "Неизвестный флаг репликации")
    if len(flags) != len(set(flags)):
        raise HTTPException(400, "Флаги правила содержат дубли")
    tags = body.tags if body.tags is not None else rule["tags"]
    prefix = body.prefix if body.prefix is not None else rule["prefix"]
    storage_class = (body.storage_class if body.storage_class is not None
                     else rule["storage_class"])
    bandwidth = body.bandwidth if body.bandwidth is not None else rule["bandwidth"]
    sync_mode = body.sync if body.sync is not None else bool(rule["sync_mode"])
    priority = positive(body.priority if body.priority is not None else rule["priority"])
    enabled = body.enabled if body.enabled is not None else bool(rule["enabled"])
    if tags and "delete-marker" in flags:
        raise HTTPException(400, "MinIO не поддерживает delete-marker вместе с тег-фильтром")
    if storage_class and storage_class not in ("STANDARD", "REDUCED_REDUNDANCY"):
        raise HTTPException(400, "Неизвестный storage class")
    _parse_tags(tags)

    args = [
        "replicate", "update", f"{owner['alias']}/{rule['bucket']}",
        "--remote-bucket", remote_arg,
        "--id", rule["rule_id"],
        "--priority", str(priority),
        "--state", "enable" if enabled else "disable",
        "--replicate", ",".join(flags),
        "--sync", "enable" if sync_mode else "disable",
    ]
    if bandwidth != (rule["bandwidth"] or ""):
        args += ["--bandwidth", bandwidth]
    result = mc.run(args, insecure=bool(owner["insecure"]), timeout=30)
    if not result.ok:
        fail(result, "Не удалось обновить правило: ")
    try:
        _apply_rule_config(owner, rule["bucket"], rule["rule_id"], prefix, tags,
                           storage_class)
    except mc.McError as exc:
        raise HTTPException(400, str(exc))

    ts = db.now()
    db.x(
        "UPDATE scheme_rules SET flags_json=?, prefix=?, tags=?, storage_class=?,"
        " bandwidth=?, sync_mode=?, priority=?, enabled=?, missing=0, updated_at=?"
        " WHERE id=?",
        (
            json.dumps(flags), prefix, tags, storage_class, bandwidth,
            1 if sync_mode else 0, priority, 1 if enabled else 0, ts, rule_row_id,
        ),
    )
    rows = db.q("SELECT enabled FROM scheme_rules WHERE group_id=?", (group_id,))
    group_enabled = 1 if rows and all(int(row["enabled"]) for row in rows) else 0
    db.x("UPDATE scheme_groups SET enabled=?, updated_at=? WHERE id=?",
         (group_enabled, ts, group_id))
    db.audit(user["username"], "update_rule", "scheme", group_id,
             f"{rule['bucket']}/{rule['rule_id']}", client_ip(request))
    collector.trigger()
    return rule_public(db.q1("SELECT * FROM scheme_rules WHERE id=?", (rule_row_id,)))


@app.delete("/api/schemes/{group_id}/rules/{rule_row_id}")
def delete_scheme_rule(group_id: int, rule_row_id: int, request: Request,
                       user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    if group["type"] != "bucket":
        raise HTTPException(400, "Site replication не имеет правил бакетов")
    rule = db.q1("SELECT * FROM scheme_rules WHERE id=? AND group_id=?",
                 (rule_row_id, group_id))
    if not rule:
        raise HTTPException(404, "Правило не найдено")
    owner = (db.q1("SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],))
             if rule["owner"] == "a"
             else db.q1("SELECT * FROM clusters WHERE id=?", (group["target_cluster_id"],)))
    if owner and rule["rule_id"]:
        result = _remove_rules_batch(owner, rule["bucket"], [rule["rule_id"]])
        if not result.ok:
            raise HTTPException(400, f"Не удалось удалить правило: {result.error_message()}")
    db.x("DELETE FROM scheme_rules WHERE id=?", (rule_row_id,))
    remaining = db.q("SELECT enabled FROM scheme_rules WHERE group_id=?", (group_id,))
    removed_group = False
    if not remaining:
        db.x("DELETE FROM group_samples WHERE group_id=?", (group_id,))
        db.x("DELETE FROM scheme_groups WHERE id=?", (group_id,))
        removed_group = True
    else:
        group_enabled = 1 if all(int(row["enabled"]) for row in remaining) else 0
        db.x("UPDATE scheme_groups SET enabled=?, updated_at=? WHERE id=?",
             (group_enabled, db.now(), group_id))
    db.audit(user["username"], "delete_rule", "scheme", group_id,
             f"{rule['bucket']}/{rule['rule_id']}", client_ip(request))
    collector.trigger()
    return {"ok": True, "group_removed": removed_group}


@app.get("/api/schemes/{group_id}/history")
def scheme_history(group_id: int, range: str = "6h",
                   user: dict = Depends(security.current_user)):
    get_group(group_id)
    latest = db.q1(
        "SELECT MAX(ts) AS ts FROM group_samples WHERE group_id=?",
        (group_id,),
    )
    if not latest or not latest["ts"]:
        return {"range": range, "points": []}
    rows = db.q(
        "SELECT ts, data_json FROM group_samples WHERE group_id=? AND ts>=? ORDER BY ts",
        (group_id, cutoff_iso_from(latest["ts"], range)),
    )
    points = []
    for row in rows:
        data = parse_json(row["data_json"], {})
        points.append({"ts": row["ts"], **data})
    return {"range": range, "points": downsample(points)}


def _site_clusters(group: dict) -> list:
    ids = parse_json(group["sites_json"], [])
    clusters = [row for row in (db.q1("SELECT * FROM clusters WHERE id=?", (cid,))
                                for cid in ids) if row]
    return clusters


@app.post("/api/schemes/{group_id}/diagnose")
async def diagnose_scheme(group_id: int, request: Request,
                          user: dict = Depends(operator_dep)):
    get_group(group_id)
    try:
        row = await collector.diagnose_group(group_id)
    except Exception as exc:  # noqa: BLE001 - report a clean API error
        log.exception("scheme %s diagnosis failed", group_id)
        raise HTTPException(500, f"Диагностика не выполнена: {exc}") from exc
    if not row:
        raise HTTPException(404, "Схема не найдена")
    public = group_public(row)
    db.audit(user["username"], "scheme_diagnose", "scheme", group_id,
             row["name"], client_ip(request))
    return {"scheme": public, "checked_at": db.now()}


class SiteIlmExpiryBody(BaseModel):
    enabled: bool = True


@app.post("/api/schemes/{group_id}/ilm-expiry")
def set_site_ilm_expiry(group_id: int, body: SiteIlmExpiryBody, request: Request,
                        user: dict = Depends(admin_dep)):
    group = get_group(group_id)
    if group["type"] != "site":
        raise HTTPException(400, "ILM expiry относится только к site replication")
    clusters = _site_clusters(group)
    if group["source_cluster_id"] not in {cluster["id"] for cluster in clusters}:
        source_cluster = db.q1(
            "SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],)
        )
        if source_cluster:
            clusters.append(source_cluster)
    if not clusters:
        raise HTTPException(400, "Нет доступного сайта")
    flag = ("--enable-ilm-expiry-replication" if body.enabled
            else "--disable-ilm-expiry-replication")
    result = mc.run(
        ["admin", "replicate", "update", clusters[0]["alias"], flag],
        insecure=bool(clusters[0]["insecure"]),
        timeout=30,
    )
    if not result.ok:
        fail(result, "Не удалось изменить ILM expiry: ")
    db.x(
        "UPDATE scheme_groups SET replicate_ilm_expiry=?, updated_at=? WHERE id=?",
        (1 if body.enabled else 0, db.now(), group_id),
    )
    db.audit(user["username"], "site_ilm_expiry", "scheme", group_id,
             f"enabled={body.enabled}", client_ip(request))
    collector.trigger()
    return {"ok": True, "enabled": body.enabled}


@app.post("/api/schemes/{group_id}/action")
def scheme_action(group_id: int, body: SchemeActionBody, request: Request,
                  user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    rules = db.q("SELECT * FROM scheme_rules WHERE group_id=?", (group_id,))
    source = db.q1("SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],))
    target = (db.q1("SELECT * FROM clusters WHERE id=?", (group["target_cluster_id"],))
              if group["target_cluster_id"] else None)

    if body.action == "refresh":
        collector.trigger()
        return {"ok": True}

    if group["type"] == "site":
        if body.action == "resync":
            clusters = _site_clusters(group)
            if len(clusters) < 2:
                raise HTTPException(400, "Недостаточно сайтов для resync")
            errors = []
            for other in clusters[1:]:
                result = mc.run(
                    ["admin", "replicate", "resync", "start", clusters[0]["alias"],
                     other["alias"]],
                    insecure=bool(clusters[0]["insecure"] or other["insecure"]),
                    timeout=45,
                )
                if not result.ok:
                    errors.append(result.error_message())
            if errors:
                raise HTTPException(400, " | ".join(errors))
            db.audit(user["username"], "site_resync", "scheme", group_id,
                     group["name"], client_ip(request))
            collector.trigger()
            return {"ok": True}
        raise HTTPException(400, "Действие не поддерживается для site replication")

    if body.action in ("enable", "disable"):
        state = "enable" if body.action == "enable" else "disable"
        errors = []
        for rule in rules:
            owner = source if rule["owner"] == "a" else target
            if not owner or not rule["rule_id"]:
                errors.append(f"{rule['bucket']}: нет кластера или ID правила")
                continue
            result = mc.run(
                ["replicate", "update", f"{owner['alias']}/{rule['bucket']}",
                 "--id", rule["rule_id"], "--state", state,
                 "--priority", str(positive(rule["priority"]))],
                insecure=bool(owner["insecure"]),
                timeout=25,
            )
            if not result.ok:
                errors.append(f"{rule['bucket']}: {result.error_message()}")
            else:
                db.x("UPDATE scheme_rules SET enabled=?, updated_at=? WHERE id=?",
                     (1 if body.action == "enable" else 0, db.now(), rule["id"]))
        if errors:
            raise HTTPException(400, " | ".join(errors))
        enabled = 1 if body.action == "enable" else 0
        db.x("UPDATE scheme_groups SET enabled=?, updated_at=? WHERE id=?",
             (enabled, db.now(), group_id))
        db.audit(user["username"], f"scheme_{body.action}", "scheme", group_id,
                 group["name"], client_ip(request))
        collector.trigger()
        return {"ok": True}

    if body.action == "resync":
        errors = []
        for rule in rules:
            owner = source if rule["owner"] == "a" else target
            if not owner or not rule["arn"]:
                errors.append(f"{rule['bucket']}: нет ARN или кластера")
                continue
            result = mc.run(
                ["replicate", "resync", "start", f"{owner['alias']}/{rule['bucket']}",
                 "--remote-bucket", rule["arn"]],
                insecure=bool(owner["insecure"]),
                timeout=35,
            )
            if not result.ok:
                errors.append(f"{rule['bucket']}: {result.error_message()}")
        if errors:
            raise HTTPException(400, " | ".join(errors))
        db.audit(user["username"], "scheme_resync", "scheme", group_id,
                 group["name"], client_ip(request))
        collector.trigger()
        return {"ok": True}

    raise HTTPException(400, "Неизвестное действие")


def _batch_scheme_clusters(group: dict) -> dict:
    clusters = {}
    for key in ("source_cluster_id", "target_cluster_id"):
        cid = group.get(key)
        if not cid or cid in clusters:
            continue
        row = db.q1("SELECT * FROM clusters WHERE id=?", (cid,))
        if row:
            clusters[cid] = row
    return clusters


def _batch_text(value, limit: int, label: str) -> str:
    text = str(value or "").strip()
    if len(text) > limit or any(ord(ch) < 32 for ch in text):
        raise HTTPException(400, f"Некорректное значение параметра: {label}")
    return text


def _batch_int(value) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _batch_yaml(rule: dict, remote: dict, body: "BatchStartBody") -> str:
    q = lambda value: json.dumps(str(value), ensure_ascii=False)
    prefix = _batch_text(body.prefix, 1024, "prefix")
    smaller = _batch_text(body.snowball_smaller_than or "256KiB", 32,
                           "smallerThan")
    retry_delay = _batch_text(body.retry_delay or "500ms", 32, "retry delay")
    filters = {}
    for key, value in (
        ("olderThan", body.older_than),
        ("newerThan", body.newer_than),
        ("createdAfter", body.created_after),
        ("createdBefore", body.created_before),
    ):
        text = _batch_text(value, 128, key)
        if text:
            filters[key] = text
    secret = security.decrypt_secret(remote["secret_enc"])
    lines = [
        "replicate:",
        "  apiVersion: v1",
        "  source:",
        "    type: minio",
        f"    bucket: {q(rule['bucket'])}",
    ]
    if prefix:
        lines.append(f"    prefix: {q(prefix)}")
    lines.extend([
        "    snowball:",
        f"      disable: {'true' if body.snowball_disable else 'false'}",
        f"      batch: {int(body.snowball_batch)}",
        f"      inmemory: {'true' if body.snowball_inmemory else 'false'}",
        f"      compress: {'true' if body.snowball_compress else 'false'}",
        f"      smallerThan: {q(smaller)}",
        f"      skipErrs: {'true' if body.snowball_skip_errs else 'false'}",
        "  target:",
        "    type: minio",
        f"    bucket: {q(rule['remote_bucket'] or rule['bucket'])}",
        f"    endpoint: {q(mc.normalize_endpoint(remote['endpoint']))}",
        "    credentials:",
        f"      accessKey: {q(remote['access_key'])}",
        f"      secretKey: {q(secret)}",
        "  flags:",
    ])
    if filters:
        lines.append("    filter:")
        for key, value in filters.items():
            lines.append(f"      {key}: {q(value)}")
    lines.extend([
        "    retry:",
        f"      attempts: {int(body.retry_attempts)}",
        f"      delay: {q(retry_delay)}",
    ])
    return "\n".join(lines) + "\n"


def _batch_job_estimate(group: dict, job_id: str) -> dict:
    rules = db.q("SELECT * FROM scheme_rules WHERE group_id=?", (group["id"],))
    bucket = None
    for row in db.q(
        "SELECT details FROM audit_log WHERE action='scheme_batch_start'"
        " AND object_id=? ORDER BY id DESC LIMIT 30",
        (str(group["id"]),),
    ):
        parts = (row["details"] or "").split()
        if job_id in parts and parts:
            bucket = parts[0]
            break
    if not bucket and len(rules) == 1:
        bucket = rules[0]["bucket"]
    if not bucket:
        return {"bucket": "", "total_objects": 0, "total_bytes": 0}
    rule = next((item for item in rules if item["bucket"] == bucket), None)
    if not rule:
        return {"bucket": bucket, "total_objects": 0, "total_bytes": 0}
    cluster_id = (group["source_cluster_id"] if rule["owner"] == "a"
                  else group["target_cluster_id"])
    bucket_row = db.q1(
        "SELECT objects, size_bytes FROM buckets WHERE cluster_id=? AND name=?",
        (cluster_id, bucket),
    )
    return {
        "bucket": bucket,
        "total_objects": int(bucket_row["objects"] or 0) if bucket_row else 0,
        "total_bytes": int(bucket_row["size_bytes"] or 0) if bucket_row else 0,
    }


def _batch_job_detail(data: dict, fallback_id: str = "") -> dict:
    metric = data.get("metric") or {}
    rep = metric.get("replicate") or {}
    return {
        "status": data.get("status") or "",
        "job_id": metric.get("jobID") or fallback_id,
        "job_type": metric.get("jobType") or "",
        "start_time": metric.get("startTime") or "",
        "last_update": metric.get("lastUpdate") or "",
        "complete": bool(metric.get("complete")),
        "failed": bool(metric.get("failed")),
        "retry_attempts": _batch_int(metric.get("retryAttempts")),
        "objects": _batch_int(rep.get("objects")),
        "objects_failed": _batch_int(rep.get("objectsFailed")),
        "delete_markers": _batch_int(rep.get("deleteMarkers")),
        "delete_markers_failed": _batch_int(rep.get("deleteMarkersFailed")),
        "bytes_transferred": _batch_int(rep.get("bytesTransferred")),
        "bytes_failed": _batch_int(rep.get("bytesFailed")),
        "last_bucket": rep.get("lastBucket") or "",
        "last_object": rep.get("lastObject") or "",
    }


@app.get("/api/schemes/{group_id}/batch")
def list_batch_jobs(group_id: int, user: dict = Depends(security.current_user)):
    group = get_group(group_id)
    if group["type"] == "site":
        raise HTTPException(400, "Batch-репликация только для bucket-схем")
    dismissed = {
        (int(row["cluster_id"]), row["job_id"])
        for row in db.q(
            "SELECT cluster_id, job_id FROM batch_dismissed WHERE username=?",
            (user["username"],),
        )
    }
    jobs, errors = [], []
    for cluster in _batch_scheme_clusters(group).values():
        result = mc.run(
            ["batch", "list", cluster["alias"]],
            insecure=bool(cluster["insecure"]),
            timeout=25,
        )
        if not result.ok:
            errors.append(f"{cluster['name']}: {result.error_message()[:300]}")
            continue
        data = result.data()
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            if (int(cluster["id"]), str(job.get("id") or "")) in dismissed:
                continue
            jobs.append({**job, "cluster_id": cluster["id"],
                         "cluster_name": cluster["name"]})
    jobs.sort(key=lambda item: item.get("started") or "", reverse=True)
    return {"jobs": jobs, "errors": errors}


@app.get("/api/schemes/{group_id}/batch/status")
def batch_job_status(group_id: int, job_id: str, cluster_id: int,
                     user: dict = Depends(security.current_user)):
    group = get_group(group_id)
    if group["type"] == "site":
        raise HTTPException(400, "Batch-репликация только для bucket-схем")
    clusters = _batch_scheme_clusters(group)
    cluster = clusters.get(cluster_id)
    if not cluster:
        raise HTTPException(404, "Кластер не относится к схеме")
    job_id = _batch_text(job_id, 256, "job_id")
    result = mc.run_partial(
        ["batch", "status", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=2.0,
    )
    if result.has_error:
        fail(result, "Не удалось получить статус batch: ")
    data = result.data()
    if not data:
        raise HTTPException(504, "Не удалось получить статус batch: нет данных")
    detail = _batch_job_detail(data, job_id)
    detail.update(_batch_job_estimate(group, job_id))
    describe = mc.run(
        ["batch", "describe", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=15,
    )
    params = mc.parse_batch_describe(describe.stdout) if describe.ok else {}
    detail["params"] = params
    source_params = params.get("source") or {}
    filters = (params.get("flags") or {}).get("filter") or {}
    detail["scope_limited"] = bool(source_params.get("prefix") or filters)
    total_objects = detail.get("total_objects") or 0
    total_bytes = detail.get("total_bytes") or 0
    objects = detail.get("objects") or 0
    bytes_transferred = detail.get("bytes_transferred") or 0
    progress = None
    if total_objects > 0:
        progress = min(100.0, objects / total_objects * 100.0)
        detail["remaining_objects"] = max(0, total_objects - objects)
    elif total_bytes > 0:
        progress = min(100.0, bytes_transferred / total_bytes * 100.0)
        detail["remaining_objects"] = None
    else:
        detail["remaining_objects"] = None
    detail["progress_percent"] = round(progress, 1) if progress is not None else None
    return {"ok": True, "job": detail}


@app.post("/api/schemes/{group_id}/batch/start")
def start_batch_job(group_id: int, body: BatchStartBody, request: Request,
                    user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    if group["type"] == "site":
        raise HTTPException(400, "Batch-репликация только для bucket-схем")
    rule = db.q1(
        "SELECT * FROM scheme_rules WHERE id=? AND group_id=?",
        (body.rule_id, group_id),
    )
    if not rule:
        raise HTTPException(404, "Правило схемы не найдено")
    source = db.q1("SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],))
    target = (db.q1("SELECT * FROM clusters WHERE id=?", (group["target_cluster_id"],))
              if group["target_cluster_id"] else None)
    owner = source if rule["owner"] == "a" else target
    remote = target if rule["owner"] == "a" else source
    if not owner or not remote:
        raise HTTPException(400, "Для batch нужны оба кластера схемы")
    try:
        yaml_text = _batch_yaml(rule, remote, body)
    except RuntimeError as exc:
        raise HTTPException(400, f"Не удалось подготовить batch: {exc}")
    fd, path = tempfile.mkstemp(prefix="mss-batch-", suffix=".yaml")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(yaml_text)
        result = mc.run(
            ["batch", "start", owner["alias"], path],
            insecure=bool(owner["insecure"] or remote["insecure"]),
            timeout=30,
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if not result.ok:
        fail(result, "Не удалось запустить batch: ")
    data = result.data()
    job = data.get("result") if isinstance(data.get("result"), dict) else data
    job_id = (job or {}).get("id") or ""
    db.audit(user["username"], "scheme_batch_start", "scheme", group_id,
             f"{rule['bucket']} {job_id}".strip(), client_ip(request))
    return {"ok": True, "job": job or {}}


@app.post("/api/schemes/{group_id}/batch/cancel")
def cancel_batch_job(group_id: int, body: BatchCancelBody, request: Request,
                     user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    if group["type"] == "site":
        raise HTTPException(400, "Batch-репликация только для bucket-схем")
    cluster = _batch_scheme_clusters(group).get(body.cluster_id)
    if not cluster:
        raise HTTPException(404, "Кластер не относится к схеме")
    job_id = _batch_text(body.job_id, 256, "job_id")
    if not job_id:
        raise HTTPException(400, "Не указан job_id")
    result = mc.run(
        ["batch", "cancel", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=25,
    )
    if not result.ok:
        fail(result, "Не удалось отменить batch: ")
    db.audit(user["username"], "scheme_batch_cancel", "scheme", group_id,
             job_id, client_ip(request))
    return {"ok": True, "job_id": job_id}


def _global_batch_detail(cluster: dict, job_id: str) -> dict:
    result = mc.run_partial(
        ["batch", "status", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=2.0,
    )
    if result.has_error:
        fail(result, "Не удалось получить статус batch: ")
    data = result.data()
    if not data:
        raise HTTPException(504, "Не удалось получить статус batch: нет данных")
    detail = _batch_job_detail(data, job_id)
    describe = mc.run(
        ["batch", "describe", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=15,
    )
    params = mc.parse_batch_describe(describe.stdout) if describe.ok else {}
    detail["params"] = params
    source_params = params.get("source") or {}
    filters = (params.get("flags") or {}).get("filter") or {}
    detail["scope_limited"] = bool(source_params.get("prefix") or filters)
    bucket = source_params.get("bucket") or ""
    detail["bucket"] = bucket
    bucket_row = db.q1(
        "SELECT objects, size_bytes FROM buckets WHERE cluster_id=? AND name=?",
        (cluster["id"], bucket),
    ) if bucket else None
    total_objects = int(bucket_row["objects"] or 0) if bucket_row else 0
    total_bytes = int(bucket_row["size_bytes"] or 0) if bucket_row else 0
    detail["total_objects"] = total_objects
    detail["total_bytes"] = total_bytes
    objects = detail.get("objects") or 0
    bytes_transferred = detail.get("bytes_transferred") or 0
    progress = None
    if total_objects > 0:
        progress = min(100.0, objects / total_objects * 100.0)
        detail["remaining_objects"] = max(0, total_objects - objects)
    elif total_bytes > 0:
        progress = min(100.0, bytes_transferred / total_bytes * 100.0)
        detail["remaining_objects"] = None
    else:
        detail["remaining_objects"] = None
    detail["progress_percent"] = round(progress, 1) if progress is not None else None
    return detail


@app.get("/api/batch/jobs")
async def global_batch_jobs(refresh: bool = False,
                            user: dict = Depends(security.current_user)):
    if refresh:
        cluster_ids = [row["id"] for row in db.q(
            "SELECT id FROM clusters WHERE status='online' ORDER BY id"
        )]
        sem = asyncio.Semaphore(4)

        async def refresh_one(cluster_id: int):
            async with sem:
                await collector.refresh_batch_now(cluster_id)

        await asyncio.gather(*(refresh_one(cid) for cid in cluster_ids))
    dismissed = {
        (int(row["cluster_id"]), row["job_id"])
        for row in db.q(
            "SELECT cluster_id, job_id FROM batch_dismissed WHERE username=?",
            (user["username"],),
        )
    }
    jobs, errors = [], []
    for cluster in db.q("SELECT * FROM clusters ORDER BY id"):
        snapshot = parse_json(cluster["snapshot_json"], {})
        batch = snapshot.get("batch") or {}
        if batch.get("error") and cluster.get("status") == "online":
            errors.append(f"{cluster['name']}: {batch['error']}")
        for job in batch.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            if (int(cluster["id"]), str(job.get("id") or "")) in dismissed:
                continue
            jobs.append({
                **job,
                "cluster_id": cluster["id"],
                "cluster_name": cluster["name"],
            })
    jobs.sort(key=lambda item: item.get("started") or "", reverse=True)
    return {"jobs": jobs, "errors": errors}


@app.get("/api/batch/status")
def global_batch_status(job_id: str, cluster_id: int,
                        user: dict = Depends(security.current_user)):
    cluster = get_cluster(cluster_id)
    job_id = _batch_text(job_id, 256, "job_id")
    return {"ok": True, "job": _global_batch_detail(cluster, job_id)}


@app.post("/api/batch/start")
async def global_batch_start(body: GlobalBatchStartBody, request: Request,
                             user: dict = Depends(operator_dep)):
    source = get_cluster(body.source_cluster_id)
    target = get_cluster(body.target_cluster_id)
    if source["id"] == target["id"]:
        raise HTTPException(400, "Источник и приёмник совпадают")
    bucket = _validate_bucket_name(body.bucket)
    target_bucket = _validate_bucket_name(body.target_bucket or bucket)
    for cluster, name in ((source, bucket), (target, target_bucket)):
        found = db.q1(
            "SELECT name FROM buckets WHERE cluster_id=? AND name=?",
            (cluster["id"], name),
        )
        if not found:
            raise HTTPException(400, f"Бакет {name} не найден на кластере {cluster['name']}")
    rule = {"bucket": bucket, "remote_bucket": target_bucket}
    try:
        yaml_text = _batch_yaml(rule, target, body)
    except RuntimeError as exc:
        raise HTTPException(400, f"Не удалось подготовить batch: {exc}")
    fd, path = tempfile.mkstemp(prefix="mss-batch-", suffix=".yaml")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(yaml_text)
        result = mc.run(
            ["batch", "start", source["alias"], path],
            insecure=bool(source["insecure"] or target["insecure"]),
            timeout=30,
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if not result.ok:
        fail(result, "Не удалось запустить batch: ")
    data = result.data()
    job = data.get("result") if isinstance(data.get("result"), dict) else data
    job_id = (job or {}).get("id") or ""
    await collector.refresh_batch_now(source["id"])
    db.audit(user["username"], "batch_start", "cluster", source["id"],
             f"{bucket} {target['id']} {job_id}".strip(), client_ip(request))
    return {"ok": True, "job": job or {}}


@app.post("/api/batch/cancel")
async def global_batch_cancel(body: BatchCancelBody, request: Request,
                              user: dict = Depends(operator_dep)):
    cluster = get_cluster(body.cluster_id)
    job_id = _batch_text(body.job_id, 256, "job_id")
    if not job_id:
        raise HTTPException(400, "Не указан job_id")
    result = mc.run(
        ["batch", "cancel", cluster["alias"], job_id],
        insecure=bool(cluster["insecure"]),
        timeout=25,
    )
    if not result.ok:
        fail(result, "Не удалось отменить batch: ")
    await collector.refresh_batch_now(cluster["id"])
    db.audit(user["username"], "batch_cancel", "cluster", cluster["id"],
             job_id, client_ip(request))
    return {"ok": True, "job_id": job_id}


@app.post("/api/batch/dismiss")
def dismiss_batch_job(body: BatchCancelBody, request: Request,
                      user: dict = Depends(security.current_user)):
    cluster = get_cluster(body.cluster_id)
    job_id = _batch_text(body.job_id, 256, "job_id")
    if not job_id:
        raise HTTPException(400, "Не указан job_id")
    snapshot = parse_json(cluster.get("snapshot_json"), {})
    batch = snapshot.get("batch") or {}
    job_status = ""
    for job in batch.get("jobs") or []:
        if isinstance(job, dict) and job.get("id") == job_id:
            job_status = str(job.get("status") or "").lower()
            break
    if job_status and not any(
        token in job_status for token in ("complete", "failed", "cancel")
    ):
        raise HTTPException(400, "Нельзя закрыть активную batch-задачу")
    db.x(
        "INSERT INTO batch_dismissed(username, cluster_id, job_id, dismissed_at)"
        " VALUES(?,?,?,?)"
        " ON CONFLICT(username, cluster_id, job_id)"
        " DO UPDATE SET dismissed_at=excluded.dismissed_at",
        (user["username"], cluster["id"], job_id, db.now()),
    )
    db.audit(user["username"], "batch_dismiss", "cluster", cluster["id"],
             job_id, client_ip(request))
    return {"ok": True, "job_id": job_id}


@app.delete("/api/schemes/{group_id}")
def delete_scheme(group_id: int, request: Request,
                  user: dict = Depends(operator_dep)):
    group = get_group(group_id)
    if group["type"] == "site":
        if user["role"] != "admin":
            raise HTTPException(403, "Удаление site replication — только для администратора")
        clusters = _site_clusters(group)
        if group["source_cluster_id"] not in {cluster["id"] for cluster in clusters}:
            source_cluster = db.q1(
                "SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],)
            )
            if source_cluster:
                clusters.append(source_cluster)
        if clusters:
            result = mc.run(
                ["admin", "replicate", "remove", clusters[0]["alias"], "--all", "--force"],
                insecure=bool(clusters[0]["insecure"]),
                timeout=45,
            )
            if not result.ok:
                fail(result, "Не удалось удалить site replication: ")
        db.x("DELETE FROM group_samples WHERE group_id=?", (group_id,))
        db.x("DELETE FROM scheme_groups WHERE id=?", (group_id,))
        db.audit(user["username"], "delete_site_scheme", "scheme", group_id,
                 group["name"], client_ip(request))
        collector.trigger()
        return {"ok": True}

    source = db.q1("SELECT * FROM clusters WHERE id=?", (group["source_cluster_id"],))
    target = (db.q1("SELECT * FROM clusters WHERE id=?", (group["target_cluster_id"],))
              if group["target_cluster_id"] else None)
    rules = db.q("SELECT * FROM scheme_rules WHERE group_id=?", (group_id,))
    grouped = {}
    for rule in rules:
        owner = source if rule["owner"] == "a" else target
        if not owner or not rule["rule_id"]:
            continue
        key = (owner["id"], rule["bucket"])
        entry = grouped.setdefault(
            key, {"owner": owner, "bucket": rule["bucket"], "ids": []}
        )
        entry["ids"].append(rule["rule_id"])
    errors = []
    for entry in grouped.values():
        result = _remove_rules_batch(entry["owner"], entry["bucket"], entry["ids"])
        if not result.ok:
            errors.append(f"{entry['bucket']}: {result.error_message()}")
    if errors:
        raise HTTPException(400, "Не удалось удалить правила: " + " | ".join(errors))
    db.x("DELETE FROM scheme_rules WHERE group_id=?", (group_id,))
    db.x("DELETE FROM group_samples WHERE group_id=?", (group_id,))
    db.x("DELETE FROM scheme_groups WHERE id=?", (group_id,))
    db.audit(user["username"], "delete_scheme", "scheme", group_id, group["name"],
             client_ip(request))
    collector.trigger()
    return {"ok": True}


def _scheme_cluster_ids(group: dict) -> list:
    ids = [group["source_cluster_id"]]
    if group["target_cluster_id"]:
        ids.append(group["target_cluster_id"])
    if group["type"] == "site":
        ids.extend(parse_json(group["sites_json"], []))
    out = []
    for cluster_id in ids:
        try:
            cluster_id = int(cluster_id)
        except (TypeError, ValueError):
            continue
        if cluster_id not in out:
            out.append(cluster_id)
    return out


def _scheme_cluster_rows(group: dict) -> list:
    ids = _scheme_cluster_ids(group)
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    rows = db.q(f"SELECT * FROM clusters WHERE id IN ({placeholders})", ids)
    by_id = {row["id"]: row for row in rows}
    return [by_id[cluster_id] for cluster_id in ids if cluster_id in by_id]


def _scheme_other_groups(cluster_ids: list, exclude_group_id: int) -> list:
    found = {}
    for cluster_id in cluster_ids:
        for group in _groups_for_cluster(cluster_id):
            if group["id"] != exclude_group_id:
                found[group["id"]] = group
    return list(found.values())


def _ui_removal_plan(group: dict) -> dict:
    clusters = _scheme_cluster_rows(group)
    infos = []
    for cluster in clusters:
        others = _scheme_other_groups([cluster["id"]], group["id"])
        infos.append(
            {
                "id": cluster["id"],
                "name": cluster["name"],
                "other_count": len(others),
                "other_scheme_ids": [item["id"] for item in others],
            }
        )
    dedicated = [item["id"] for item in infos if item["other_count"] == 0]
    if dedicated:
        selected = dedicated
    elif infos:
        selected = [min(infos, key=lambda item: (item["other_count"], item["id"]))["id"]]
    else:
        selected = []
    selected_set = set(selected)
    other_ids = sorted(
        {
            group_id
            for item in infos
            if item["id"] in selected_set
            for group_id in item["other_scheme_ids"]
        }
    )
    return {
        "clusters": infos,
        "recommended_cluster_ids": selected,
        "other_scheme_ids": other_ids,
    }


class RemoveUiBody(BaseModel):
    cluster_ids: Optional[list[int]] = None
    force: bool = False


@app.get("/api/schemes/{group_id}/ui-impact")
def scheme_ui_impact(group_id: int, user: dict = Depends(admin_dep)):
    group = get_group(group_id)
    return _ui_removal_plan(group)


@app.post("/api/schemes/{group_id}/remove-ui")
def remove_scheme_ui(group_id: int, body: RemoveUiBody, request: Request,
                     user: dict = Depends(admin_dep)):
    group = get_group(group_id)
    plan = _ui_removal_plan(group)
    valid_ids = {item["id"] for item in plan["clusters"]}
    selected = (
        list(body.cluster_ids)
        if body.cluster_ids is not None
        else list(plan["recommended_cluster_ids"])
    )
    selected = list(dict.fromkeys(selected))
    if not selected:
        raise HTTPException(400, "Нет кластеров для удаления из UI")
    if any(cluster_id not in valid_ids for cluster_id in selected):
        raise HTTPException(400, "Кластер не участвует в этой схеме")
    others = _scheme_other_groups(selected, group_id)
    if others and not body.force:
        names = ", ".join(sorted(item["name"] or f"#{item['id']}" for item in others))
        raise HTTPException(
            409,
            f"Кластеры используются в других схемах: {names}. "
            "Подтвердите удаление вместе с этими схемами.",
        )
    cluster_by_id = {item["id"]: item for item in plan["clusters"]}
    db.x("DELETE FROM scheme_rules WHERE group_id=?", (group_id,))
    db.x("DELETE FROM group_samples WHERE group_id=?", (group_id,))
    db.x("DELETE FROM scheme_groups WHERE id=?", (group_id,))
    removed = []
    for cluster_id in selected:
        cluster = cluster_by_id.get(cluster_id)
        if not cluster:
            continue
        _remove_cluster_ui(cluster_id)
        removed.append(cluster["name"])
    mc.refresh_config()
    db.audit(
        user["username"], "remove_scheme_ui", "scheme", group_id,
        f"{group['name']}; кластеры: {', '.join(removed) or '—'}; "
        f"затронуто схем: {len(others)}",
        client_ip(request),
    )
    collector.trigger()
    return {
        "ok": True,
        "removed_clusters": removed,
        "removed_other_schemes": len(others),
    }


# ------------------------------------------------------------------ aggregate state

@app.get("/api/state")
def state(user: dict = Depends(security.current_user)):
    settings = db.get_settings()
    clusters = [cluster_public(row, include_buckets=True)
                for row in db.q("SELECT * FROM clusters ORDER BY id")]
    schemes = [group_public(row, settings)
               for row in db.q("SELECT * FROM scheme_groups ORDER BY id")]
    return {
        "me": public_user(user),
        "clusters": clusters,
        "schemes": schemes,
        "settings": settings,
        "now": db.now(),
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return HTMLResponse(index_html(), headers={"Cache-Control": "no-store"})


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("static/"):
        raise HTTPException(404, "Not found")
    return HTMLResponse(index_html(), headers={"Cache-Control": "no-store"})
