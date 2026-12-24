import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config, db, security


class McError(RuntimeError):
    pass


@dataclass
class McResult:
    rc: int
    stdout: str = ""
    stderr: str = ""
    lines: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.rc == 0 and not self.has_error

    @property
    def has_error(self) -> bool:
        return any(
            isinstance(line, dict) and line.get("status") == "error" for line in self.lines
        )

    def error_message(self) -> str:
        for line in reversed(self.lines):
            if isinstance(line, dict) and line.get("status") == "error":
                err = line.get("error") or {}
                message = err.get("message") or err.get("Message") or ""
                cause = err.get("cause") or {}
                cause_message = cause.get("message") or cause.get("Message")
                if not cause_message:
                    nested = cause.get("error") or {}
                    cause_message = nested.get("message") or nested.get("Message")
                if cause_message and cause_message != message:
                    return f"{message}: {cause_message}" if message else str(cause_message)
                if message:
                    return str(message)
        text = (self.stderr or self.stdout or "").strip()
        if text:
            return text.splitlines()[-1]
        return f"mc завершился с кодом {self.rc}"

    def data(self):
        for line in reversed(self.lines):
            if isinstance(line, dict) and line.get("status") != "error":
                return line
        return {}


# ------------------------------------------------------------------ config

def normalize_endpoint(endpoint: str) -> str:
    endpoint = (endpoint or "").strip().rstrip("/")
    if not endpoint:
        return ""
    if "://" not in endpoint:
        endpoint = "http://" + endpoint
    return endpoint


def endpoint_host(endpoint: str) -> str:
    value = normalize_endpoint(endpoint).split("://", 1)[-1]
    value = value.split("/", 1)[0]
    return value.rsplit(":", 1)[0].lower()


def _parse_lines(text: str) -> list:
    out = []
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            out.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return out


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith("MC_")}


def _base_cmd(insecure: bool, config_dir=None) -> list:
    cmd = [
        config.MC_BIN,
        "--config-dir",
        str(config_dir or config.MC_CONFIG_DIR),
        "--no-color",
        "--disable-pager",
    ]
    if insecure:
        cmd.append("--insecure")
    return cmd


def run(args: list, insecure: bool = False, timeout: int = 25, config_dir=None,
        input_text=None) -> McResult:
    cmd = _base_cmd(insecure, config_dir) + list(args) + ["--json"]
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=_clean_env(),
        )
        return McResult(proc.returncode, proc.stdout, proc.stderr, _parse_lines(proc.stdout))
    except subprocess.TimeoutExpired:
        return McResult(124, "", "таймаут выполнения mc", [])
    except FileNotFoundError as exc:
        raise McError("Бинарник mc не найден в контейнере") from exc


def run_partial(args: list, insecure: bool = False, timeout: float = 2.0,
                config_dir=None) -> McResult:
    """Run a streaming mc command briefly and return JSON lines received."""
    cmd = _base_cmd(insecure, config_dir) + list(args) + ["--json"]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            env=_clean_env(),
        )
    except FileNotFoundError as exc:
        raise McError("Бинарник mc не найден в контейнере") from exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
    return McResult(
        proc.returncode or 0,
        out or "",
        err or "",
        _parse_lines(out or ""),
    )


async def run_async(args: list, insecure: bool = False, timeout: int = 30) -> McResult:
    cmd = _base_cmd(insecure) + list(args) + ["--json"]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_clean_env(),
        )
    except FileNotFoundError as exc:
        raise McError("Бинарник mc не найден в контейнере") from exc

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return McResult(124, "", "таймаут выполнения mc", [])
    out = (stdout or b"").decode("utf-8", "replace")
    err = (stderr or b"").decode("utf-8", "replace")
    return McResult(proc.returncode or 0, out, err, _parse_lines(out))


def write_config(aliases: dict, config_dir=None) -> None:
    """aliases: {alias: {url, accessKey, secretKey, insecure}}"""
    config_dir = Path(config_dir or config.MC_CONFIG_DIR)
    config_dir.mkdir(parents=True, exist_ok=True)
    entries = {}
    for alias, item in aliases.items():
        entry = {
            "url": item["url"],
            "accessKey": item["accessKey"],
            "secretKey": item["secretKey"],
            "api": "s3v4",
            "path": "auto",
        }
        if item.get("insecure"):
            entry["insecure"] = True
        entries[alias] = entry
    payload = {"version": "10", "aliases": entries}
    target = config_dir / "config.json"
    tmp = config_dir / "config.json.tmp"
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(target)


def refresh_config() -> None:
    aliases = {}
    for cluster in db.q("SELECT * FROM clusters"):
        try:
            secret = security.decrypt_secret(cluster["secret_enc"])
        except RuntimeError:
            continue
        aliases[cluster["alias"]] = {
            "url": normalize_endpoint(cluster["endpoint"]),
            "accessKey": cluster["access_key"],
            "secretKey": secret,
            "insecure": bool(cluster["insecure"]),
        }
    write_config(aliases)


def test_connection(endpoint: str, access_key: str, secret_key: str, insecure: bool) -> dict:
    tmpdir = tempfile.mkdtemp(prefix="mss-probe-")
    try:
        write_config(
            {
                "probe": {
                    "url": normalize_endpoint(endpoint),
                    "accessKey": access_key,
                    "secretKey": secret_key,
                    "insecure": insecure,
                }
            },
            config_dir=tmpdir,
        )
        result = run(["admin", "info", "probe"], insecure=insecure, timeout=25, config_dir=tmpdir)
        if not result.ok:
            raise McError(result.error_message())
        data = result.data()
        if not data.get("info"):
            raise McError("Сервер ответил неожиданными данными")
        return parse_admin_info(data)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ------------------------------------------------------------------ parsers

def parse_admin_info(obj: dict) -> dict:
    info = obj.get("info") or {}
    servers = []
    nodes_online = 0
    drives_online = 0
    drives_total = 0
    total = used = free = 0
    version = ""
    for server in info.get("servers") or []:
        drv = server.get("drives") or []
        ok_drives = sum(1 for d in drv if (d.get("state") or "") == "ok")
        s_total = sum(int(d.get("totalspace") or 0) for d in drv)
        s_used = sum(int(d.get("usedspace") or 0) for d in drv)
        s_free = sum(int(d.get("availspace") or 0) for d in drv)
        total += s_total
        used += s_used
        free += s_free
        drives_total += len(drv)
        drives_online += ok_drives
        state = server.get("state") or "unknown"
        if state == "online":
            nodes_online += 1
        endpoint = server.get("endpoint") or ""
        version = version or (server.get("version") or "")
        servers.append(
            {
                "endpoint": endpoint,
                "host": endpoint.split(":")[0],
                "state": state,
                "version": server.get("version") or "",
                "uptime": int(server.get("uptime") or 0),
                "drives_total": len(drv),
                "drives_online": ok_drives,
                "total_bytes": s_total,
                "used_bytes": s_used,
                "free_bytes": s_free,
            }
        )
    buckets = (info.get("buckets") or {}).get("count") or 0
    objects = (info.get("objects") or {}).get("count") or 0
    versions = (info.get("versions") or {}).get("count") or 0
    return {
        "mode": info.get("mode") or "",
        "deployment_id": info.get("deploymentID") or "",
        "version": version,
        "buckets_count": int(buckets),
        "objects_count": int(objects),
        "versions_count": int(versions),
        "nodes": servers,
        "nodes_online": nodes_online,
        "nodes_total": len(servers),
        "drives_online": drives_online,
        "drives_total": drives_total,
        "capacity": {"total_bytes": total, "used_bytes": used, "free_bytes": free},
    }


def parse_scanner_config(obj: dict) -> str:
    for subsystem in obj.get("config") or []:
        if (subsystem.get("subSystem") or "") != "scanner":
            continue
        for key_value in subsystem.get("kv") or []:
            if key_value.get("key") == "speed":
                return str(key_value.get("value") or "")
    return ""


def parse_api_config(obj: dict) -> dict:
    values = {}
    for subsystem in obj.get("config") or []:
        if (subsystem.get("subSystem") or "") != "api":
            continue
        for key_value in subsystem.get("kv") or []:
            key = key_value.get("key")
            if key:
                values[str(key)] = str(key_value.get("value") or "")
    return values


def _scanner_ts(value) -> str:
    text = str(value or "").strip()
    if not text or text.startswith("0001-"):
        return ""
    return text


def _iso_seconds(value: str) -> float | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def parse_scanner_status(obj: dict) -> dict:
    scanner = (obj.get("aggregated") or {}).get("scanner") or {}
    actions = (scanner.get("last_minute") or {}).get("actions") or {}
    ops_min = 0
    for action in actions.values():
        if isinstance(action, dict):
            ops_min += int(action.get("count") or 0)
    scan_objects = actions.get("ScanObject") or {}
    scan_objects_min = int(scan_objects.get("count") or 0)
    life = scanner.get("life_time_ops") or {}
    completions = [
        _scanner_ts(item) for item in (scanner.get("cycle_complete_times") or [])
    ]
    completions = [item for item in completions if item]
    started = _scanner_ts(scanner.get("current_started"))
    last_complete = completions[-1] if completions else ""
    last_interval_sec = None
    if len(completions) >= 2:
        previous_ts = _iso_seconds(completions[-2])
        current_ts = _iso_seconds(completions[-1])
        if previous_ts is not None and current_ts is not None and current_ts > previous_ts:
            last_interval_sec = int(round(current_ts - previous_ts))
    return {
        "cycle": int(scanner.get("current_cycle") or 0),
        "started": started,
        "collected": _scanner_ts(scanner.get("collected")),
        "ongoing_buckets": int(scanner.get("ongoing_buckets") or 0),
        "active": [str(item) for item in (scanner.get("active") or []) if item],
        "ops_min": ops_min,
        "scan_objects_min": scan_objects_min,
        "scan_bucket_drive": int(life.get("ScanBucketDrive") or 0),
        "scan_cycle": int(life.get("ScanCycle") or 0),
        "last_complete": last_complete,
        "last_interval_sec": last_interval_sec,
    }


def _parse_simple_yaml_block(lines: list, index: int, indent: int):
    if index < len(lines) and lines[index][0] == indent and lines[index][1].startswith("- "):
        values = []
        while (index < len(lines) and lines[index][0] == indent
               and lines[index][1].startswith("- ")):
            values.append(lines[index][1][2:].strip().strip('"'))
            index += 1
        return values, index
    result = {}
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            index += 1
            continue
        key, sep, value = content.partition(":")
        if not sep:
            index += 1
            continue
        key = key.strip()
        value = value.strip()
        index += 1
        if key in ("credentials", "notify"):
            while index < len(lines) and lines[index][0] > indent:
                index += 1
            result[key] = None
            continue
        if value:
            result[key] = None if value in ("null", "~") else value.strip('"')
            continue
        if index < len(lines) and lines[index][0] > indent:
            result[key], index = _parse_simple_yaml_block(
                lines, index, lines[index][0]
            )
        else:
            result[key] = None
    return result, index


def _clean_batch_prefix(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(item) for item in value if item)
    text = str(value).strip()
    if text in ("", "[]", "null", "~"):
        return ""
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip()
        if not text:
            return ""
    return text


def _clean_batch_endpoint(block: dict) -> dict:
    cleaned = dict(block or {})
    if "prefix" in cleaned:
        cleaned["prefix"] = _clean_batch_prefix(cleaned.get("prefix"))
    cleaned["credentials"] = None
    return cleaned


def parse_batch_describe(text: str) -> dict:
    lines = []
    for raw in (text or "").splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))
    if not lines:
        return {}
    parsed, _ = _parse_simple_yaml_block(lines, 0, lines[0][0])
    replicate = parsed.get("replicate") if isinstance(parsed, dict) else None
    if not isinstance(replicate, dict):
        return {}
    flags = replicate.get("flags") if isinstance(replicate.get("flags"), dict) else {}
    return {
        "source": _clean_batch_endpoint(
            replicate.get("source") if isinstance(replicate.get("source"), dict) else {}
        ),
        "target": _clean_batch_endpoint(
            replicate.get("target") if isinstance(replicate.get("target"), dict) else {}
        ),
        "flags": {
            "filter": flags.get("filter") if isinstance(flags.get("filter"), dict) else {},
            "retry": flags.get("retry") if isinstance(flags.get("retry"), dict) else {},
        },
    }


def parse_stat(obj: dict) -> dict:
    usage = obj.get("Usage") or {}
    versioning = (obj.get("Versioning") or {}).get("status") or ""
    replication = obj.get("Replication") or {}
    rules = ((replication.get("config") or {}).get("Rules")) or []
    return {
        "exists": True,
        "size_bytes": int(usage.get("size") or 0),
        "objects": int(usage.get("objectsCount") or 0),
        "versions": int(usage.get("versionsCount") or 0),
        "delete_markers": int(usage.get("deleteMarkersCount") or 0),
        "versioning": versioning,
        "replication_enabled": bool(replication.get("enabled")),
        "rules_count": len(rules),
    }


def _filter_tags(rule: dict) -> list:
    flt = rule.get("Filter") or {}
    tags = []
    tag = flt.get("Tag") or {}
    if tag.get("Key"):
        tags.append(tag)
    and_tag = (flt.get("And") or {}).get("Tag")
    if isinstance(and_tag, list):
        tags.extend([t for t in and_tag if isinstance(t, dict) and t.get("Key")])
    elif isinstance(and_tag, dict) and and_tag.get("Key"):
        tags.append(and_tag)
    return tags


def _filter_prefix(rule: dict) -> str:
    flt = rule.get("Filter") or {}
    return flt.get("Prefix") or ((flt.get("And") or {}).get("Prefix")) or ""


def parse_replicate_export(obj: dict) -> list:
    config = obj.get("config") or {}
    out = []
    for rule in config.get("Rules") or []:
        flags = []
        if ((rule.get("DeleteReplication") or {}).get("Status")) == "Enabled":
            flags.append("delete")
        if ((rule.get("DeleteMarkerReplication") or {}).get("Status")) == "Enabled":
            flags.append("delete-marker")
        if ((rule.get("ExistingObjectReplication") or {}).get("Status")) == "Enabled":
            flags.append("existing-objects")
        if ((rule.get("SourceSelectionCriteria") or {}).get("ReplicaModifications")
                or {}).get("Status") == "Enabled":
            flags.append("metadata-sync")
        tags = _filter_tags(rule)
        out.append(
            {
                "id": rule.get("ID") or "",
                "status": rule.get("Status") or "",
                "priority": int(rule.get("Priority") or 0),
                "arn": (rule.get("Destination") or {}).get("Bucket") or "",
                "flags": flags,
                "prefix": _filter_prefix(rule),
                "tags": "&".join(
                    f"{t.get('Key')}={t.get('Value')}" for t in tags if t.get("Key")
                ),
                "storage_class": (rule.get("Destination") or {}).get("StorageClass") or "",
            }
        )
    return out


def parse_site_info(obj: dict) -> dict:
    sites = []
    for site in obj.get("sites") or []:
        sites.append(
            {
                "name": site.get("name") or "",
                "endpoint": site.get("endpoint") or "",
                "deployment_id": site.get("deploymentID") or "",
                "replicate_ilm_expiry": bool(site.get("replicate-ilm-expiry")),
            }
        )
    return {
        "enabled": bool(obj.get("enabled")),
        "name": obj.get("name") or "",
        "sites": sites,
    }


def parse_site_status(obj: dict) -> dict:
    sites_by_id = obj.get("Sites") or {}
    sites = []
    for deployment_id, site in sites_by_id.items():
        sites.append(
            {
                "deployment_id": deployment_id,
                "name": site.get("name") or "",
                "endpoint": site.get("endpoint") or "",
                "replicate_ilm_expiry": bool(site.get("replicate-ilm-expiry")),
            }
        )
    metrics = obj.get("Metrics") or {}
    queued = ((metrics.get("queued") or {}).get("curr")) or {}
    errors = metrics.get("errors") or {}
    retries = metrics.get("retries") or {}
    repl_metrics = metrics.get("replMetrics") or {}
    current_site_ids = set(sites_by_id)
    rate_bps = 0
    failed_count = 0
    failed_bytes = 0
    failed_total_count = 0
    failed_bytes_total = 0
    latency_ms = 0.0
    for deployment_id, item in repl_metrics.items():
        if deployment_id not in current_site_ids:
            continue
        transfer = ((item.get("transferSummary") or {}).get("Total") or {})
        rate_bps += int(transfer.get("currRate") or 0)
        failed = item.get("failed") or {}
        hour = failed.get("lastHour") or {}
        totals = failed.get("totals") or {}
        failed_count += int(hour.get("count") or 0)
        failed_bytes += int(hour.get("bytes") or 0)
        failed_total_count += int(totals.get("count") or 0)
        failed_bytes_total += int(totals.get("bytes") or 0)
        latency_ns = ((item.get("latency") or {}).get("avg")) or 0
        latency_ms = max(latency_ms, float(latency_ns) / 1_000_000)
    stats = obj.get("StatsSummary") or {}
    buckets_total = 0
    replicated_buckets = 0
    iam_total = 0
    iam_replicated = 0
    for item in stats.values():
        buckets_total = max(buckets_total, int(item.get("TotalBucketsCount") or 0))
        replicated_buckets = max(
            replicated_buckets, int(item.get("ReplicatedBuckets") or 0)
        )
        iam_total = max(iam_total, int(item.get("TotalIAMPoliciesCount") or 0))
        iam_replicated = max(
            iam_replicated, int(item.get("ReplicatedIAMPolicies") or 0)
        )
    return {
        "enabled": bool(obj.get("Enabled")),
        "sites": sites,
        "stats_by_site": {dep: (stats.get(dep) or {}) for dep in sites_by_id},
        "bucket_stats": obj.get("BucketStats") or {},
        "metrics": {
            "pending_count": int(queued.get("count") or 0),
            "pending_bytes": int(queued.get("bytes") or 0),
            "replica_count": int(metrics.get("replicaCount") or 0),
            "replica_bytes": int(metrics.get("replicaSize") or 0),
            "errors_total": int(errors.get("total") or 0),
            "errors_last_hour": int(errors.get("last1hr") or 0),
            "failed_count": failed_count,
            "failed_bytes": failed_bytes,
            "failed_total_count": failed_total_count,
            "failed_bytes_total": failed_bytes_total,
            "retries_total": int(retries.get("total") or 0),
            "uptime": int(metrics.get("uptime") or 0),
            "rate_bps": rate_bps,
            "latency_ms": round(latency_ms, 2),
        },
        "buckets_total": buckets_total,
        "replicated_buckets": replicated_buckets,
        "iam_total": iam_total,
        "iam_replicated": iam_replicated,
    }


def parse_bucket_names(lines: list) -> list:
    names = []
    for line in lines:
        if not isinstance(line, dict) or line.get("status") == "error":
            continue
        if line.get("type") == "folder":
            key = line.get("key") or ""
            if key.endswith("/"):
                names.append(key[:-1])
        elif line.get("key"):
            names.append(line["key"])
    return sorted(set(names))


def parse_browse_entries(lines: list, bucket: str = "", prefix: str = "") -> list:
    current = prefix or ""
    if current and not current.endswith("/"):
        current += "/"
    entries = {}
    for line in lines:
        if not isinstance(line, dict) or line.get("status") == "error":
            continue
        raw_key = str(line.get("key") or "").replace("\\", "/")
        if not raw_key:
            continue
        rel = raw_key
        if bucket and rel.startswith(bucket + "/"):
            rel = rel[len(bucket) + 1:]
        if current and rel.startswith(current):
            rel = rel[len(current):]
        rel = rel.lstrip("/")
        if not rel:
            continue
        is_folder = line.get("type") == "folder" or rel.endswith("/")
        name = rel.rstrip("/")
        if not name:
            continue
        size = None
        if not is_folder:
            try:
                size = int(line.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
        path = f"{current}{name}"
        entries[path] = {
            "name": name,
            "type": "folder" if is_folder else "file",
            "size": size,
            "modified": line.get("lastModified"),
            "prefix": f"{path}/" if is_folder else "",
            "path": path,
        }
    return sorted(
        entries.values(),
        key=lambda item: (0 if item["type"] == "folder" else 1, item["name"].casefold()),
    )


def parse_replicate_ls(lines: list) -> list:
    rules = []
    for line in lines:
        if not isinstance(line, dict) or line.get("status") == "error":
            continue
        rule = line.get("rule")
        if not rule:
            continue
        rules.append(
            {
                "id": rule.get("ID") or "",
                "status": rule.get("Status") or "",
                "priority": int(rule.get("Priority") or 0),
                "arn": (rule.get("Destination") or {}).get("Bucket") or "",
                "delete_marker": (
                    (rule.get("DeleteMarkerReplication") or {}).get("Status") == "Enabled"
                ),
                "delete": ((rule.get("DeleteReplication") or {}).get("Status") == "Enabled"),
                "existing_objects": (
                    (rule.get("ExistingObjectReplication") or {}).get("Status") == "Enabled"
                ),
            }
        )
    return rules


def _failure_counts(obj: dict) -> dict:
    failed = obj.get("failed") or {}
    hour = failed.get("lastHour") or {}
    totals = failed.get("totals") or {}
    return {
        "failed_count": int(hour.get("count") or 0),
        "failed_bytes": int(hour.get("bytes") or 0),
        "failed_total_count": int(totals.get("count") or 0),
        "failed_bytes_total": int(totals.get("bytes") or 0),
    }


def parse_replicate_status(obj: dict) -> dict:
    stats = obj.get("replicationstats") or {}
    curr = stats.get("currStats") or {}
    queued = ((curr.get("queued") or {}).get("curr")) or {}
    remote_targets = obj.get("remoteTargets") or []
    active_arns = {
        str(target.get("arn")) for target in remote_targets if target.get("arn")
    }
    stats_map = curr.get("Stats") or {}
    if active_arns:
        selected_stats = {
            arn: item for arn, item in stats_map.items() if arn in active_arns
        }
        failed = {
            "failed_count": sum(
                _failure_counts(item)["failed_count"] for item in selected_stats.values()
            ),
            "failed_bytes": sum(
                _failure_counts(item)["failed_bytes"] for item in selected_stats.values()
            ),
            "failed_total_count": sum(
                _failure_counts(item)["failed_total_count"] for item in selected_stats.values()
            ),
            "failed_bytes_total": sum(
                _failure_counts(item)["failed_bytes_total"] for item in selected_stats.values()
            ),
        }
    else:
        selected_stats = stats_map
        failed = _failure_counts(curr)
    per_target = {
        arn: {
            "replicated_count": int(item.get("replicationCount") or 0),
            "replicated_bytes": int(item.get("completedReplicationSize") or 0),
            **_failure_counts(item),
        }
        for arn, item in selected_stats.items()
    }
    targets = []
    for target in remote_targets:
        latency = target.get("latency") or {}
        latency_ns = latency.get("avg") or 0
        online = bool(target.get("isOnline"))
        last_online = target.get("lastOnline") or ""
        if last_online.startswith("0001"):
            last_online = ""
        offline_count = int(target.get("offlineCount") or 0)
        if online:
            target_state = "online"
        elif last_online or offline_count:
            target_state = "offline"
        else:
            target_state = "unknown"  # new target, health check has not run yet
        targets.append(
            {
                "arn": target.get("arn") or "",
                "endpoint": target.get("endpoint") or "",
                "bucket": target.get("targetbucket") or "",
                "online": online,
                "state": target_state,
                "last_online": last_online,
                "latency_ms": round(float(latency_ns) / 1_000_000, 2),
                "latency_curr_ms": round(float(latency.get("curr") or 0) / 1_000_000, 2),
                "latency_max_ms": round(float(latency.get("max") or 0) / 1_000_000, 2),
                "offline_count": offline_count,
            }
        )
    rate = 0
    active_workers = 0
    queue_retries_last_hour = 0
    queue_retries_total = 0
    queue_errors_last_hour = 0
    queue_errors_total = 0
    mrf_failed_last5min = 0
    mrf_dropped_count = 0
    mrf_dropped_bytes = 0
    per_target_transfer = {}
    for node in ((stats.get("queueStats") or {}).get("nodes") or []):
        if not isinstance(node, dict):
            continue
        workers = node.get("activeWorkers") or {}
        active_workers += int(workers.get("curr") or 0)
        retries = node.get("retries") or {}
        queue_retries_last_hour += int(retries.get("last1hr") or 0)
        queue_retries_total += int(retries.get("total") or 0)
        errors = node.get("errors") or {}
        queue_errors_last_hour += int(errors.get("last1hr") or 0)
        queue_errors_total += int(errors.get("total") or 0)
        mrf = node.get("mrfStats") or {}
        mrf_failed_last5min += int(mrf.get("failedCount_last5min") or 0)
        mrf_dropped_count += int(mrf.get("droppedCount_since_uptime") or 0)
        mrf_dropped_bytes += int(mrf.get("droppedBytes_since_uptime") or 0)
        for key, transfer in (node.get("tgtTransferStats") or {}).items():
            if not isinstance(transfer, dict):
                continue
            parts = [
                transfer.get(size) for size in ("Large", "Small")
                if isinstance(transfer.get(size), dict)
            ]
            if not parts:
                parts = [transfer]
            curr_rate = sum(int(item.get("currRate") or 0) for item in parts)
            avg_rate = sum(int(item.get("avgRate") or 0) for item in parts)
            peak_rate = sum(int(item.get("peakRate") or 0) for item in parts)
            rate += curr_rate
            entry = per_target_transfer.setdefault(
                str(key), {"curr_rate": 0, "avg_rate": 0, "peak_rate": 0}
            )
            entry["curr_rate"] += curr_rate
            entry["avg_rate"] += avg_rate
            entry["peak_rate"] += peak_rate
    return {
        "pending_count": int(queued.get("count") or 0),
        "pending_bytes": int(queued.get("bytes") or 0),
        **failed,
        "replicated_count": int(curr.get("replicationCount") or 0),
        "replicated_bytes": int(curr.get("completedReplicationSize") or 0),
        "rate_bps": float(rate),
        "active_workers": active_workers,
        "queue_retries_last_hour": queue_retries_last_hour,
        "queue_retries_total": queue_retries_total,
        "queue_errors_last_hour": queue_errors_last_hour,
        "queue_errors_total": queue_errors_total,
        "mrf_failed_last5min": mrf_failed_last5min,
        "mrf_dropped_count": mrf_dropped_count,
        "mrf_dropped_bytes": mrf_dropped_bytes,
        "per_target": per_target,
        "per_target_transfer": per_target_transfer,
        "targets": targets,
    }


def parse_resync(obj: dict) -> dict:
    info = obj.get("resyncInfo") or {}
    targets = info.get("target") or []
    running = [
        t for t in targets
        if (t.get("resyncStatus") or "").lower() not in ("completed", "failed", "canceled")
    ]
    return {"active": bool(running), "info": info, "running": running}


def parse_version_info(obj: dict) -> str:
    return ((obj.get("versioning") or {}).get("status")) or ""


def parse_deployment_id(obj: dict) -> str:
    return ((obj.get("info") or {}).get("deploymentID")) or ""
