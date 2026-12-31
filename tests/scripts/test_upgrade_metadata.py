"""Manifest and pre-write guards exercised with in-memory connectors only."""

from datetime import date
import json

import pytest

from test_upgrade_and_manifest import fake_store, upgrade_mod


@pytest.mark.parametrize(("field", "value"), [
    ("document_code", "900/QĐ-TEST"),
    ("issued_date", date(2024, 1, 15)),
    ("effective_from", date(2028, 2, 29)),
    ("effective_to", date(2029, 12, 31)),
])
def test_changed_metadata_outside_pilot_is_protected(fake_store, field, value):
    f = fake_store
    f.docs[0].setdefault(field, None)
    f.docs[-1][field] = value
    result = upgrade_mod.verify_against_baseline(f.args)
    assert not result["ok"]
    assert any(field in issue and f.docs[-1]["id"] in issue for issue in result["issues"])
    with pytest.raises(SystemExit, match=field):
        upgrade_mod.apply_plan(f.args)
    f.open_rw.assert_not_called()
    f.write.assert_not_called()


@pytest.mark.parametrize("field", ["document_code", "issued_date", "effective_from", "effective_to"])
def test_metadata_cleared_after_read_only_check(fake_store, field):
    f = fake_store
    f.docs[0].update(
        document_code="900/QĐ-TEST",
        issued_date=date(2025, 5, 10),
        effective_from=date(2025, 6, 15),
        effective_to=date(2027, 6, 15),
        validity_mode="BOUNDED",
    )
    plan = upgrade_mod.collect_inventory(f.args)
    f.path.write_text(json.dumps(plan))
    assert "900/QĐ-TEST" not in f.path.read_text()
    f.docs[0]["issued_date"] = "2025-05-10"
    f.docs[0]["effective_from"] = "2025-06-15"
    f.docs[0]["effective_to"] = "2027-06-15"
    assert upgrade_mod.verify_against_baseline(f.args)["ok"]

    def change_on_open(_):
        f.docs[0][field] = None
        return f.open_rw.return_value

    f.open_rw.side_effect = change_on_open
    with pytest.raises(SystemExit, match=f.docs[0]["id"]):
        upgrade_mod.apply_plan(f.args)
    f.open_rw.assert_called_once()
    f.write.assert_not_called()


@pytest.mark.parametrize("field", ["document_code", "issued_date", "effective_from", "effective_to"])
def test_missing_metadata_digest_is_not_proof_of_null(fake_store, field):
    f = fake_store
    del f.plan["items"][0][f"{field}_hash"]
    f.plan["manifest_checksum"] = upgrade_mod._manifest_checksum(f.plan)
    f.plan["plan_checksum"] = upgrade_mod._plan_checksum(f.plan)
    f.path.write_text(json.dumps(f.plan))
    verify_res = upgrade_mod.verify_against_baseline(f.args)
    assert not verify_res["ok"]
    assert any(field in iss and "lập lại baseline" in iss for iss in verify_res["issues"])
    with pytest.raises(SystemExit, match=field):
        upgrade_mod.apply_plan(f.args)
    f.open_rw.assert_not_called()
    f.write.assert_not_called()


@pytest.mark.parametrize(("field", "value"), [
    ("document_code", "901/QĐ-TEST"),
    ("issued_date", "2025-02-01"),
    ("effective_from", "2027-05-01"),
    ("effective_to", "2028-12-31"),
])
def test_metadata_change_at_checkpoint_stops_derived_writes(fake_store, field, value):
    f = fake_store

    def at_checkpoint():
        f.docs[0][field] = value

    f.open_rw.return_value.commit.side_effect = at_checkpoint
    result = upgrade_mod.apply_plan(f.args)
    assert result["failed"] == 1 and result["succeeded"] == 0
    assert "sau checkpoint" in result["details"][0]["error"]
    assert all("upgrade_checkpoints" in call.args[0] for call in f.write.call_args_list)


@pytest.mark.parametrize("omitted", ["document_code", "issued_date", "effective_from", "effective_to"])
def test_omitted_sql_column_and_allowed_exemption_rejected(fake_store, tmp_path, omitted):
    f = fake_store
    full_row = {k: None for k in upgrade_mod.SOURCE_METADATA_FIELDS}
    item = upgrade_mod._source_metadata_hashes(full_row)
    assert upgrade_mod._metadata_matches(item, full_row) is True
    partial_row = {k: v for k, v in full_row.items() if k != omitted}
    assert upgrade_mod._metadata_matches(item, partial_row) is False

    allowed = tmp_path / "allowed_meta.json"
    allowed.write_text(json.dumps({f.docs[0]["id"]: [omitted]}), encoding="utf-8")
    f.args.allowed_changes_file = str(allowed)
    res = upgrade_mod.verify_against_baseline(f.args)
    assert not res["ok"]
    assert any("allowed-changes-file" in iss for iss in res["issues"])
