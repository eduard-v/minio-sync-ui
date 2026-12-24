import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import config

_conn = None
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer',
    must_change INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    endpoint TEXT NOT NULL,
    access_key TEXT NOT NULL,
    secret_enc TEXT NOT NULL,
    insecure INTEGER NOT NULL DEFAULT 0,
    region TEXT NOT NULL DEFAULT '',
    alias TEXT UNIQUE NOT NULL,
    version TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown',
    last_error TEXT NOT NULL DEFAULT '',
    last_ok_at TEXT,
    last_check_at TEXT,
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS buckets (
    cluster_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    objects INTEGER NOT NULL DEFAULT 0,
    versions INTEGER NOT NULL DEFAULT 0,
    delete_markers INTEGER NOT NULL DEFAULT 0,
    versioning TEXT NOT NULL DEFAULT '',
    rules_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    usage_changed_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cluster_id, name),
    FOREIGN KEY (cluster_id) REFERENCES clusters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS schemes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bucket TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'one_way',
    side_a_cluster_id INTEGER NOT NULL,
    side_b_cluster_id INTEGER NOT NULL,
    rules_json TEXT NOT NULL DEFAULT '[]',
    flags_json TEXT NOT NULL DEFAULT '[]',
    priority INTEGER NOT NULL DEFAULT 1,
    tags TEXT NOT NULL DEFAULT '',
    storage_class TEXT NOT NULL DEFAULT '',
    bandwidth TEXT NOT NULL DEFAULT '',
    sync_mode INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    status_json TEXT NOT NULL DEFAULT '{}',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (side_a_cluster_id) REFERENCES clusters(id) ON DELETE CASCADE,
    FOREIGN KEY (side_b_cluster_id) REFERENCES clusters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS cluster_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    used_bytes INTEGER NOT NULL DEFAULT 0,
    free_bytes INTEGER NOT NULL DEFAULT 0,
    total_bytes INTEGER NOT NULL DEFAULT 0,
    objects INTEGER NOT NULL DEFAULT 0,
    versions INTEGER NOT NULL DEFAULT 0,
    buckets INTEGER NOT NULL DEFAULT 0,
    nodes_online INTEGER NOT NULL DEFAULT 0,
    nodes_total INTEGER NOT NULL DEFAULT 0,
    drives_online INTEGER NOT NULL DEFAULT 0,
    drives_total INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_cluster_samples ON cluster_samples(cluster_id, ts);

CREATE TABLE IF NOT EXISTS scheme_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scheme_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    pending_bytes INTEGER NOT NULL DEFAULT 0,
    pending_count INTEGER NOT NULL DEFAULT 0,
    failed_bytes INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    replicated_bytes INTEGER NOT NULL DEFAULT 0,
    replicated_count INTEGER NOT NULL DEFAULT 0,
    rate_bps REAL NOT NULL DEFAULT 0,
    target_online INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS ix_scheme_samples ON scheme_samples(scheme_id, ts);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    username TEXT NOT NULL,
    action TEXT NOT NULL,
    object_type TEXT NOT NULL DEFAULT '',
    object_id TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log(ts);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batch_dismissed (
    username TEXT NOT NULL,
    cluster_id INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    dismissed_at TEXT NOT NULL,
    PRIMARY KEY (username, cluster_id, job_id),
    FOREIGN KEY (cluster_id) REFERENCES clusters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scheme_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT 'bucket',
    source_cluster_id INTEGER NOT NULL,
    target_cluster_id INTEGER,
    target_endpoint TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL DEFAULT 'one_way',
    sites_json TEXT NOT NULL DEFAULT '[]',
    replicate_ilm_expiry INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    status_json TEXT NOT NULL DEFAULT '{}',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (source_cluster_id) REFERENCES clusters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scheme_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    bucket TEXT NOT NULL,
    remote_bucket TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL DEFAULT 'a',
    rule_id TEXT NOT NULL DEFAULT '',
    arn TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 1,
    flags_json TEXT NOT NULL DEFAULT '[]',
    prefix TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    storage_class TEXT NOT NULL DEFAULT '',
    bandwidth TEXT NOT NULL DEFAULT '',
    sync_mode INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    missing INTEGER NOT NULL DEFAULT 0,
    status_json TEXT NOT NULL DEFAULT '{}',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (group_id) REFERENCES scheme_groups(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_scheme_rules_group ON scheme_rules(group_id);
CREATE INDEX IF NOT EXISTS ix_scheme_rules_owner ON scheme_rules(group_id, bucket, owner);

CREATE TABLE IF NOT EXISTS group_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_group_samples ON group_samples(group_id, ts);

CREATE TABLE IF NOT EXISTS cluster_discovery (
    cluster_id INTEGER PRIMARY KEY,
    updated_at TEXT NOT NULL,
    report_json TEXT NOT NULL DEFAULT '{}'
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def utc_ago(**kwargs) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kwargs)).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False, timeout=30)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.executescript(SCHEMA)
        _init_defaults(_conn)
        _migrate_v2(_conn)
        _ensure_columns(_conn)
    return _conn


def _ensure_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(buckets)").fetchall()
    }
    if "usage_changed_at" not in columns:
        conn.execute(
            "ALTER TABLE buckets ADD COLUMN usage_changed_at TEXT NOT NULL DEFAULT ''"
        )
        conn.execute(
            "UPDATE buckets SET usage_changed_at=updated_at"
            " WHERE usage_changed_at=''"
        )
        conn.commit()


def _migrate_v2(conn: sqlite3.Connection) -> None:
    """Move pre-v2 schemes into scheme_groups/scheme_rules once."""
    marker = conn.execute("SELECT value FROM settings WHERE key='schema_v2'").fetchone()
    if marker:
        return
    legacy = [dict(row) for row in conn.execute("SELECT * FROM schemes").fetchall()]
    for old in legacy:
        created = old.get("created_at") or now()
        cursor = conn.execute(
            "INSERT INTO scheme_groups(name, type, source_cluster_id, target_cluster_id,"
            " target_endpoint, direction, sites_json, replicate_ilm_expiry, enabled,"
            " status_json, last_error, created_at, updated_at)"
            " VALUES('', 'bucket', ?, ?, '', ?, '[]', 0, ?, ?, ?, ?, ?)",
            (
                old["side_a_cluster_id"],
                old["side_b_cluster_id"],
                old.get("direction") or "one_way",
                int(old.get("enabled") or 0),
                old.get("status_json") or "{}",
                old.get("last_error") or "",
                created,
                old.get("updated_at") or created,
            ),
        )
        group_id = cursor.lastrowid
        try:
            rules = json.loads(old.get("rules_json") or "[]")
        except ValueError:
            rules = []
        for rule in rules:
            conn.execute(
                "INSERT INTO scheme_rules(group_id, bucket, owner, rule_id, arn, priority,"
                " flags_json, prefix, tags, storage_class, bandwidth, sync_mode, enabled,"
                " missing, status_json, last_error, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,'{}','',?,?)",
                (
                    group_id,
                    old.get("bucket") or "",
                    rule.get("owner") or "a",
                    rule.get("rule_id") or "",
                    rule.get("arn") or "",
                    int(rule.get("priority") or old.get("priority") or 1),
                    old.get("flags_json") or "[]",
                    "",
                    old.get("tags") or "",
                    old.get("storage_class") or "",
                    old.get("bandwidth") or "",
                    int(old.get("sync_mode") or 0),
                    int(old.get("enabled") or 0),
                    created,
                    old.get("updated_at") or created,
                ),
            )
        for sample in conn.execute(
            "SELECT * FROM scheme_samples WHERE scheme_id=?", (old["id"],)
        ).fetchall():
            data = {
                "pending_bytes": sample["pending_bytes"],
                "pending_count": sample["pending_count"],
                "failed_bytes": sample["failed_bytes"],
                "failed_count": sample["failed_count"],
                "replicated_bytes": sample["replicated_bytes"],
                "replicated_count": sample["replicated_count"],
                "rate_bps": sample["rate_bps"],
                "target_online": sample["target_online"],
            }
            conn.execute(
                "INSERT INTO group_samples(group_id, ts, data_json) VALUES(?,?,?)",
                (group_id, sample["ts"], json.dumps(data)),
            )
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('schema_v2','1')")
    conn.commit()


def _init_defaults(conn: sqlite3.Connection) -> None:
    cur = conn.execute("SELECT COUNT(*) AS c FROM users")
    if cur.fetchone()["c"] == 0:
        # Imported lazily to avoid a circular import (security imports db for lookups only).
        from .security import hash_password

        conn.execute(
            "INSERT INTO users(username, password_hash, role, must_change, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?)",
            ("admin", hash_password("admin"), "admin", 1, now(), now()),
        )
    for key, value in config.DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?,?)", (key, value))
    conn.commit()


def q(sql: str, params=()) -> list:
    with _lock:
        return [dict(r) for r in connect().execute(sql, params).fetchall()]


def q1(sql: str, params=()):
    rows = q(sql, params)
    return rows[0] if rows else None


def x(sql: str, params=()) -> int:
    with _lock:
        cur = connect().execute(sql, params)
        connect().commit()
        return cur.lastrowid


def xmany(statements: list) -> None:
    with _lock:
        for sql, params in statements:
            connect().execute(sql, params)
        connect().commit()


def get_settings() -> dict:
    rows = q("SELECT key, value FROM settings")
    raw = {r["key"]: r["value"] for r in rows}
    out = {}
    for key, default in config.DEFAULT_SETTINGS.items():
        raw.setdefault(key, default)
        caster = config.SETTING_TYPES.get(key, str)
        try:
            out[key] = caster(raw[key])
        except (TypeError, ValueError):
            out[key] = caster(default)
    return out


def set_settings(values: dict) -> None:
    with _lock:
        for key, value in values.items():
            if key in config.DEFAULT_SETTINGS:
                connect().execute(
                    "INSERT INTO settings(key, value) VALUES(?,?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, str(value)),
                )
        connect().commit()


def audit(username: str, action: str, object_type: str = "", object_id: str = "",
          details: str = "", ip: str = "") -> None:
    x(
        "INSERT INTO audit_log(ts, username, action, object_type, object_id, details, ip)"
        " VALUES(?,?,?,?,?,?,?)",
        (now(), username, action, object_type, str(object_id), details, ip),
    )


def cleanup(retention_days: int) -> None:
    cutoff = utc_ago(days=retention_days)
    with _lock:
        conn = connect()
        conn.execute("DELETE FROM cluster_samples WHERE ts < ?", (cutoff,))
        conn.execute("DELETE FROM scheme_samples WHERE ts < ?", (cutoff,))
        conn.execute("DELETE FROM group_samples WHERE ts < ?", (cutoff,))
        conn.commit()
