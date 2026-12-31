"""Local backup and restore (JSON). Validates files, snapshots the database first, and
restores everything in one transaction so a failure leaves your data unchanged."""
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import database as db

APP_NAME = "NeuronestAI"
FORMAT_VERSION = 1
MAX_BACKUP_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000
# Parents first (insert order); deleted in reverse.
TABLES = ["preferences", "tasks", "task_steps", "routine_templates", "routines", "thoughts",
          "captured_items", "safety_items", "safety_checks", "schedule_items",
          "focus_sessions", "reflections"]
LABELS = {"preferences": "Settings", "tasks": "Tasks", "task_steps": "Task steps",
          "routine_templates": "Routine items", "routines": "Routine history",
          "thoughts": "Brain dump thoughts", "captured_items": "Sorted brain dump items",
          "safety_items": "Safety checklist items", "safety_checks": "Safety ticks",
          "schedule_items": "Saved timetables", "focus_sessions": "Focus sessions",
          "reflections": "Reflection entries (private)"}
SKIP_PREFS = {"schema_version"}
_PREF_KEY = re.compile(r"^[a-z_]{1,40}$")


class BackupError(Exception):
    """A problem with a backup file or a restore, in words a person can act on."""


class Validation:
    def __init__(self):
        self.errors, self.warnings, self.counts = [], [], {}
        self.includes_reflections = False

    @property
    def ok(self):
        return not self.errors


def _schema(conn, table):
    return {r["name"]: {"type": (r["type"] or "").upper(), "notnull": bool(r["notnull"]),
                        "default": r["dflt_value"], "pk": bool(r["pk"])}
            for r in conn.execute(f"PRAGMA table_info({table})")}


# ----------------------------------------------------------------- export
def export_data(include_reflections=False):
    """Return a JSON-serialisable dict of the whole database."""
    tables = {}
    with db.connect() as conn:
        for table in TABLES:
            if table == "reflections" and not include_reflections:
                continue
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]
            if table == "preferences":
                rows = [r for r in rows if r["key"] not in SKIP_PREFS]
            tables[table] = rows
    return {"app": APP_NAME, "format_version": FORMAT_VERSION,
            "schema_version": db.SCHEMA_VERSION,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "includes_reflections": bool(include_reflections), "tables": tables}


def to_json_bytes(data):
    return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")


def default_filename():
    return f"neuronest_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"


# ------------------------------------------------------------- validation
def parse_backup(raw):
    """bytes/str -> dict. Raises BackupError for unreadable files."""
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MAX_BACKUP_BYTES:
            raise BackupError("That file is too large to be a NeuroX backup.")
        try:
            raw = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise BackupError("That file is not a text (JSON) backup.")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise BackupError("That file is not valid JSON, so it cannot be a NeuroX backup.")


def _type_ok(decl, value):
    if value is None:
        return True
    if "INT" in decl:
        return isinstance(value, (int, bool)) and not isinstance(value, float)
    if "REAL" in decl or "FLOA" in decl:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str)


def _pref_problem(key, value):
    if not isinstance(value, str):
        return "values must be text"
    if key in db.SETTINGS_SCHEMA:
        _, rule = db.SETTINGS_SCHEMA[key]
        try:
            if rule is bool:
                if value not in ("0", "1"):
                    return "must be 0 or 1"
            else:
                db._validate_setting(key, value)
        except ValueError:
            return "is not an allowed value"
    return None


def validate_backup(data):
    """Check structure, types, ids and relationships. Never touches the database."""
    v = Validation()
    if not isinstance(data, dict):
        v.errors.append("The file does not look like a NeuroX backup.")
        return v
    if data.get("app") != APP_NAME:
        v.errors.append("This file was not created by NeuroX.")
    fv = data.get("format_version")
    if not isinstance(fv, int) or isinstance(fv, bool):
        v.errors.append("The backup has no valid format version.")
    elif fv > FORMAT_VERSION:
        v.errors.append("This backup was made by a newer version of NeuroX. Update the app first.")
    tables = data.get("tables")
    if not isinstance(tables, dict):
        v.errors.append("The backup has no data section.")
        return v
    if v.errors:
        return v
    v.includes_reflections = "reflections" in tables
    if sum(len(r) for r in tables.values() if isinstance(r, list)) > MAX_ROWS:
        v.errors.append("The backup contains too many rows.")
        return v
    for name in tables:
        if name not in TABLES:
            v.warnings.append(f"Unknown section “{name}” will be ignored.")
    ids = {}
    with db.connect() as conn:
        for table in TABLES:
            if table not in tables:
                continue
            rows = tables[table]
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                v.errors.append(f"“{LABELS[table]}” is not a list of records.")
                continue
            schema = _schema(conn, table)
            v.counts[table] = len(rows)
            seen = set()
            for n, row in enumerate(rows, 1):
                for col, spec in schema.items():
                    if col not in row:
                        if spec["notnull"] and spec["default"] is None and not (
                                spec["pk"] and "INT" in spec["type"] and table != "safety_checks"
                                and table != "preferences"):
                            v.errors.append(f"{LABELS[table]} #{n} is missing “{col}”.")
                        elif spec["pk"] and col == "id" and "INT" in spec["type"]:
                            v.errors.append(f"{LABELS[table]} #{n} is missing “id”.")
                        continue
                    if not _type_ok(spec["type"], row[col]):
                        v.errors.append(f"{LABELS[table]} #{n}: “{col}” has the wrong type.")
                    elif spec["notnull"] and row[col] is None:
                        v.errors.append(f"{LABELS[table]} #{n}: “{col}” is empty.")
                key = (row.get("key") if table == "preferences" else
                       (row.get("item_id"), row.get("check_date")) if table == "safety_checks"
                       else row.get("id"))
                if key in seen:
                    v.errors.append(f"{LABELS[table]} contains a duplicate record.")
                seen.add(key)
                if table == "preferences" and isinstance(row.get("key"), str):
                    if not _PREF_KEY.match(row["key"]):
                        v.errors.append("A setting has an invalid name.")
                    else:
                        problem = _pref_problem(row["key"], row.get("value"))
                        if problem:
                            v.errors.append(f"Setting “{row['key']}” {problem}.")
            ids[table] = {r.get("id") for r in rows}
    if v.errors:
        return v
    for table, col, parent, nullable in [("task_steps", "task_id", "tasks", False),
                                         ("safety_checks", "item_id", "safety_items", False),
                                         ("schedule_items", "task_id", "tasks", True)]:
        if table in tables and parent in tables:
            for row in tables[table]:
                ref = row.get(col)
                if ref is None and nullable:
                    continue
                if ref not in ids[parent]:
                    v.errors.append(f"{LABELS[table]} refer to a missing record in {LABELS[parent].lower()}.")
                    break
        elif table in tables and tables[table]:
            v.errors.append(f"{LABELS[table]} are present but “{LABELS[parent]}” are missing.")
    return v


def describe_restore(data):
    """[(label, current_rows, backup_rows, note)] so the user sees what is replaced."""
    v = validate_backup(data)
    rows = []
    with db.connect() as conn:
        for table in TABLES:
            if table == "reflections" and not v.includes_reflections:
                current = conn.execute("SELECT COUNT(*) FROM reflections").fetchone()[0]
                rows.append((LABELS[table], current, None, "kept as they are (not in this backup)"))
                continue
            if table not in data.get("tables", {}):
                continue
            current = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            rows.append((LABELS[table], current, v.counts.get(table, 0), "replaced"))
    return rows


# --------------------------------------------------------------- restore
def backup_dir():
    return db.DB_PATH.parent / "backups"


def snapshot_database(label="snapshot"):
    """Consistent copy of the live database (SQLite backup API). Returns the file path."""
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"neuronest_{label}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
    src = sqlite3.connect(db.DB_PATH, timeout=10)
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    if not path.exists() or path.stat().st_size == 0:
        raise BackupError("Could not save a safety copy of your current data, so nothing was changed.")
    return path


def restore(data):
    """Validate, snapshot the current database, then replace data in one transaction.

    Returns the path of the safety copy. On any failure the data is left unchanged.
    """
    result = validate_backup(data)
    if not result.ok:
        raise BackupError("This backup cannot be restored: " + " ".join(result.errors[:3]))
    safety_copy = snapshot_database("before_restore")
    tables = data["tables"]
    try:
        with db.connect() as conn:
            for table in reversed(TABLES):
                if table == "reflections" and "reflections" not in tables:
                    continue
                if table in tables:
                    if table == "preferences":
                        conn.execute("DELETE FROM preferences WHERE key != 'schema_version'")
                    else:
                        conn.execute(f"DELETE FROM {table}")
            for table in TABLES:
                if table not in tables:
                    continue
                cols = list(_schema(conn, table))
                for row in tables[table]:
                    if table == "preferences" and row["key"] in SKIP_PREFS:
                        continue
                    use = [c for c in cols if c in row]
                    values = [int(row[c]) if isinstance(row[c], bool) else row[c] for c in use]
                    conn.execute(f"INSERT INTO {table} ({', '.join(use)}) VALUES "
                                 f"({', '.join('?' * len(use))})", values)
            # never re-seed defaults over restored data
            for flag in ("seeded_routines", "seeded_safety"):
                conn.execute("INSERT OR IGNORE INTO preferences (key, value) VALUES (?, '1')", (flag,))
    except Exception as err:
        raise BackupError("The restore failed, so your data was not changed. "
                          f"A safety copy is at {safety_copy}. ({type(err).__name__})")
    return safety_copy
