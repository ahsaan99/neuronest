import copy
import json
import sqlite3

import pytest

import backup


@pytest.fixture
def populated(temp_db):
    tid = temp_db.add_task("Essay", "10:00", "Important", "notes")
    temp_db.add_steps(tid, ["outline", "draft"])
    temp_db.add_reflection("very private thought", "What went well today?")
    temp_db.add_thought("a thought")
    temp_db.add_captured_items([("Idea", "volcano")])
    temp_db.add_routine_template("Stretch")
    temp_db.set_routine(temp_db.get_routines()[0]["id"], True)
    temp_db.set_setting("planning_style", "Structured")
    temp_db.set_setting("focus_minutes", 45)
    temp_db.set_setting("reduce_motion", True)
    temp_db.set_safety_check(temp_db.get_safety_items()[0]["id"], True)
    temp_db.save_plan("2026-05-05", [dict(task_id=tid, title="Essay", kind="task", start=600, end=660)])
    return temp_db


# ---------------------------------------------------------------- creation
def test_export_contains_expected_data(populated):
    data = backup.export_data(include_reflections=False)
    assert data["app"] == "NeuronestAI" and data["format_version"] == backup.FORMAT_VERSION
    t = data["tables"]
    assert t["tasks"][0]["title"] == "Essay" and len(t["task_steps"]) == 2
    assert len(t["routine_templates"]) == 6 and t["routines"] and t["schedule_items"]
    assert any(r["key"] == "planning_style" and r["value"] == "Structured" for r in t["preferences"])
    assert t["safety_items"] and t["safety_checks"] and t["thoughts"] and t["captured_items"]
    assert all(r["key"] != "schema_version" for r in t["preferences"])


def test_reflections_excluded_by_option_and_never_leak(populated):
    without = backup.to_json_bytes(backup.export_data(include_reflections=False)).decode()
    assert "very private thought" not in without and '"reflections"' not in without
    with_ = backup.export_data(include_reflections=True)
    assert with_["includes_reflections"] is True
    assert with_["tables"]["reflections"][0]["content"] == "very private thought"


def test_export_is_valid_json_and_validates(populated):
    raw = backup.to_json_bytes(backup.export_data(True))
    data = backup.parse_backup(raw)
    v = backup.validate_backup(data)
    assert v.ok, v.errors and v.includes_reflections and v.counts["tasks"] == 1
    assert backup.default_filename().endswith(".json")


# -------------------------------------------------------------- validation
def good(populated):
    return backup.export_data(True)


@pytest.mark.parametrize("raw,msg", [(b"not json", "not valid JSON"), (b"\xff\xfe\x00", "not a text"),
                                     (b"x" * (backup.MAX_BACKUP_BYTES + 1), "too large")])
def test_parse_rejects_unreadable_files(raw, msg):
    with pytest.raises(backup.BackupError, match=msg):
        backup.parse_backup(raw)


def mutate(data, fn):
    d = copy.deepcopy(data)
    fn(d)
    return backup.validate_backup(d)


def test_validation_rejects_bad_structure(populated):
    d = good(populated)
    assert not backup.validate_backup([1, 2]).ok
    assert not backup.validate_backup({}).ok
    assert any("not created by Neuronest" in e for e in mutate(d, lambda x: x.update(app="Other")).errors)
    assert any("newer version" in e for e in mutate(d, lambda x: x.update(format_version=99)).errors)
    assert any("format version" in e for e in mutate(d, lambda x: x.update(format_version="1")).errors)
    assert any("no data section" in e for e in mutate(d, lambda x: x.update(tables=[])).errors)
    assert any("not a list" in e for e in mutate(d, lambda x: x["tables"].update(tasks={"a": 1})).errors)


def test_validation_rejects_bad_records(populated):
    d = good(populated)
    assert any("missing “title”" in e for e in mutate(d, lambda x: x["tables"]["tasks"][0].pop("title")).errors)
    assert any("wrong type" in e for e in mutate(d, lambda x: x["tables"]["tasks"][0].update(completed="yes")).errors)
    assert any("wrong type" in e for e in mutate(d, lambda x: x["tables"]["tasks"][0].update(title=5)).errors)
    assert any("duplicate" in e for e in mutate(d, lambda x: x["tables"]["tasks"].append(
        dict(x["tables"]["tasks"][0]))).errors)
    assert any("missing “id”" in e for e in mutate(d, lambda x: x["tables"]["tasks"][0].pop("id")).errors)


def test_validation_rejects_broken_relationships(populated):
    d = good(populated)
    assert any("missing record" in e for e in mutate(d, lambda x: x["tables"]["task_steps"][0].update(task_id=999)).errors)
    assert any("missing record" in e for e in mutate(d, lambda x: x["tables"]["safety_checks"][0].update(item_id=999)).errors)
    assert not mutate(d, lambda x: x["tables"].pop("tasks")).ok  # steps without tasks


def test_validation_rejects_bad_settings(populated):
    d = good(populated)
    def bad(value, key="planning_style"):
        def f(x):
            for r in x["tables"]["preferences"]:
                if r["key"] == key:
                    r["value"] = value
        return mutate(d, f)
    assert any("planning_style" in e for e in bad("Chaos").errors)
    assert any("focus_minutes" in e for e in bad("9999", "focus_minutes").errors)
    assert any("must be 0 or 1" in e for e in bad("maybe", "reduce_motion").errors)


def test_unknown_sections_are_warned_not_trusted(populated):
    d = good(populated)
    v = mutate(d, lambda x: x["tables"].update(sqlite_master=[{"id": 1}]))
    assert v.ok and any("sqlite_master" in w for w in v.warnings)


def test_sql_injection_looking_content_is_just_data(populated):
    d = good(populated)
    d["tables"]["tasks"][0]["title"] = "x'); DROP TABLE tasks;--"
    populated.DB_PATH.exists()
    backup.restore(d)
    assert populated.get_tasks()[0]["title"] == "x'); DROP TABLE tasks;--"
    assert len(populated.get_tasks()) == 1


# ----------------------------------------------------------------- restore
def test_restore_replaces_data_and_creates_safety_copy_first(populated):
    snapshot = backup.export_data(True)
    # change everything after the backup
    populated.add_task("Added later")
    populated.set_setting("planning_style", "Flexible")
    populated.delete_all_reflections()
    populated.add_reflection("newer reflection")
    safety = backup.restore(snapshot)
    # data is back as of the backup
    assert [t["title"] for t in populated.get_tasks()] == ["Essay"]
    assert populated.get_settings()["planning_style"] == "Structured"
    assert [r["content"] for r in populated.get_reflections()] == ["very private thought"]
    assert len(populated.get_steps(populated.get_tasks()[0]["id"])) == 2
    assert populated.get_plan("2026-05-05")[0]["title"] == "Essay"
    assert populated.get_safety_checks()
    # the safety copy holds the state BEFORE the restore
    assert safety.exists() and safety.parent == backup.backup_dir()
    con = sqlite3.connect(safety)
    titles = {r[0] for r in con.execute("SELECT title FROM tasks")}
    reflections = [r[0] for r in con.execute("SELECT content FROM reflections")]
    con.close()
    assert titles == {"Essay", "Added later"} and reflections == ["newer reflection"]


def test_restore_without_reflections_keeps_current_reflections(populated):
    snapshot = backup.export_data(include_reflections=False)
    populated.delete_all_reflections(); populated.add_reflection("keep me")
    backup.restore(snapshot)
    assert [r["content"] for r in populated.get_reflections()] == ["keep me"]
    rows = backup.describe_restore(snapshot)
    refl = [r for r in rows if r[0].startswith("Reflection")][0]
    assert refl[2] is None and "kept" in refl[3]


def test_describe_restore_lists_what_will_be_replaced(populated):
    data = backup.export_data(True)
    populated.add_task("extra")
    rows = {label: (cur, inc, note) for label, cur, inc, note in backup.describe_restore(data)}
    assert rows["Tasks"] == (2, 1, "replaced")
    assert rows["Task steps"][1] == 2


def test_invalid_backup_is_refused_and_nothing_changes(populated):
    d = good(populated)
    d["tables"]["task_steps"][0]["task_id"] = 999
    before = [t["title"] for t in populated.get_tasks()]
    with pytest.raises(backup.BackupError, match="cannot be restored"):
        backup.restore(d)
    assert [t["title"] for t in populated.get_tasks()] == before
    assert not backup.backup_dir().exists() or not list(backup.backup_dir().glob("*before_restore*"))


def test_failed_restore_rolls_back_everything(populated, monkeypatch):
    snapshot = backup.export_data(True)
    populated.add_task("Only in current data")
    ok = backup.validate_backup(snapshot)          # validate first, with the real schema reader
    assert ok.ok
    real, real_validate = backup._schema, backup.validate_backup

    def flaky(conn, table):
        if table == "task_steps":       # fail part-way, after tasks were already replaced
            raise sqlite3.OperationalError("disk problem")
        return real(conn, table)
    monkeypatch.setattr(backup, "_schema", flaky)
    monkeypatch.setattr(backup, "validate_backup", lambda d: ok)
    with pytest.raises(backup.BackupError, match="your data was not changed"):
        backup.restore(snapshot)
    monkeypatch.setattr(backup, "_schema", real)           # undo only our two patches
    monkeypatch.setattr(backup, "validate_backup", real_validate)
    titles = sorted(t["title"] for t in populated.get_tasks())
    assert titles == ["Essay", "Only in current data"]       # untouched
    assert list(backup.backup_dir().glob("*before_restore*"))  # safety copy still made


def test_restore_never_reseeds_defaults_over_restored_data(temp_db):
    for t in temp_db.list_routine_templates():
        temp_db.remove_routine_template(t["id"])
    snapshot = backup.export_data()
    temp_db.restore_default_routines()
    backup.restore(snapshot)
    temp_db.init_db()
    assert temp_db.list_routine_templates() == []


def test_roundtrip_into_empty_database_is_lossless(populated, tmp_path, monkeypatch):
    data = json.loads(backup.to_json_bytes(backup.export_data(True)))
    monkeypatch.setattr(populated, "DB_PATH", tmp_path / "fresh.db")
    populated.init_db()
    backup.restore(data)
    again = json.loads(backup.to_json_bytes(backup.export_data(True)))
    again["exported_at"] = data["exported_at"]
    assert again == data


def test_snapshot_database_is_a_readable_copy(populated):
    path = backup.snapshot_database("manual")
    con = sqlite3.connect(path)
    assert con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
    con.close()
