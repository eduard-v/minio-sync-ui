import asyncio
import json
import time
import uuid

from . import db, mc

_active_tasks: dict[int, asyncio.Task] = {}

_SUMMARY_KEYS = {
    "ItemsHealed": "items_healed",
    "items_healed": "items_healed",
    "ObjectsHealed": "objects_healed",
    "objects_healed": "objects_healed",
    "BytesHealed": "bytes_healed",
    "bytes_healed": "bytes_healed",
    "ItemsFailed": "items_failed",
    "items_failed": "items_failed",
    "BytesFailed": "bytes_failed",
    "bytes_failed": "bytes_failed",
    "ItemsSkipped": "items_skipped",
    "items_skipped": "items_skipped",
    "ScannedItemsCount": "scanned_items",
    "ScannedItems": "scanned_items",
    "items_scanned": "scanned_items",
    "total_objects": "total_objects",
    "bytes_done": "bytes_done",
    "bytes_failed_total": "bytes_failed",
}


def _is_unsupported(message: str) -> bool:
    text = str(message or "").lower()
    return (
        "xminioadminversionmismatch" in text
        or "not supported" in text
        or "не поддерживается" in text
    )


def _error_text(obj: dict) -> str:
    err = obj.get("error") or {}
    message = err.get("message") or ""
    cause = err.get("cause") or {}
    cause_message = cause.get("message") or ""
    code = (cause.get("error") or {}).get("Code") or ""
    if message and cause_message and cause_message != message:
        text = f"{message}: {cause_message}"
    else:
        text = message or cause_message
    if code and code not in text:
        text = f"{text} ({code})" if text else str(code)
    return text or "mc admin heal завершился с ошибкой"


def _merge_summary(summary: dict, obj, depth: int = 0) -> None:
    if depth > 6 or not isinstance(obj, dict):
        return
    for key, value in obj.items():
        if isinstance(value, dict):
            _merge_summary(summary, value, depth + 1)
            continue
        if isinstance(value, list):
            for item in value[:30]:
                _merge_summary(summary, item, depth + 1)
            continue
        name = _SUMMARY_KEYS.get(str(key))
        if not name:
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        current = int(summary.get(name) or 0)
        if number >= current:
            summary[name] = number


def parse_heal_status(data: dict) -> dict:
    info = data.get("HealInfo") if isinstance(data, dict) else None
    info = info if isinstance(info, dict) else {}
    sets = info.get("sets") or []
    sets_detail = []
    disks_total = disks_ok = disks_bad = disks_scanning = 0
    total_objects = 0
    active_sets = 0
    statuses = set()
    for item in sets:
        if not isinstance(item, dict):
            continue
        heal_status = str(item.get("heal_status") or "")
        heal_priority = str(item.get("heal_priority") or "")
        objects = int(item.get("total_objects") or 0)
        if heal_status:
            active_sets += 1
            statuses.add(heal_status)
        total_objects += objects
        disks = item.get("disks") or []
        set_ok = set_bad = set_scan = 0
        for disk in disks:
            if not isinstance(disk, dict):
                continue
            disks_total += 1
            state = str(disk.get("state") or "").lower()
            if state == "ok":
                disks_ok += 1
                set_ok += 1
            elif state:
                disks_bad += 1
                set_bad += 1
            if disk.get("scanning"):
                disks_scanning += 1
                set_scan += 1
        sets_detail.append({
            "id": item.get("id") or "",
            "pool_index": int(item.get("pool_index") or 0),
            "set_index": int(item.get("set_index") or 0),
            "heal_status": heal_status,
            "heal_priority": heal_priority,
            "total_objects": objects,
            "disks_total": len(disks),
            "disks_ok": set_ok,
            "disks_bad": set_bad,
            "disks_scanning": set_scan,
        })
    mrf = info.get("mrf")
    mrf_count = len(mrf) if isinstance(mrf, (dict, list)) else 0
    offline_nodes = info.get("offline_nodes")
    offline_count = len(offline_nodes) if isinstance(offline_nodes, list) else 0
    parity = info.get("sc_parity")
    if not isinstance(parity, dict):
        parity = {}
    return {
        "supported": True,
        "status": "running" if active_sets or total_objects else "idle",
        "error": "",
        "scanned_items": int(info.get("ScannedItemsCount") or 0),
        "sets": len(sets),
        "active_sets": active_sets,
        "heal_statuses": sorted(statuses)[:5],
        "total_objects": total_objects,
        "disks_total": disks_total,
        "disks_ok": disks_ok,
        "disks_bad": disks_bad,
        "disks_scanning": disks_scanning,
        "mrf_count": mrf_count,
        "offline_nodes": offline_count,
        "sc_parity": {str(k): v for k, v in list(parity.items())[:8]},
        "sets_detail": sets_detail[:32],
    }


async def collect_status(cluster: dict, sem: asyncio.Semaphore,
                         previous: dict | None = None) -> dict:
    info = dict(previous or {})
    info["updated_at"] = db.now()
    info["error"] = ""
    async with sem:
        result = await mc.run_async(
            ["admin", "heal", cluster["alias"]],
            insecure=bool(cluster["insecure"]),
            timeout=20,
        )
    if result.ok:
        info.update(parse_heal_status(result.data()))
        info["error"] = ""
        return info
    message = result.error_message()[:500]
    if _is_unsupported(message):
        info.update({
            "supported": False,
            "status": "unsupported",
            "error": "",
            "message": message,
        })
    else:
        info.update({
            "supported": True,
            "status": "error",
            "error": message,
        })
    return info


def _save_snapshot_field(cluster_id: int, key: str, value) -> None:
    from . import collector
    collector.update_snapshot_field(cluster_id, key, value)


async def refresh_heal_now(cluster_id: int) -> dict | None:
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (int(cluster_id),))
    if not cluster:
        return None
    try:
        snapshot = json.loads(cluster.get("snapshot_json") or "{}")
    except ValueError:
        snapshot = {}
    previous = snapshot.get("heal") or {}
    info = await collect_status(cluster, asyncio.Semaphore(1), previous)
    _save_snapshot_field(cluster["id"], "heal", info)
    return info


def active_task(cluster_id: int) -> bool:
    task = _active_tasks.get(int(cluster_id))
    return bool(task and not task.done())


async def start_heal(cluster: dict, bucket: str, prefix: str,
                     dry_run: bool, username: str, scan: str = "normal",
                     remove: bool = False) -> dict:
    cluster_id = int(cluster["id"])
    if active_task(cluster_id):
        raise RuntimeError("Heal уже выполняется на этом кластере")
    target = f"{cluster['alias']}/{bucket}"
    if prefix:
        target += "/" + prefix.lstrip("/")
    args = ["admin", "heal", target, "--force", "--recursive"]
    if dry_run:
        args.append("--dry-run")
    if scan in ("normal", "deep"):
        args.extend(["--scan", scan])
    if remove:
        args.append("--remove")
    state = {
        "id": uuid.uuid4().hex[:12],
        "cluster_id": cluster_id,
        "bucket": bucket,
        "prefix": prefix,
        "dry_run": bool(dry_run),
        "scan": scan,
        "remove": bool(remove),
        "status": "running",
        "supported": True,
        "started_at": db.now(),
        "updated_at": db.now(),
        "finished_at": "",
        "started_by": username,
        "summary": {},
        "error": "",
        "last_message": "",
    }
    _save_snapshot_field(cluster_id, "heal_task", state)
    task = asyncio.create_task(_run_heal(cluster, state, args))
    _active_tasks[cluster_id] = task
    return state


async def _run_heal(cluster: dict, state: dict, args: list) -> None:
    cluster_id = int(cluster["id"])
    try:
        cmd = mc._base_cmd(bool(cluster.get("insecure"))) + args + ["--json"]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=mc._clean_env(),
        )
        stderr_parts: list[str] = []

        async def read_err():
            try:
                data = await proc.stderr.read()
                if data:
                    stderr_parts.append(data.decode("utf-8", "replace")[:2000])
            except Exception:  # noqa: BLE001
                pass

        err_task = asyncio.create_task(read_err())
        last_save = time.time()
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            text = raw.decode("utf-8", "replace").strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                state["last_message"] = text[:300]
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("status") == "error":
                message = _error_text(obj)
                state["error"] = message[:500]
                if _is_unsupported(message):
                    state["supported"] = False
                    state["status"] = "unsupported"
            else:
                _merge_summary(state["summary"], obj)
                for key in ("text", "message", "msg"):
                    value = obj.get(key)
                    if isinstance(value, str) and value.strip():
                        state["last_message"] = value.strip()[:300]
                        break
            now_ts = time.time()
            if 1.5 <= now_ts - last_save:
                state["updated_at"] = db.now()
                _save_snapshot_field(cluster_id, "heal_task", state)
                last_save = now_ts
        rc = await proc.wait()
        await err_task
        stderr_text = " ".join(stderr_parts).strip()
        if state["status"] == "running":
            if rc == 0:
                state["status"] = "completed"
            else:
                message = state.get("error") or stderr_text or f"mc завершился с кодом {rc}"
                state["error"] = message[:500]
                state["status"] = "unsupported" if _is_unsupported(message) else "failed"
        elif state["status"] == "unsupported":
            state["error"] = ""
        state["finished_at"] = db.now()
        state["updated_at"] = db.now()
        _save_snapshot_field(cluster_id, "heal_task", state)
    except Exception as exc:  # noqa: BLE001
        state["status"] = "failed"
        state["error"] = str(exc)[:500]
        state["finished_at"] = db.now()
        state["updated_at"] = db.now()
        _save_snapshot_field(cluster_id, "heal_task", state)
    finally:
        _active_tasks.pop(cluster_id, None)
