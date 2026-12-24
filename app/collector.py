import asyncio
import json
import logging
import socket
import ssl
import time
import urllib.request

from . import db, heal, mc

log = logging.getLogger("minio-sync.collector")

_wake = asyncio.Event()
_task = None
_last_bucket_refresh: dict[int, float] = {}
_last_scanner_refresh: dict[int, float] = {}
_last_heal_refresh: dict[int, float] = {}
_last_replication_refresh: dict[int, float] = {}
_last_load_refresh: dict[int, float] = {}
_last_batch_refresh: dict[int, float] = {}
_zero_usage_streak: dict[tuple[int, str], int] = {}
_live_stats_until: dict[tuple[int, str], float] = {}
_empty_bucket_streak: dict[int, int] = {}
LIVE_STATS_MAX_OBJECTS = 20000
LIVE_STATS_TTL_SEC = 300
_last_cleanup = 0.0
_cycle_lock = asyncio.Lock()
SCANNER_REFRESH_SEC = 60
LOAD_REFRESH_SEC = 60


def invalidate_scanner(cluster_id: int) -> None:
    _last_scanner_refresh[int(cluster_id)] = 0.0


def _snap_ts(value) -> str:
    if not isinstance(value, dict):
        return ""
    return str(value.get("updated_at") or "")


def update_snapshot_field(cluster_id: int, key: str, value,
                          merge: bool = False) -> dict:
    """Atomically update one snapshot field without clobbering concurrent updates."""
    with db._lock:
        row = db.q1("SELECT snapshot_json FROM clusters WHERE id=?", (cluster_id,))
        try:
            snapshot = json.loads((row or {}).get("snapshot_json") or "{}")
        except ValueError:
            snapshot = {}
        if merge and isinstance(snapshot.get(key), dict) and isinstance(value, dict):
            snapshot[key] = {**snapshot[key], **value}
        else:
            snapshot[key] = value
        db.x(
            "UPDATE clusters SET snapshot_json=?, updated_at=? WHERE id=?",
            (json.dumps(snapshot), db.now(), cluster_id),
        )
        return snapshot


def _merge_fresh_sides(cluster_id: int, snapshot: dict) -> dict:
    """Keep newer side snapshots written concurrently (batch/load/scanner)."""
    row = db.q1("SELECT snapshot_json FROM clusters WHERE id=?", (cluster_id,))
    if not row:
        return snapshot
    try:
        current = json.loads(row.get("snapshot_json") or "{}")
    except ValueError:
        current = {}
    for key in ("scanner", "replication", "load", "batch", "heal", "heal_task"):
        current_value = current.get(key)
        if not isinstance(current_value, dict):
            continue
        current_ts = _snap_ts(current_value)
        snapshot_value = snapshot.get(key)
        snapshot_ts = _snap_ts(snapshot_value if isinstance(snapshot_value, dict) else {})
        if current_ts and current_ts > snapshot_ts:
            snapshot[key] = current_value
    return snapshot


def trigger() -> None:
    try:
        _wake.set()
    except RuntimeError:
        pass


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None


async def _loop() -> None:
    await asyncio.sleep(1)
    while True:
        try:
            await _cycle()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - collector must survive any failure
            log.exception("collector cycle failed")
        interval = max(5, int(db.get_settings().get("poll_interval_sec", 20)))
        try:
            await asyncio.wait_for(_wake.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
        _wake.clear()


async def _cycle() -> None:
    global _last_cleanup
    async with _cycle_lock:
        settings = db.get_settings()
        sem = asyncio.Semaphore(4)
        clusters = {c["id"]: c for c in db.q("SELECT * FROM clusters ORDER BY id")}
        await asyncio.gather(
            *[_collect_cluster(cluster, settings, sem, clusters) for cluster in clusters.values()],
            return_exceptions=True,
        )
        for group in db.q("SELECT * FROM scheme_groups ORDER BY id"):
            try:
                await _collect_group(group, clusters)
            except Exception:  # noqa: BLE001
                log.exception("group %s collection failed", group.get("id"))
        if time.time() - _last_cleanup > 3600:
            _last_cleanup = time.time()
            db.cleanup(int(settings["retention_days"]))


def reports() -> list:
    rows = db.q(
        "SELECT c.id AS cluster_id, c.name, c.status, c.last_error AS cluster_error,"
        " d.updated_at, d.report_json"
        " FROM clusters c LEFT JOIN cluster_discovery d ON d.cluster_id=c.id"
        " ORDER BY c.id"
    )
    out = []
    for row in rows:
        try:
            report = json.loads(row["report_json"] or "{}")
        except ValueError:
            report = {}
        out.append(
            {
                "cluster_id": row["cluster_id"],
                "name": row["name"],
                "status": row["status"],
                "cluster_error": row["cluster_error"],
                "updated_at": row["updated_at"],
                "report": report,
            }
        )
    return out


async def scan_now() -> list:
    async with _cycle_lock:
        settings = db.get_settings()
        sem = asyncio.Semaphore(4)
        clusters = {c["id"]: c for c in db.q("SELECT * FROM clusters ORDER BY id")}
        for cluster_id in clusters:
            _last_bucket_refresh[cluster_id] = 0.0
        await asyncio.gather(
            *[_collect_cluster(cluster, settings, sem, clusters)
              for cluster in clusters.values()],
            return_exceptions=True,
        )
    return reports()


async def refresh_cluster_now(cluster_id: int, trust_empty: bool = False) -> bool:
    """Refresh one cluster immediately, including its bucket list."""
    async with _cycle_lock:
        settings = db.get_settings()
        clusters = {c["id"]: c for c in db.q("SELECT * FROM clusters ORDER BY id")}
        cluster = clusters.get(int(cluster_id))
        if not cluster:
            return False
        _last_bucket_refresh[cluster["id"]] = 0.0
        sem = asyncio.Semaphore(4)
        await _collect_cluster(cluster, settings, sem, clusters, trust_empty=trust_empty)
        return True


async def sync_bucket_list_now(cluster_id: int, trust_empty: bool = False) -> bool:
    """Reconcile one cluster's bucket list without waiting for a full cycle."""
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (int(cluster_id),))
    if not cluster:
        return False
    alias = cluster["alias"]
    insecure = bool(cluster["insecure"])
    listing = await mc.run_async(["ls", alias], insecure=insecure, timeout=25)
    if not listing.ok:
        return False
    names = mc.parse_bucket_names(listing.lines)
    existing = {
        row["name"] for row in db.q("SELECT name FROM buckets WHERE cluster_id=?",
                                    (cluster["id"],))
    }
    if not names and existing and not trust_empty:
        return True
    now = db.now()
    for name in names:
        if name in existing:
            continue
        stat_result = await mc.run_async(
            ["stat", f"{alias}/{name}"], insecure=insecure, timeout=25
        )
        parsed = mc.parse_stat(stat_result.data()) if stat_result.ok else {
            "size_bytes": 0, "objects": 0, "versions": 0,
            "delete_markers": 0, "versioning": "", "rules_count": 0,
        }
        db.x(
            "INSERT INTO buckets(cluster_id, name, size_bytes, objects, versions,"
            " delete_markers, versioning, rules_count, updated_at, usage_changed_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(cluster_id, name) DO UPDATE SET"
            " size_bytes=excluded.size_bytes, objects=excluded.objects,"
            " versions=excluded.versions, delete_markers=excluded.delete_markers,"
            " versioning=excluded.versioning, rules_count=excluded.rules_count,"
            " updated_at=excluded.updated_at,"
            " usage_changed_at=CASE"
            " WHEN buckets.size_bytes<>excluded.size_bytes"
            " OR buckets.objects<>excluded.objects"
            " OR buckets.versions<>excluded.versions"
            " OR buckets.delete_markers<>excluded.delete_markers"
            " THEN excluded.usage_changed_at ELSE buckets.usage_changed_at END",
            (
                cluster["id"], name, parsed["size_bytes"], parsed["objects"],
                parsed["versions"], parsed["delete_markers"], parsed["versioning"],
                parsed["rules_count"], now, now,
            ),
        )
    if names:
        placeholders = ",".join("?" for _ in names)
        db.x(
            f"DELETE FROM buckets WHERE cluster_id=? AND name NOT IN ({placeholders})",
            [cluster["id"], *names],
        )
    else:
        db.x("DELETE FROM buckets WHERE cluster_id=?", (cluster["id"],))
    return True


def _parse_du(lines: list):
    for line in reversed(lines or []):
        if not isinstance(line, dict) or line.get("status") == "error":
            continue
        if "size" not in line and "objects" not in line:
            continue
        try:
            return {
                "size": int(line.get("size") or 0),
                "objects": int(line.get("objects") or 0),
            }
        except (TypeError, ValueError):
            return None
    return None


async def refresh_bucket_stats_now(cluster_id: int, bucket: str,
                                   freeze: bool = True) -> bool:
    """Refresh usage for one bucket without waiting for a full cycle.

    MinIO's mc stat returns the scanner usage cache, which may lag behind
    deletions/uploads. For reasonably small buckets mc du gives exact live
    numbers; keep them for a while so the collector does not overwrite them
    with the stale cache.
    """
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (int(cluster_id),))
    if not cluster:
        return False
    alias = cluster["alias"]
    insecure = bool(cluster["insecure"])
    previous = db.q1(
        "SELECT size_bytes, objects, versions, delete_markers, versioning,"
        " updated_at, usage_changed_at"
        " FROM buckets WHERE cluster_id=? AND name=?",
        (cluster["id"], bucket),
    )
    if previous is not None and int(previous["objects"] or 0) <= LIVE_STATS_MAX_OBJECTS:
        target = f"{alias}/{bucket}/"
        ver_result, cur_result = await asyncio.gather(
            mc.run_async(["du", "--versions", target], insecure=insecure, timeout=60),
            mc.run_async(["du", target], insecure=insecure, timeout=60),
        )
        ver = _parse_du(ver_result.lines) if ver_result.ok else None
        cur = _parse_du(cur_result.lines) if cur_result.ok else None
        if ver_result.ok and ver is None:
            ver = {"size": 0, "objects": 0}
        if cur_result.ok and cur is None:
            cur = {"size": 0, "objects": 0}
        if ver is not None and cur is not None:
            now = db.now()
            changed = previous is None or (
                int(previous["size_bytes"] or 0) != ver["size"]
                or int(previous["objects"] or 0) != cur["objects"]
                or int(previous["versions"] or 0) != ver["objects"]
            )
            changed_at = (
                now if changed
                else previous["usage_changed_at"] or previous["updated_at"] or now
            )
            db.x(
                "UPDATE buckets SET size_bytes=?, objects=?, versions=?, updated_at=?,"
                " usage_changed_at=? WHERE cluster_id=? AND name=?",
                (
                    ver["size"], cur["objects"], ver["objects"], now,
                    changed_at, cluster["id"], bucket,
                ),
            )
            key = (cluster["id"], bucket)
            _zero_usage_streak.pop(key, None)
            if freeze:
                _live_stats_until[key] = time.time() + LIVE_STATS_TTL_SEC
            return True
    result = await mc.run_async(
        ["stat", f"{alias}/{bucket}"],
        insecure=insecure,
        timeout=25,
    )
    if not result.ok:
        return False
    parsed = mc.parse_stat(result.data())
    now = db.now()
    changed = previous is None or any(
        int(previous[field] or 0) != int(parsed[field] or 0)
        for field in ("size_bytes", "objects", "versions", "delete_markers")
    )
    changed_at = (
        now if changed
        else previous["usage_changed_at"] or previous["updated_at"] or now
    )
    db.x(
        "UPDATE buckets SET size_bytes=?, objects=?, versions=?, delete_markers=?,"
        " versioning=?, updated_at=?, usage_changed_at=? WHERE cluster_id=? AND name=?",
        (
            parsed["size_bytes"], parsed["objects"], parsed["versions"],
            parsed["delete_markers"], parsed["versioning"], now,
            changed_at, cluster["id"], bucket,
        ),
    )
    return True


async def _probe_cluster(cluster: dict, sem: asyncio.Semaphore) -> None:
    """Cheap reachability check without bucket scan or history sample."""
    ts = db.now()
    async with sem:
        result = await mc.run_async(
            ["admin", "info", cluster["alias"]],
            insecure=bool(cluster["insecure"]),
            timeout=25,
        )
    if not result.ok:
        message = result.error_message()[:2000]
        db.x(
            "UPDATE clusters SET status='offline', last_error=?, last_check_at=?, updated_at=?"
            " WHERE id=?",
            (message, ts, ts, cluster["id"]),
        )
        cluster.update(status="offline", last_error=message, last_check_at=ts)
        return
    db.x(
        "UPDATE clusters SET status='online', last_error='', last_ok_at=?,"
        " last_check_at=?, updated_at=? WHERE id=?",
        (ts, ts, ts, cluster["id"]),
    )
    cluster.update(status="online", last_error="", last_ok_at=ts, last_check_at=ts)


async def diagnose_group(group_id: int):
    """Refresh one scheme on demand; returns the updated group row."""
    async with _cycle_lock:
        group = db.q1("SELECT * FROM scheme_groups WHERE id=?", (group_id,))
        if not group:
            return None
        try:
            site_ids = json.loads(group["sites_json"] or "[]")
        except ValueError:
            site_ids = []
        ids = {int(group["source_cluster_id"])}
        if group["target_cluster_id"]:
            ids.add(int(group["target_cluster_id"]))
        for cluster_id in site_ids:
            try:
                ids.add(int(cluster_id))
            except (TypeError, ValueError):
                continue
        clusters = {
            row["id"]: row
            for row in db.q("SELECT * FROM clusters ORDER BY id")
            if row["id"] in ids
        }
        sem = asyncio.Semaphore(4)
        await asyncio.gather(
            *[_probe_cluster(cluster, sem) for cluster in clusters.values()],
            return_exceptions=True,
        )
        clusters = {
            row["id"]: row
            for row in db.q("SELECT * FROM clusters ORDER BY id")
            if row["id"] in ids
        }
        await _collect_group(group, clusters)
        return db.q1("SELECT * FROM scheme_groups WHERE id=?", (group_id,))


async def _collect_scanner(cluster: dict, sem: asyncio.Semaphore,
                           previous: dict | None = None) -> dict:
    info = dict(previous or {})
    info["updated_at"] = db.now()
    info["error"] = ""
    alias = cluster["alias"]
    insecure = bool(cluster["insecure"])
    async with sem:
        config_result = await mc.run_async(
            ["admin", "config", "get", alias, "scanner"],
            insecure=insecure,
            timeout=15,
        )
    if config_result.ok:
        speed = mc.parse_scanner_config(config_result.data())
        if speed:
            info["speed"] = speed
    else:
        info["error"] = config_result.error_message()[:400]
    async with sem:
        status_result = await mc.run_async(
            ["admin", "scanner", "status", "-n", "1", alias],
            insecure=insecure,
            timeout=20,
        )
    if status_result.ok:
        info.update(mc.parse_scanner_status(status_result.data()))
    else:
        message = status_result.error_message()[:400]
        info["error"] = (
            f"{info['error']} | {message}" if info.get("error") else message
        )
    return info


async def refresh_scanner_now(cluster_id: int) -> dict | None:
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (cluster_id,))
    if not cluster:
        return None
    try:
        snapshot = json.loads(cluster.get("snapshot_json") or "{}")
    except ValueError:
        snapshot = {}
    previous = snapshot.get("scanner") or {}
    scanner = await _collect_scanner(
        cluster, asyncio.Semaphore(1), previous
    )
    update_snapshot_field(cluster_id, "scanner", scanner)
    _last_scanner_refresh[int(cluster_id)] = time.time()
    return scanner


async def _collect_replication_config(cluster: dict, sem: asyncio.Semaphore,
                                      previous: dict | None = None) -> dict:
    info = dict(previous or {})
    info["updated_at"] = db.now()
    info["error"] = ""
    async with sem:
        result = await mc.run_async(
            ["admin", "config", "get", cluster["alias"], "api"],
            insecure=bool(cluster["insecure"]),
            timeout=15,
        )
    if result.ok:
        config = mc.parse_api_config(result.data())
        for key, output_key in (
            ("replication_max_workers", "max_workers"),
            ("replication_max_lrg_workers", "max_lrg_workers"),
        ):
            if key in config:
                try:
                    info[output_key] = int(config[key])
                except (TypeError, ValueError):
                    pass
    else:
        info["error"] = result.error_message()[:400]
    return info


def _parse_load_metrics(text: str) -> dict:
    nodes: dict[str, dict] = {}
    for line in (text or "").splitlines():
        if line.startswith("#") or "server=\"" not in line:
            continue
        if not (line.startswith("minio_node_process_cpu_total_seconds")
                or line.startswith("minio_node_process_resident_memory_bytes")):
            continue
        try:
            head, raw_value = line.rsplit(" ", 1)
            value = float(raw_value)
        except (ValueError, IndexError):
            continue
        server = head.split('server="', 1)[1].split('"', 1)[0]
        item = nodes.setdefault(server, {})
        if head.startswith("minio_node_process_cpu_total_seconds"):
            item["cpu_seconds_total"] = value
        else:
            item["rss_bytes"] = value
    return nodes


def _fetch_cluster_metrics(endpoint: str, insecure: bool) -> str:
    base = mc.normalize_endpoint(endpoint).rstrip("/")
    url = base + "/minio/v2/metrics/cluster"
    request = urllib.request.Request(
        url, headers={"User-Agent": "minio-sync-ui"}
    )
    kwargs = {"timeout": 5}
    if url.startswith("https://") and insecure:
        kwargs["context"] = ssl._create_unverified_context()
    with urllib.request.urlopen(request, **kwargs) as response:
        return response.read(4 * 1024 * 1024).decode("utf-8", "replace")


async def _collect_load(cluster: dict, sem: asyncio.Semaphore,
                        previous: dict | None = None) -> dict:
    info = dict(previous or {})
    info["updated_at"] = db.now()
    info["error"] = ""
    try:
        loop = asyncio.get_running_loop()
        async with sem:
            text = await loop.run_in_executor(
                None, _fetch_cluster_metrics,
                cluster["endpoint"], bool(cluster["insecure"]),
            )
        parsed = _parse_load_metrics(text)
        if not parsed:
            raise RuntimeError("метрики нагрузки не найдены")
        previous_nodes = {
            node.get("server"): node
            for node in (info.get("nodes") or [])
            if isinstance(node, dict)
        }
        previous_ts = float(info.get("collected_ts") or 0)
        now_ts = time.time()
        nodes = []
        for server in sorted(parsed):
            item = parsed[server]
            before = previous_nodes.get(server) or {}
            cpu_total = item.get("cpu_seconds_total")
            previous_cpu = before.get("cpu_seconds_total")
            cpu_pct = None
            if (cpu_total is not None and previous_cpu is not None
                    and previous_ts and now_ts > previous_ts):
                cpu_pct = round(max(
                    0.0,
                    (cpu_total - float(previous_cpu))
                    / (now_ts - previous_ts) * 100.0,
                ), 1)
            nodes.append({
                "server": server,
                "cpu_seconds_total": cpu_total,
                "cpu_pct": cpu_pct,
                "rss_bytes": item.get("rss_bytes"),
            })
        cpu_values = [
            node["cpu_pct"] for node in nodes
            if node.get("cpu_pct") is not None
        ]
        info["nodes"] = nodes
        info["collected_ts"] = now_ts
        info["total_cpu_pct"] = round(sum(cpu_values), 1) if cpu_values else None
        info["total_rss_bytes"] = sum(
            int(node.get("rss_bytes") or 0) for node in nodes
        )
    except Exception as exc:  # noqa: BLE001 - metrics must not break collection
        info["error"] = str(exc)[:400]
    return info


async def _collect_batch_jobs(cluster: dict, sem: asyncio.Semaphore,
                              previous: dict | None = None) -> dict:
    info = dict(previous or {})
    info["updated_at"] = db.now()
    info["error"] = ""
    try:
        async with sem:
            result = await mc.run_async(
                ["batch", "list", cluster["alias"]],
                insecure=bool(cluster["insecure"]),
                timeout=20,
            )
        if not result.ok:
            raise RuntimeError(result.error_message()[:300])
        data = result.data()
        jobs = []
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            jobs.append({
                "id": job.get("id") or "",
                "status": job.get("status") or "",
                "type": job.get("type") or "",
                "started": job.get("started") or "",
                "user": job.get("user") or "",
            })
        info["jobs"] = jobs
    except Exception as exc:  # noqa: BLE001 - batch metrics must not break collection
        info["error"] = str(exc)[:400]
    return info


async def refresh_batch_now(cluster_id: int) -> dict | None:
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (cluster_id,))
    if not cluster:
        return None
    try:
        snapshot = json.loads(cluster.get("snapshot_json") or "{}")
    except ValueError:
        snapshot = {}
    previous = snapshot.get("batch") or {}
    batch = await _collect_batch_jobs(cluster, asyncio.Semaphore(1), previous)
    update_snapshot_field(cluster_id, "batch", batch)
    _last_batch_refresh[int(cluster_id)] = time.time()
    return batch


async def refresh_load_now(cluster_id: int) -> dict | None:
    cluster = db.q1("SELECT * FROM clusters WHERE id=?", (cluster_id,))
    if not cluster:
        return None
    try:
        snapshot = json.loads(cluster.get("snapshot_json") or "{}")
    except ValueError:
        snapshot = {}
    previous = snapshot.get("load") or {}
    load = await _collect_load(cluster, asyncio.Semaphore(1), previous)
    update_snapshot_field(cluster_id, "load", load)
    _last_load_refresh[int(cluster_id)] = time.time()
    return load


# ------------------------------------------------------------------ clusters

async def _collect_cluster(cluster: dict, settings: dict, sem: asyncio.Semaphore,
                           clusters: dict, trust_empty: bool = False) -> None:
    alias = cluster["alias"]
    insecure = bool(cluster["insecure"])
    ts = db.now()
    async with sem:
        result = await mc.run_async(["admin", "info", alias], insecure=insecure, timeout=30)

    if not result.ok:
        message = result.error_message()[:2000]
        db.x(
            "UPDATE clusters SET status='offline', last_error=?, last_check_at=?, updated_at=?"
            " WHERE id=?",
            (message, ts, ts, cluster["id"]),
        )
        cluster.update(status="offline", last_error=message, last_check_at=ts)
        return

    parsed = mc.parse_admin_info(result.data())
    try:
        previous_snapshot = json.loads(cluster.get("snapshot_json") or "{}")
    except ValueError:
        previous_snapshot = {}
    snapshot = {
        "mode": parsed["mode"],
        "deployment_id": parsed["deployment_id"],
        "version": parsed["version"],
        "buckets_count": parsed["buckets_count"],
        "objects_count": parsed["objects_count"],
        "versions_count": parsed["versions_count"],
        "nodes": parsed["nodes"],
        "nodes_online": parsed["nodes_online"],
        "nodes_total": parsed["nodes_total"],
        "drives_online": parsed["drives_online"],
        "drives_total": parsed["drives_total"],
        "capacity": parsed["capacity"],
    }
    previous_scanner = previous_snapshot.get("scanner") or {}
    if time.time() - _last_scanner_refresh.get(cluster["id"], 0.0) >= SCANNER_REFRESH_SEC:
        _last_scanner_refresh[cluster["id"]] = time.time()
        snapshot["scanner"] = await _collect_scanner(
            cluster, sem, previous_scanner
        )
    else:
        snapshot["scanner"] = previous_scanner
    previous_heal = previous_snapshot.get("heal") or {}
    if time.time() - _last_heal_refresh.get(cluster["id"], 0.0) >= LOAD_REFRESH_SEC:
        _last_heal_refresh[cluster["id"]] = time.time()
        snapshot["heal"] = await heal.collect_status(
            cluster, sem, previous_heal
        )
    else:
        snapshot["heal"] = previous_heal
    previous_replication = previous_snapshot.get("replication") or {}
    if time.time() - _last_replication_refresh.get(cluster["id"], 0.0) >= SCANNER_REFRESH_SEC:
        _last_replication_refresh[cluster["id"]] = time.time()
        snapshot["replication"] = await _collect_replication_config(
            cluster, sem, previous_replication
        )
    else:
        snapshot["replication"] = previous_replication
    previous_load = previous_snapshot.get("load") or {}
    if time.time() - _last_load_refresh.get(cluster["id"], 0.0) >= LOAD_REFRESH_SEC:
        _last_load_refresh[cluster["id"]] = time.time()
        snapshot["load"] = await _collect_load(cluster, sem, previous_load)
    else:
        snapshot["load"] = previous_load
    previous_batch = previous_snapshot.get("batch") or {}
    if time.time() - _last_batch_refresh.get(cluster["id"], 0.0) >= LOAD_REFRESH_SEC:
        _last_batch_refresh[cluster["id"]] = time.time()
        snapshot["batch"] = await _collect_batch_jobs(
            cluster, sem, previous_batch
        )
    else:
        snapshot["batch"] = previous_batch
    with db._lock:
        snapshot = _merge_fresh_sides(cluster["id"], snapshot)
        db.x(
            "UPDATE clusters SET status='online', version=?, mode=?, last_error='',"
            " last_ok_at=?, last_check_at=?, snapshot_json=?, updated_at=? WHERE id=?",
            (parsed["version"], parsed["mode"], ts, ts, json.dumps(snapshot), ts, cluster["id"]),
        )
    db.x(
        "INSERT INTO cluster_samples(cluster_id, ts, used_bytes, free_bytes, total_bytes,"
        " objects, versions, buckets, nodes_online, nodes_total, drives_online, drives_total)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            cluster["id"], ts, parsed["capacity"]["used_bytes"],
            parsed["capacity"]["free_bytes"], parsed["capacity"]["total_bytes"],
            parsed["objects_count"], parsed["versions_count"], parsed["buckets_count"],
            parsed["nodes_online"], parsed["nodes_total"],
            parsed["drives_online"], parsed["drives_total"],
        ),
    )
    # Refresh in-memory row so discovery sees the fresh status/snapshot.
    cluster.update(
        status="online",
        version=parsed["version"],
        mode=parsed["mode"],
        snapshot_json=json.dumps(snapshot),
        last_ok_at=ts,
        last_check_at=ts,
    )

    last = _last_bucket_refresh.get(cluster["id"], 0.0)
    if time.time() - last >= max(10, int(settings["bucket_refresh_sec"])):
        _last_bucket_refresh[cluster["id"]] = time.time()
        await _collect_buckets(cluster, sem, clusters, trust_empty=trust_empty)


def _save_discovery_report(cluster: dict, report: dict) -> None:
    db.x(
        "INSERT INTO cluster_discovery(cluster_id, updated_at, report_json)"
        " VALUES(?,?,?) ON CONFLICT(cluster_id) DO UPDATE SET"
        " updated_at=excluded.updated_at, report_json=excluded.report_json",
        (cluster["id"], db.now(), json.dumps(report)),
    )


async def _collect_buckets(cluster: dict, sem: asyncio.Semaphore, clusters: dict,
                           trust_empty: bool = False) -> None:
    alias = cluster["alias"]
    insecure = bool(cluster["insecure"])
    report = {
        "scanned_at": db.now(),
        "buckets": 0,
        "rules_found": 0,
        "imported": 0,
        "updated": 0,
        "skipped": [],
        "errors": [],
        "site": {},
        "removed_groups": [],
    }
    report["site"] = await _discover_site(cluster, clusters, report)

    async with sem:
        listing = await mc.run_async(["ls", alias], insecure=insecure, timeout=25)
    if not listing.ok:
        report["errors"].append({"message": listing.error_message()[:500]})
        _save_discovery_report(cluster, report)
        return

    names = mc.parse_bucket_names(listing.lines)
    report["buckets"] = len(names)
    if not names:
        existing = db.q1(
            "SELECT COUNT(*) AS count FROM buckets WHERE cluster_id=?",
            (cluster["id"],),
        )
        if existing and int(existing["count"] or 0) > 0 and not trust_empty:
            streak = _empty_bucket_streak.get(cluster["id"], 0) + 1
            _empty_bucket_streak[cluster["id"]] = streak
            if streak < 3:
                report["errors"].append(
                    {"message": "список бакетов пуст — существующие записи сохранены"}
                )
                _save_discovery_report(cluster, report)
                return
        else:
            _empty_bucket_streak.pop(cluster["id"], None)
    else:
        _empty_bucket_streak.pop(cluster["id"], None)
    rows = []
    seen_ids: set[str] = set()
    exports_complete = True

    for name in names:
        async with sem:
            stat_result = await mc.run_async(
                ["stat", f"{alias}/{name}"], insecure=insecure, timeout=25
            )
        if not stat_result.ok:
            report["errors"].append(
                {"bucket": name, "message": stat_result.error_message()[:500]}
            )
            continue
        parsed = mc.parse_stat(stat_result.data())
        previous = db.q1(
            "SELECT size_bytes, objects, versions, delete_markers, updated_at,"
            " usage_changed_at FROM buckets"
            " WHERE cluster_id=? AND name=?",
            (cluster["id"], name),
        )
        streak_key = (cluster["id"], name)
        live_until = _live_stats_until.get(streak_key, 0.0)
        if live_until and time.time() < live_until and previous:
            parsed["size_bytes"] = int(previous["size_bytes"] or 0)
            parsed["objects"] = int(previous["objects"] or 0)
            parsed["versions"] = int(previous["versions"] or 0)
            parsed["delete_markers"] = int(previous["delete_markers"] or 0)
            _zero_usage_streak.pop(streak_key, None)
        elif (int(parsed["objects"] or 0) == 0
                and previous and int(previous["objects"] or 0) > 0):
            async with sem:
                retry = await mc.run_async(
                    ["stat", f"{alias}/{name}"], insecure=insecure, timeout=25
                )
            if retry.ok:
                retry_parsed = mc.parse_stat(retry.data())
                if int(retry_parsed["objects"] or 0) > 0:
                    parsed = retry_parsed
            if int(parsed["objects"] or 0) == 0:
                streak = _zero_usage_streak.get(streak_key, 0) + 1
                _zero_usage_streak[streak_key] = streak
                if streak < 3:
                    parsed["size_bytes"] = int(previous["size_bytes"] or 0)
                    parsed["objects"] = int(previous["objects"] or 0)
                    parsed["versions"] = int(previous["versions"] or 0)
                    parsed["delete_markers"] = int(previous["delete_markers"] or 0)
                    report["errors"].append(
                        {
                            "bucket": name,
                            "message": "usage вернул 0 — оставлены предыдущие значения",
                        }
                    )
                else:
                    _zero_usage_streak.pop(streak_key, None)
            else:
                _zero_usage_streak.pop(streak_key, None)
        else:
            _zero_usage_streak.pop(streak_key, None)

        async with sem:
            export_result = await mc.run_async(
                ["replicate", "export", f"{alias}/{name}"],
                insecure=insecure,
                timeout=25,
            )
        rules = []
        if export_result.ok:
            rules = mc.parse_replicate_export(export_result.data())
        elif "replication configuration not set" not in export_result.error_message().lower():
            exports_complete = False
            report["errors"].append(
                {"bucket": name, "message": export_result.error_message()[:500]}
            )

        report["rules_found"] += len(rules)
        if rules:
            async with sem:
                status_result = await mc.run_async(
                    ["replicate", "status", f"{alias}/{name}"],
                    insecure=insecure,
                    timeout=30,
                )
            targets = []
            if status_result.ok:
                targets = mc.parse_replicate_status(status_result.data())["targets"]
            else:
                report["errors"].append(
                    {"bucket": name, "message": status_result.error_message()[:500]}
                )
            _discover_bucket_rules(cluster, name, rules, targets, clusters, report)
            seen_ids.update(rule["id"] for rule in rules if rule["id"])

        now = db.now()
        changed = previous is None or any(
            int(previous[field] or 0) != int(parsed[field] or 0)
            for field in ("size_bytes", "objects", "versions", "delete_markers")
        )
        usage_changed_at = (
            now if changed
            else previous["usage_changed_at"] or previous["updated_at"] or now
        )
        rows.append(
            (
                cluster["id"], name, parsed["size_bytes"], parsed["objects"],
                parsed["versions"], parsed["delete_markers"], parsed["versioning"],
                len(rules), now, usage_changed_at,
            )
        )

    with db._lock:
        conn = db.connect()
        for row in rows:
            conn.execute(
                "INSERT INTO buckets(cluster_id, name, size_bytes, objects, versions,"
                " delete_markers, versioning, rules_count, updated_at, usage_changed_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(cluster_id, name) DO UPDATE SET"
                " size_bytes=excluded.size_bytes, objects=excluded.objects,"
                " versions=excluded.versions, delete_markers=excluded.delete_markers,"
                " versioning=excluded.versioning, rules_count=excluded.rules_count,"
                " updated_at=excluded.updated_at,"
                " usage_changed_at=excluded.usage_changed_at",
                row,
            )
        if names:
            placeholders = ",".join("?" for _ in names)
            conn.execute(
                f"DELETE FROM buckets WHERE cluster_id=? AND name NOT IN ({placeholders})",
                [cluster["id"], *names],
            )
        else:
            conn.execute("DELETE FROM buckets WHERE cluster_id=?", (cluster["id"],))
        conn.commit()

    if exports_complete:
        _mark_missing_rules(cluster["id"], seen_ids)
    report["exports_complete"] = exports_complete
    _save_discovery_report(cluster, report)


_dns_cache: dict[str, tuple[float, set]] = {}


def _resolve_ips(host: str) -> set:
    if not host:
        return set()
    now = time.time()
    cached = _dns_cache.get(host)
    if cached and now - cached[0] < 300:
        return cached[1]
    try:
        ips = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except OSError:
        ips = set()
    _dns_cache[host] = (now, ips)
    return ips


def _hosts_equal(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    return bool(_resolve_ips(left) & _resolve_ips(right))


def _deployment_of(cluster: dict) -> str:
    try:
        return (json.loads(cluster.get("snapshot_json") or "{}").get("deployment_id")
                or "")
    except ValueError:
        return ""


def _match_cluster_by_deployment(deployment_id: str, clusters: dict):
    if not deployment_id:
        return None
    for cluster in clusters.values():
        if _deployment_of(cluster) == deployment_id:
            return cluster
    return None


def _match_cluster_by_endpoint(endpoint: str, clusters: dict):
    host = mc.endpoint_host(endpoint)
    if not host:
        return None
    for cluster in clusters.values():
        if _hosts_equal(mc.endpoint_host(cluster["endpoint"]), host):
            return cluster
    return None


def _deployment_from_arn(arn: str) -> str:
    parts = (arn or "").split(":")
    return parts[4] if len(parts) > 4 else ""


def _owner_cluster_ids(group: dict) -> tuple:
    return group["source_cluster_id"], group["target_cluster_id"]


def _discover_bucket_rules(cluster: dict, bucket: str, rules: list, targets: list,
                           clusters: dict, report: dict) -> None:
    ts = db.now()
    for rule in rules:
        rule_id = rule["id"]
        if not rule_id:
            report["skipped"].append({"bucket": bucket, "reason": "правило без ID"})
            continue
        if rule_id.startswith("site-repl-"):
            report["skipped"].append(
                {"bucket": bucket, "rule_id": rule_id,
                 "reason": "внутреннее правило site replication"}
            )
            continue
        try:
            existing = db.q1(
                "SELECT r.* FROM scheme_rules r JOIN scheme_groups g ON g.id=r.group_id"
                " WHERE r.rule_id=? AND r.bucket=? AND"
                " ((r.owner='a' AND g.source_cluster_id=?)"
                "  OR (r.owner='b' AND g.target_cluster_id=?)) LIMIT 1",
                (rule_id, bucket, cluster["id"], cluster["id"]),
            )
            target = None
            for item in targets:
                if item.get("arn") == rule["arn"]:
                    target = item
                    break
            target_bucket = (target or {}).get("bucket") or bucket
            target_deployment = _deployment_from_arn(rule["arn"])
            target_cluster = (
                _match_cluster_by_deployment(target_deployment, clusters)
                or _match_cluster_by_endpoint((target or {}).get("endpoint") or "", clusters)
            )
            target_id = target_cluster["id"] if target_cluster else None
            target_endpoint = (
                (target or {}).get("endpoint")
                or (target_cluster["endpoint"] if target_cluster else "")
            )
            if target_id is None:
                report["skipped"].append(
                    {
                        "bucket": bucket,
                        "rule_id": rule_id,
                        "reason": "цель не подключена в UI — схема не импортируется",
                    }
                )
                continue

            if existing:
                db.x(
                    "UPDATE scheme_rules SET remote_bucket=?, arn=?, priority=?,"
                    " flags_json=?, prefix=?, tags=?, storage_class=?, enabled=?,"
                    " missing=0, updated_at=? WHERE id=?",
                    (
                        target_bucket, rule["arn"], int(rule["priority"]),
                        json.dumps(rule["flags"]), rule["prefix"], rule["tags"],
                        rule["storage_class"], 1 if rule["status"] == "Enabled" else 0,
                        ts, existing["id"],
                    ),
                )
                if target_id:
                    db.x(
                        "UPDATE scheme_groups SET target_cluster_id="
                        "COALESCE(target_cluster_id, ?),"
                        " target_endpoint=CASE WHEN target_endpoint='' THEN ?"
                        " ELSE target_endpoint END, updated_at=? WHERE id=?",
                        (target_id, target_endpoint, ts, existing["group_id"]),
                    )
                report["updated"] += 1
                continue

            group = None
            if target_id is not None:
                group = db.q1(
                    "SELECT * FROM scheme_groups WHERE type='bucket' AND"
                    " source_cluster_id=? AND target_cluster_id=?"
                    " ORDER BY id LIMIT 1",
                    (cluster["id"], target_id),
                )
            if group is None:
                group = db.q1(
                    "SELECT * FROM scheme_groups WHERE type='bucket' AND"
                    " source_cluster_id=? AND target_cluster_id IS NULL"
                    " AND target_endpoint=? ORDER BY id LIMIT 1",
                    (cluster["id"], target_endpoint),
                )
            if group is None:
                group_id = db.x(
                    "INSERT INTO scheme_groups(name, type, source_cluster_id,"
                    " target_cluster_id, target_endpoint, direction, sites_json,"
                    " replicate_ilm_expiry, enabled, status_json, last_error,"
                    " created_at, updated_at)"
                    " VALUES('', 'bucket', ?, ?, ?, 'one_way', '[]', 0, 1,"
                    " '{}', '', ?, ?)",
                    (cluster["id"], target_id, target_endpoint, ts, ts),
                )
            else:
                group_id = group["id"]

            db.x(
                "INSERT INTO scheme_rules(group_id, bucket, remote_bucket, owner,"
                " rule_id, arn, priority, flags_json, prefix, tags, storage_class,"
                " bandwidth, sync_mode, enabled, missing, status_json, last_error,"
                " created_at, updated_at)"
                " VALUES(?,?,?,'a',?,?,?,?,?,?,?,'',0,?,0,'{}','',?,?)",
                (
                    group_id, bucket, target_bucket, rule_id, rule["arn"],
                    int(rule["priority"]), json.dumps(rule["flags"]), rule["prefix"],
                    rule["tags"], rule["storage_class"],
                    1 if rule["status"] == "Enabled" else 0, ts, ts,
                ),
            )
            report["imported"] += 1
        except Exception as exc:  # noqa: BLE001 - one bad rule must not stop discovery
            log.exception("discovery failed for %s/%s", bucket, rule_id)
            report["errors"].append(
                {"bucket": bucket, "rule_id": rule_id, "message": str(exc)[:500]}
            )


def _mark_missing_rules(cluster_id: int, seen_ids: set) -> None:
    rows = db.q(
        "SELECT r.id, r.rule_id, r.owner, g.source_cluster_id, g.target_cluster_id"
        " FROM scheme_rules r JOIN scheme_groups g ON g.id=r.group_id"
    )
    ts = db.now()
    for row in rows:
        if (row["rule_id"] or "").startswith("site-repl-"):
            continue
        owner_cluster = (row["source_cluster_id"] if row["owner"] == "a"
                         else row["target_cluster_id"])
        if owner_cluster != cluster_id:
            continue
        db.x(
            "UPDATE scheme_rules SET missing=? , updated_at=? WHERE id=?",
            (0 if row["rule_id"] in seen_ids else 1, ts, row["id"]),
        )


# ------------------------------------------------------------------ site discovery

def _drop_site_repl_bucket_groups(cluster_ids: set) -> list:
    removed = []
    for group in db.q("SELECT * FROM scheme_groups WHERE type='bucket'"):
        if (group["source_cluster_id"] not in cluster_ids
                and group["target_cluster_id"] not in cluster_ids):
            continue
        rules = db.q("SELECT * FROM scheme_rules WHERE group_id=?", (group["id"],))
        if not rules:
            continue
        if all((rule["rule_id"] or "").startswith("site-repl-") for rule in rules):
            db.x("DELETE FROM scheme_rules WHERE group_id=?", (group["id"],))
            db.x("DELETE FROM group_samples WHERE group_id=?", (group["id"],))
            db.x("DELETE FROM scheme_groups WHERE id=?", (group["id"],))
            removed.append(group["id"])
    return removed


async def _discover_site(cluster: dict, clusters: dict, report: dict) -> dict:
    result = await mc.run_async(
        ["admin", "replicate", "info", cluster["alias"]],
        insecure=bool(cluster["insecure"]),
        timeout=20,
    )
    if not result.ok:
        message = result.error_message()
        if "not configured" in message.lower() or "not enabled" in message.lower():
            return {"enabled": False}
        report["errors"].append({"message": f"site info: {message[:400]}"})
        return {"enabled": False, "error": message[:400]}
    info = mc.parse_site_info(result.data())
    if not info["enabled"] or not info["sites"]:
        return {"enabled": False}

    mapped_ids = []
    deployment_ids = set()
    for site in info["sites"]:
        deployment_ids.add(site["deployment_id"])
        matched = (
            _match_cluster_by_endpoint(site["endpoint"], clusters)
            or _match_cluster_by_deployment(site["deployment_id"], clusters)
        )
        if matched:
            mapped_ids.append(matched["id"])
    unique_mapped = set(mapped_ids)
    if len(unique_mapped) < 2:
        report["skipped"].append(
            {"reason": "site replication: сайты не сопоставлены с кластерами"}
        )
        return {"enabled": True, "mapped": len(unique_mapped), "sites": len(info["sites"])}
    if len(unique_mapped) != len(info["sites"]):
        report["skipped"].append(
            {
                "reason": "site replication: не все сайты подключены в UI — "
                          "схема не импортируется",
                "sites": len(info["sites"]),
                "mapped": len(unique_mapped),
            }
        )
        return {"enabled": True, "mapped": len(unique_mapped), "sites": len(info["sites"])}

    found = None
    for group in db.q("SELECT * FROM scheme_groups WHERE type='site'"):
        site_ids = set(json.loads(group["sites_json"] or "[]"))
        status = json.loads(group["status_json"] or "{}")
        status_devs = {
            site.get("deployment_id")
            for site in status.get("sites", [])
            if site.get("deployment_id")
        }
        if (site_ids & set(mapped_ids)) or (status_devs & deployment_ids):
            found = group
            break

    ts = db.now()
    if found:
        site_ids = sorted(set(json.loads(found["sites_json"] or "[]")) | set(mapped_ids))
        if site_ids != json.loads(found["sites_json"] or "[]"):
            db.x(
                "UPDATE scheme_groups SET sites_json=?, updated_at=? WHERE id=?",
                (json.dumps(site_ids), ts, found["id"]),
            )
        group_id = found["id"]
    else:
        site_ids = sorted(set(mapped_ids))
        group_id = db.x(
            "INSERT INTO scheme_groups(name, type, source_cluster_id, target_cluster_id,"
            " target_endpoint, direction, sites_json, replicate_ilm_expiry, enabled,"
            " status_json, last_error, created_at, updated_at)"
            " VALUES('', 'site', ?, NULL, '', 'both', ?, ?, 1, '{}', '', ?, ?)",
            (
                cluster["id"], json.dumps(site_ids),
                1 if any(site["replicate_ilm_expiry"] for site in info["sites"]) else 0,
                ts, ts,
            ),
        )

    removed = _drop_site_repl_bucket_groups(set(site_ids))
    report["removed_groups"].extend(removed)
    return {
        "enabled": True,
        "group_id": group_id,
        "sites": len(info["sites"]),
        "mapped": len(mapped_ids),
        "removed_groups": removed,
    }


# ------------------------------------------------------------------ groups

async def _collect_group(group: dict, clusters: dict) -> None:
    if group["type"] == "site":
        await _collect_site_group(group, clusters)
    else:
        await _collect_bucket_group(group, clusters)


def _rule_target(rule: dict, targets: list, target_cluster) -> dict:
    if rule["arn"]:
        for target in targets:
            if target.get("arn") == rule["arn"]:
                return target
    if target_cluster:
        host = mc.endpoint_host(target_cluster["endpoint"])
        for target in targets:
            if mc.endpoint_host(target.get("endpoint") or "") == host:
                return target
    return None


def _rule_target_transfer(status: dict, target: dict) -> dict:
    transfers = status.get("per_target_transfer") or {}
    if not isinstance(transfers, dict) or not target:
        return {}
    arn = str(target.get("arn") or "")
    if arn and arn in transfers:
        return transfers[arn] or {}
    if arn:
        for key, value in transfers.items():
            key_text = str(key)
            if key_text and (arn.endswith(key_text) or key_text.endswith(arn)):
                return value or {}
    return {}


def _site_lag_objects(cluster_ids: list) -> int:
    ids = []
    for cluster_id in cluster_ids:
        try:
            cluster_id = int(cluster_id)
        except (TypeError, ValueError):
            continue
        if cluster_id not in ids:
            ids.append(cluster_id)
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    rows = db.q(
        f"SELECT cluster_id, name, objects FROM buckets"
        f" WHERE cluster_id IN ({placeholders})",
        ids,
    )
    per_site = {cluster_id: {} for cluster_id in ids}
    names = set()
    for row in rows:
        per_site[row["cluster_id"]][row["name"]] = int(row["objects"] or 0)
        names.add(row["name"])
    total = 0
    for name in names:
        counts = [per_site[cluster_id].get(name, 0) for cluster_id in ids]
        total += max(counts) - min(counts)
    return total


def _bucket_lag_objects(rules: list, source: dict | None, target: dict | None) -> int:
    total = 0
    seen = set()
    for rule in rules:
        owner = source if rule["owner"] == "a" else target
        remote = target if rule["owner"] == "a" else source
        if not owner:
            continue
        remote_bucket = rule["remote_bucket"] or rule["bucket"]
        key = (
            owner["id"], rule["bucket"],
            remote["id"] if remote else None, remote_bucket,
        )
        if key in seen:
            continue
        seen.add(key)
        source_row = db.q1(
            "SELECT objects FROM buckets WHERE cluster_id=? AND name=?",
            (owner["id"], rule["bucket"]),
        )
        target_row = (
            db.q1(
                "SELECT objects FROM buckets WHERE cluster_id=? AND name=?",
                (remote["id"], remote_bucket),
            )
            if remote else None
        )
        source_objects = int(source_row["objects"] or 0) if source_row else 0
        target_objects = int(target_row["objects"] or 0) if target_row else 0
        total += max(0, source_objects - target_objects)
    return total


def _previous_group_sample(group_id: int) -> dict:
    row = db.q1(
        "SELECT data_json FROM group_samples WHERE group_id=? ORDER BY ts DESC LIMIT 1",
        (group_id,),
    )
    if not row:
        return {}
    try:
        return json.loads(row["data_json"] or "{}")
    except ValueError:
        return {}


def _merge_bucket_status(buckets: dict, bucket: str, status: dict) -> None:
    existing = buckets.get(bucket)
    if not existing:
        buckets[bucket] = status
        return
    for key in ("pending_bytes", "pending_count", "rate_bps", "replicated_bytes",
                "replicated_count", "failed_bytes", "failed_count",
                "failed_bytes_total", "failed_total_count", "active_workers",
                "queue_retries_last_hour", "queue_retries_total",
                "queue_errors_last_hour", "queue_errors_total",
                "mrf_failed_last5min", "mrf_dropped_count", "mrf_dropped_bytes"):
        existing[key] = existing.get(key, 0) + status.get(key, 0)
    existing["targets"].extend(status.get("targets") or [])
    existing["rules"].extend(status.get("rules") or [])
    messages = [
        message for message in (existing.get("last_error"), status.get("last_error"))
        if message
    ]
    existing["last_error"] = " | ".join(dict.fromkeys(messages))


async def _collect_bucket_group(group: dict, clusters: dict) -> None:
    rules = db.q("SELECT * FROM scheme_rules WHERE group_id=? ORDER BY bucket, owner, priority",
                 (group["id"],))
    if not rules:
        return
    source = clusters.get(group["source_cluster_id"])
    target = clusters.get(group["target_cluster_id"]) if group["target_cluster_id"] else None
    ts = db.now()
    buckets: dict[str, dict] = {}
    errors: list[str] = []
    resyncs: list[dict] = []

    pairs = sorted({(rule["owner"], rule["bucket"]) for rule in rules})
    for owner_side, bucket in pairs:
        owner = source if owner_side == "a" else target
        pair_rules = [r for r in rules if r["owner"] == owner_side and r["bucket"] == bucket]
        if not owner:
            message = f"{bucket}: кластер-владелец правила не подключён"
            errors.append(message)
            for rule in pair_rules:
                db.x("UPDATE scheme_rules SET last_error=?, updated_at=? WHERE id=?",
                     (message, ts, rule["id"]))
            _merge_bucket_status(buckets, bucket, {
                "bucket": bucket, "pending_bytes": 0, "pending_count": 0, "rate_bps": 0,
                "replicated_bytes": 0, "replicated_count": 0, "failed_bytes": 0,
                "failed_count": 0, "targets": [], "rules": [], "last_error": message,
            })
            continue

        path = f"{owner['alias']}/{bucket}"
        result = await mc.run_async(
            ["replicate", "status", path], insecure=bool(owner["insecure"]), timeout=30
        )
        if not result.ok:
            message = f"{bucket}: {result.error_message()[:400]}"
            errors.append(message)
            for rule in pair_rules:
                db.x("UPDATE scheme_rules SET last_error=?, updated_at=? WHERE id=?",
                     (message, ts, rule["id"]))
            _merge_bucket_status(buckets, bucket, {
                "bucket": bucket, "pending_bytes": 0, "pending_count": 0, "rate_bps": 0,
                "replicated_bytes": 0, "replicated_count": 0, "failed_bytes": 0,
                "failed_count": 0, "targets": [], "rules": [], "last_error": message,
            })
            continue

        status = mc.parse_replicate_status(result.data())
        bucket_status = {
            "bucket": bucket,
            "pending_bytes": status["pending_bytes"],
            "pending_count": status["pending_count"],
            "rate_bps": status["rate_bps"],
            "replicated_bytes": 0,
            "replicated_count": 0,
            "failed_bytes": status["failed_bytes"],
            "failed_count": status["failed_count"],
            "failed_bytes_total": status["failed_bytes_total"],
            "failed_total_count": status["failed_total_count"],
            "active_workers": status.get("active_workers", 0),
            "queue_retries_last_hour": status.get("queue_retries_last_hour", 0),
            "queue_retries_total": status.get("queue_retries_total", 0),
            "queue_errors_last_hour": status.get("queue_errors_last_hour", 0),
            "queue_errors_total": status.get("queue_errors_total", 0),
            "mrf_failed_last5min": status.get("mrf_failed_last5min", 0),
            "mrf_dropped_count": status.get("mrf_dropped_count", 0),
            "mrf_dropped_bytes": status.get("mrf_dropped_bytes", 0),
            "targets": status["targets"],
            "rules": [],
            "last_error": "",
        }

        resync_result = await mc.run_async(
            ["replicate", "resync", "status", path],
            insecure=bool(owner["insecure"]),
            timeout=25,
        )
        if resync_result.ok:
            resync = mc.parse_resync(resync_result.data())
            if resync["active"]:
                bucket_stats = db.q1(
                    "SELECT objects, size_bytes FROM buckets"
                    " WHERE cluster_id=? AND name=?",
                    (owner["id"], bucket),
                )
                resyncs.append({
                    "bucket": bucket,
                    "owner": owner_side,
                    "total_objects": int(bucket_stats["objects"] or 0) if bucket_stats else 0,
                    "total_bytes": int(bucket_stats["size_bytes"] or 0) if bucket_stats else 0,
                    "info": resync["running"],
                })

        for rule in pair_rules:
            matched = _rule_target(rule, status["targets"], target)
            if not matched:
                message = "правило не найдено на цели"
                bucket_status["rules"].append(
                    {"rule_id": rule["rule_id"], "owner": rule["owner"], "status": "missing"}
                )
                db.x(
                    "UPDATE scheme_rules SET missing=1, last_error=?, updated_at=? WHERE id=?",
                    (message, ts, rule["id"]),
                )
                continue
            per_target = status["per_target"].get(matched["arn"]) or {}
            bucket_status["replicated_bytes"] += int(per_target.get("replicated_bytes") or 0)
            bucket_status["replicated_count"] += int(per_target.get("replicated_count") or 0)
            if matched.get("state") == "offline":
                errors.append(f"{bucket}: цель {matched.get('endpoint')} недоступна")
            transfer = _rule_target_transfer(status, matched)
            rule_status = {
                "arn": matched.get("arn"),
                "endpoint": matched.get("endpoint"),
                "target_bucket": matched.get("bucket") or "",
                "online": matched.get("online"),
                "state": matched.get("state"),
                "last_online": matched.get("last_online") or "",
                "offline_count": int(matched.get("offline_count") or 0),
                "latency_ms": matched.get("latency_ms", 0),
                "latency_curr_ms": matched.get("latency_curr_ms", 0),
                "latency_max_ms": matched.get("latency_max_ms", 0),
                "replicated_count": per_target.get("replicated_count", 0),
                "replicated_bytes": per_target.get("replicated_bytes", 0),
                "failed_count": per_target.get("failed_count", 0),
                "failed_bytes": per_target.get("failed_bytes", 0),
                "failed_total_count": per_target.get("failed_total_count", 0),
                "failed_bytes_total": per_target.get("failed_bytes_total", 0),
                "rate_bps": float(transfer.get("curr_rate") or 0),
                "avg_rate_bps": float(transfer.get("avg_rate") or 0),
                "peak_rate_bps": float(transfer.get("peak_rate") or 0),
                "updated_at": ts,
            }
            bucket_status["rules"].append(
                {"rule_id": rule["rule_id"], "owner": rule["owner"], "status": "ok"}
            )
            db.x(
                "UPDATE scheme_rules SET status_json=?, missing=0, last_error='', updated_at=?"
                " WHERE id=?",
                (json.dumps(rule_status), ts, rule["id"]),
            )
        _merge_bucket_status(buckets, bucket, bucket_status)

    sum_keys = (
        "pending_bytes", "pending_count", "failed_bytes", "failed_count",
        "failed_bytes_total", "failed_total_count", "replicated_bytes",
        "replicated_count", "rate_bps", "active_workers",
        "queue_retries_last_hour", "queue_retries_total",
        "queue_errors_last_hour", "queue_errors_total",
        "mrf_failed_last5min", "mrf_dropped_count", "mrf_dropped_bytes",
    )
    aggregate = {
        **{key: 0 for key in sum_keys},
        "latency_ms": 0.0, "targets": [], "buckets": list(buckets.values()),
        "resync": resyncs,
    }
    target_map = {}
    for bucket_status in buckets.values():
        for key in sum_keys:
            bucket_status.setdefault(key, 0)
            aggregate[key] += bucket_status[key]
        for target_item in bucket_status["targets"]:
            target_map[target_item.get("arn")] = target_item
    aggregate["targets"] = list(target_map.values())
    aggregate["latency_ms"] = round(max(
        (float(target.get("latency_ms") or 0) for target in aggregate["targets"]),
        default=0,
    ), 2)
    aggregate["rules"] = [
        {"rule_id": r["rule_id"], "bucket": r["bucket"], "owner": r["owner"],
         "missing": bool(r["missing"])}
        for r in rules
    ]
    aggregate["updated_at"] = ts

    target_cluster_online = target is None or target.get("status") == "online"
    all_online = all(
        target_item.get("state") != "offline" for target_item in aggregate["targets"]
    ) and not errors and target_cluster_online
    aggregate["target_online"] = 1 if all_online else 0
    last_error = " | ".join(dict.fromkeys(errors))[:2000]
    enabled = 1 if all(int(rule["enabled"]) for rule in rules) else 0

    db.x(
        "UPDATE scheme_groups SET status_json=?, last_error=?, enabled=?, updated_at=?"
        " WHERE id=?",
        (json.dumps(aggregate), last_error, enabled, ts, group["id"]),
    )
    previous_sample = _previous_group_sample(group["id"])
    reset_guard = (
        int(previous_sample.get("replicated_count") or 0) > 0
        and int(aggregate["replicated_count"] or 0) == 0
    )
    if reset_guard:
        log.warning(
            "group %s: replica count reset to 0, sample skipped",
            group["id"],
        )
    if not errors and not reset_guard:
        db.x(
            "INSERT INTO group_samples(group_id, ts, data_json) VALUES(?,?,?)",
            (group["id"], ts, json.dumps({
                "pending_bytes": aggregate["pending_bytes"],
                "pending_count": aggregate["pending_count"],
                "failed_bytes": aggregate["failed_bytes"],
                "failed_count": aggregate["failed_count"],
                "replicated_bytes": aggregate["replicated_bytes"],
                "replicated_count": aggregate["replicated_count"],
                "rate_bps": aggregate["rate_bps"],
                "latency_ms": aggregate["latency_ms"],
                "lag_objects": _bucket_lag_objects(rules, source, target),
                "target_online": aggregate["target_online"],
            })),
        )


async def _collect_site_group(group: dict, clusters: dict) -> None:
    ts = db.now()
    site_ids = json.loads(group["sites_json"] or "[]")
    candidates = [group["source_cluster_id"], *site_ids]
    site_clusters = []
    seen = set()
    for cluster_id in candidates:
        cluster = clusters.get(cluster_id)
        if cluster and cluster["id"] not in seen:
            seen.add(cluster["id"])
            site_clusters.append(cluster)
    online_clusters = [cluster for cluster in site_clusters
                       if cluster["status"] == "online"]
    if not online_clusters:
        message = "нет доступного сайта для опроса"
        db.x("UPDATE scheme_groups SET last_error=?, updated_at=? WHERE id=?",
             (message, ts, group["id"]))
        return

    info_cluster = online_clusters[0]
    info_result = await mc.run_async(
        ["admin", "replicate", "info", info_cluster["alias"]],
        insecure=bool(info_cluster["insecure"]),
        timeout=25,
    )

    errors = []
    if not info_result.ok:
        errors.append(info_result.error_message()[:400])
    info = mc.parse_site_info(info_result.data()) if info_result.ok else {
        "enabled": False, "name": "", "sites": []
    }
    info_error = info_result.error_message().lower() if not info_result.ok else ""
    if (info_result.ok and not info.get("enabled")) or (
            "not configured" in info_error or "not enabled" in info_error):
        db.x("DELETE FROM group_samples WHERE group_id=?", (group["id"],))
        db.x("DELETE FROM scheme_groups WHERE id=?", (group["id"],))
        return

    statuses = []
    for cluster in online_clusters:
        result = await mc.run_async(
            ["admin", "replicate", "status", cluster["alias"]],
            insecure=bool(cluster["insecure"]),
            timeout=30,
        )
        if result.ok:
            statuses.append((cluster, mc.parse_site_status(result.data())))
        else:
            errors.append(f"{cluster['name']}: {result.error_message()[:300]}")

    if statuses:
        def metric_max(key: str) -> int:
            return max(
                int((parsed.get("metrics") or {}).get(key) or 0)
                for _, parsed in statuses
            )

        def metric_sum(key: str) -> int:
            return sum(
                int((parsed.get("metrics") or {}).get(key) or 0)
                for _, parsed in statuses
            )

        metrics = {
            "pending_count": metric_max("pending_count"),
            "pending_bytes": metric_max("pending_bytes"),
            "replica_count": metric_max("replica_count"),
            "replica_bytes": metric_max("replica_bytes"),
            "errors_total": metric_max("errors_total"),
            "errors_last_hour": metric_max("errors_last_hour"),
            "failed_count": metric_sum("failed_count"),
            "failed_bytes": metric_sum("failed_bytes"),
            "failed_total_count": metric_sum("failed_total_count"),
            "failed_bytes_total": metric_sum("failed_bytes_total"),
            "retries_total": metric_max("retries_total"),
            "uptime": metric_max("uptime"),
            "rate_bps": metric_sum("rate_bps"),
            "latency_ms": round(max(
                float((parsed.get("metrics") or {}).get("latency_ms") or 0)
                for _, parsed in statuses
            ), 2),
        }
        stats_by_site = {}
        metrics_by_site = []
        for cluster, parsed in statuses:
            stats_by_site.update(parsed.get("stats_by_site") or {})
            metrics_by_site.append(
                {
                    "cluster_id": cluster["id"],
                    "name": cluster["name"],
                    "metrics": parsed.get("metrics") or {},
                }
            )
        parsed_status = statuses[0][1]
        parsed_status["stats_by_site"] = stats_by_site
        parsed_status["metrics"] = metrics
        parsed_status["metrics_by_site"] = metrics_by_site
        parsed_status["buckets_total"] = max(
            int(parsed.get("buckets_total") or 0) for _, parsed in statuses
        )
        parsed_status["replicated_buckets"] = max(
            int(parsed.get("replicated_buckets") or 0) for _, parsed in statuses
        )
        parsed_status["iam_total"] = max(
            int(parsed.get("iam_total") or 0) for _, parsed in statuses
        )
        parsed_status["iam_replicated"] = max(
            int(parsed.get("iam_replicated") or 0) for _, parsed in statuses
        )
        site_status = parsed_status
    else:
        metrics = {}
        site_status = {
            "enabled": False, "sites": [], "stats_by_site": {},
            "metrics": {}, "metrics_by_site": [], "buckets_total": 0,
            "replicated_buckets": 0, "iam_total": 0, "iam_replicated": 0,
        }

    if not info["sites"] and statuses:
        info["sites"] = [
            {
                "name": site.get("name") or "",
                "endpoint": site.get("endpoint") or "",
                "deployment_id": site.get("deployment_id") or "",
                "replicate_ilm_expiry": bool(site.get("replicate_ilm_expiry")),
            }
            for site in statuses[0][1].get("sites", [])
        ]

    sites = []
    for site in info["sites"]:
        matched = (
            _match_cluster_by_endpoint(site["endpoint"], clusters)
            or _match_cluster_by_deployment(site.get("deployment_id"), clusters)
        )
        sites.append(
            {
                **site,
                "cluster_id": matched["id"] if matched else None,
                "online": (matched["status"] == "online") if matched else None,
                "stats": (site_status.get("stats_by_site") or {}).get(
                    site["deployment_id"], {}
                ),
            }
        )
    sites_online = sum(1 for site in sites if site["online"] is True)
    status = {
        "enabled": bool(info.get("enabled")),
        "sites": sites,
        "metrics": metrics,
        "metrics_by_site": site_status.get("metrics_by_site", []),
        "buckets_total": site_status.get("buckets_total", 0),
        "replicated_buckets": site_status.get("replicated_buckets", 0),
        "iam_total": site_status.get("iam_total", 0),
        "iam_replicated": site_status.get("iam_replicated", 0),
        "sites_online": sites_online,
        "sites_total": len(sites),
        "updated_at": ts,
    }
    if not info.get("enabled") and not errors:
        errors.append("site replication не включена")
    last_error = " | ".join(dict.fromkeys(errors))[:2000]
    enabled = 1 if status["enabled"] else 0
    db.x(
        "UPDATE scheme_groups SET status_json=?, last_error=?, enabled=?, updated_at=?"
        " WHERE id=?",
        (json.dumps(status), last_error, enabled, ts, group["id"]),
    )
    previous_sample = _previous_group_sample(group["id"])
    reset_guard = (
        int(previous_sample.get("replicated_count") or 0) > 0
        and int(metrics.get("replica_count") or 0) == 0
    )
    if reset_guard:
        log.warning(
            "group %s: site replica count reset to 0, sample skipped",
            group["id"],
        )
    if (not errors and statuses
            and len(statuses) == len(online_clusters)
            and sites_online == len(sites)
            and not reset_guard):
        db.x(
            "INSERT INTO group_samples(group_id, ts, data_json) VALUES(?,?,?)",
            (group["id"], ts, json.dumps({
                "pending_bytes": metrics.get("pending_bytes", 0),
                "pending_count": metrics.get("pending_count", 0),
                "failed_bytes": metrics.get("failed_bytes", 0),
                "failed_count": (int(metrics.get("errors_last_hour") or 0)
                                 + int(metrics.get("failed_count") or 0)),
                "replicated_bytes": metrics.get("replica_bytes", 0),
                "replicated_count": metrics.get("replica_count", 0),
                "rate_bps": metrics.get("rate_bps", 0),
                "latency_ms": metrics.get("latency_ms", 0),
                "lag_objects": _site_lag_objects(
                    [group["source_cluster_id"], *site_ids]
                ),
                "target_online": 1 if sites_online == len(sites) else 0,
                "sites_online": sites_online,
                "sites_total": len(sites),
                "buckets_total": status["buckets_total"],
                "replicated_buckets": status["replicated_buckets"],
            })),
        )
