"""Offline regression checks for monthly roster planning and validation.

Run from the project folder with: python tests/scheduler_checks.py
No live Supabase data is read or changed.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.scheduling.engine import compare_entries, coverage_report, generate_month, validate_month, would_exceed_daily_allocation


def sample_data() -> dict[str, list[dict]]:
    return {
        "employees": [{"id": "e1", "employee_code": "E001", "first_name": "Aarav", "last_name": "Mehta", "pod_id": "p1", "active": True}],
        "brands": [{"id": "b1", "name": "Sample Brand", "active": True}],
        "processes": [{"id": "pr1", "code": "CS", "name": "Customer Support", "active": True}],
        "pods": [{"id": "p1", "name": "North Pod", "lead_employee_id": "e1"}],
        "employee_assignments": [{"id": "a1", "employee_id": "e1", "brand_id": "b1", "process_id": "pr1", "allocation_percent": 100, "shift_name": "day", "starts_on": "2024-01-01", "active": True}],
        "work_rules": [{"id": "w1", "brand_id": "b1", "process_id": "pr1", "operating_weekdays": [0, 1, 2, 3, 4, 5, 6], "works_on_public_holidays": True, "min_staff_weekday": 1, "min_staff_saturday": 1, "min_staff_sunday": 1, "effective_from": "2024-01-01"}],
        "employee_availability": [], "weekly_off_rules": [], "public_holidays": [],
    }


def _entry(result: dict, employee_id: str, day: str) -> dict:
    return next(row for row in result["entries"] if row["employee_id"] == employee_id and row["assignment_date"] == day)


def check_monthly_coverage() -> None:
    result = generate_month(sample_data(), 2026, 12)
    assert len(result["entries"]) == 31
    assert result["summary"]["coverage_gaps"] == 0
    assert result["status"] == "validated"
    assert all(row["scheduled"] >= row["required"] for row in result["coverage"])


def check_approved_leave_creates_gap() -> None:
    data = sample_data()
    data["employee_availability"].append({"employee_id": "e1", "availability_date": "2026-12-01", "availability_type": "planned_leave", "approval_status": "approved"})
    result = generate_month(data, 2026, 12)
    assert _entry(result, "e1", "2026-12-01")["status"] == "leave"
    assert any(row["conflict_type"] == "coverage_gap" and row["conflict_date"] == "2026-12-01" for row in result["conflicts"])
    assert result["status"] == "draft"


def check_required_and_preferred_weekly_offs() -> None:
    required = sample_data()
    required["weekly_off_rules"].append({"employee_id": "e1", "day_of_week": 2, "effective_from": "2026-12-01", "effective_to": "2026-12-31", "is_preferred": False})
    required_result = generate_month(required, 2026, 12)
    assert _entry(required_result, "e1", "2026-12-01")["status"] == "weekly_off"
    assert any(row["conflict_type"] == "coverage_gap" and row["conflict_date"] == "2026-12-01" for row in required_result["conflicts"])

    preferred = sample_data()
    preferred["weekly_off_rules"].append({"employee_id": "e1", "day_of_week": 2, "effective_from": "2026-12-01", "effective_to": "2026-12-31", "is_preferred": True})
    preferred_result = generate_month(preferred, 2026, 12)
    assert _entry(preferred_result, "e1", "2026-12-01")["status"] == "working"
    assert any(row["conflict_type"] == "preferred_weekly_off" and row["conflict_date"] == "2026-12-01" for row in preferred_result["conflicts"])


def check_holiday_calendar() -> None:
    data = sample_data()
    data["work_rules"][0]["works_on_public_holidays"] = False
    data["public_holidays"].append({"holiday_date": "2026-12-01", "name": "Demo holiday", "applies_to_all": True})
    result = generate_month(data, 2026, 12)
    assert _entry(result, "e1", "2026-12-01")["status"] == "public_holiday"
    assert not any(row["date"] == "2026-12-01" for row in result["coverage"])
    assert result["summary"]["coverage_gaps"] == 0


def check_warning_paths() -> None:
    pending = sample_data()
    pending["employee_availability"].append({"employee_id": "e1", "availability_date": "2026-12-01", "availability_type": "planned_leave", "approval_status": "pending"})
    pending_result = generate_month(pending, 2026, 12)
    assert _entry(pending_result, "e1", "2026-12-01")["status"] == "working"
    assert any(row["conflict_type"] == "pending_availability" and row["severity"] == "warning" for row in pending_result["conflicts"])

    missing_rule = sample_data()
    missing_rule["work_rules"] = []
    missing_result = generate_month(missing_rule, 2026, 12)
    assert any(row["conflict_type"] == "missing_work_rule" and row["severity"] == "warning" for row in missing_result["conflicts"])

    date_gap = sample_data()
    date_gap["work_rules"][0]["effective_from"] = "2026-12-05"
    gap_result = generate_month(date_gap, 2026, 12)
    assert any(row["conflict_type"] == "work_rule_date_gap" and row["severity"] == "warning" for row in gap_result["conflicts"])

    regional = sample_data()
    regional["public_holidays"].append({"holiday_date": "2026-12-01", "name": "Regional demo holiday", "region": "North", "applies_to_all": False})
    regional_result = generate_month(regional, 2026, 12)
    assert any(row["conflict_type"] == "regional_holiday_unmapped" and row["severity"] == "warning" for row in regional_result["conflicts"])


def check_manual_change_validation_and_comparison() -> None:
    data = sample_data()
    generated = generate_month(data, 2026, 12)
    changed = [dict(row) for row in generated["entries"]]
    first_working = next(row for row in changed if row["status"] == "working")
    first_working.update({"status": "leave", "brand_id": None, "process_id": None, "shift_name": None})
    conflicts = validate_month(data, 2026, 12, changed)
    assert any(row["conflict_type"] == "coverage_gap" for row in conflicts)
    diff = compare_entries(generated["entries"], changed, {"e1": "Aarav Mehta"})
    assert len(diff) == 1
    assert diff[0]["Employee"] == "Aarav Mehta"


def check_hard_conflicts_and_multi_assignment_limits() -> None:
    data = sample_data()
    data["brands"].append({"id": "b2", "name": "Second Brand", "active": True})
    data["processes"].append({"id": "pr2", "code": "QA", "name": "Quality", "active": True})
    data["employee_assignments"].append({"id": "a2", "employee_id": "e1", "brand_id": "b2", "process_id": "pr2", "allocation_percent": 60, "shift_name": "night", "starts_on": "2024-01-01", "active": True})
    data["employee_assignments"][0]["allocation_percent"] = 60
    data["work_rules"].append({"id": "w2", "brand_id": "b2", "process_id": "pr2", "operating_weekdays": [0, 1, 2, 3, 4, 5, 6], "works_on_public_holidays": True, "min_staff_weekday": 1, "min_staff_saturday": 1, "min_staff_sunday": 1, "effective_from": "2024-01-01"})
    result = generate_month(data, 2026, 12)
    assert result["summary"]["coverage_gaps"] > 0  # one employee cannot fill both 60% posts at once
    day = "2026-12-01"
    manual = [
        {"employee_id": "e1", "assignment_date": day, "brand_id": "b1", "process_id": "pr1", "status": "working", "shift_name": "day"},
        {"employee_id": "e1", "assignment_date": day, "brand_id": "b2", "process_id": "pr2", "status": "working", "shift_name": "night"},
    ]
    conflicts = validate_month(data, 2026, 12, manual)
    kinds = {row["conflict_type"] for row in conflicts}
    assert "allocation_overload" in kinds
    assert "incompatible_shifts" in kinds


def check_assignment_overlap_validation() -> None:
    future_assignment = [{
        "id": "existing", "employee_id": "e1", "allocation_percent": 50,
        "starts_on": "2026-02-01", "ends_on": None, "active": True,
    }]
    assert would_exceed_daily_allocation(future_assignment, "e1", "2026-01-01", None, 60)
    assert not would_exceed_daily_allocation(future_assignment, "e1", "2026-01-01", "2026-01-31", 60)

    edit_rows = [
        {"id": "editing", "employee_id": "e1", "allocation_percent": 50, "starts_on": "2026-01-01", "ends_on": None, "active": True},
        {"id": "later", "employee_id": "e1", "allocation_percent": 50, "starts_on": "2026-02-01", "ends_on": None, "active": True},
    ]
    assert not would_exceed_daily_allocation(
        edit_rows, "e1", "2026-01-01", None, 50, exclude_assignment_id="editing",
    )


def check_saved_coverage_report_includes_gaps() -> None:
    data = sample_data()
    entries = [dict(row) for row in generate_month(data, 2026, 12)["entries"]]
    dec_first = next(row for row in entries if row["assignment_date"] == "2026-12-01")
    dec_first.update({"status": "leave", "brand_id": None, "process_id": None, "shift_name": None})
    report = coverage_report(data, 2026, 12, entries)
    first_day = next(row for row in report if row["date"] == "2026-12-01")
    assert first_day["required"] == 1
    assert first_day["scheduled"] == 0
    assert first_day["gap"] == 1


def check_realistic_seed_dataset_offline() -> None:
    from data import seed_data

    captured: dict[str, list[dict]] = {}
    original_client, original_upsert = seed_data.get_client, seed_data.upsert
    try:
        seed_data.get_client = lambda: object()
        seed_data.upsert = lambda _client, table, rows: captured.setdefault(table, []).extend(rows)
        seed_data.main()
    finally:
        seed_data.get_client, seed_data.upsert = original_client, original_upsert

    pods_by_id: dict[str, dict] = {}
    for row in captured["pods"]:
        pods_by_id.setdefault(row["id"], {}).update(row)
    data = {key: captured.get(key, []) for key in (
        "employees", "brands", "processes", "employee_assignments", "work_rules",
        "employee_availability", "weekly_off_rules", "public_holidays",
    )}
    data["pods"] = list(pods_by_id.values())
    assert len(data["employees"]) == 30
    assert len(data["brands"]) == 25
    assert len(data["pods"]) == 5
    assert all(rule.get("effective_to") is None for rule in data["work_rules"])
    assigned_by_brand: dict[str, set[str]] = {}
    for row in data["employee_assignments"]:
        assigned_by_brand.setdefault(row["brand_id"], set()).add(row["employee_id"])
    assert sum(len(employee_ids) == 1 for employee_ids in assigned_by_brand.values()) == 20

    result = generate_month(data, 2026, 2)
    assert result["summary"]["employees"] == 30
    assert len(result["entries"]) >= 30 * 28  # an employee can have multiple compatible process rows on one date
    assert sum(row["status"] == "leave" for row in result["entries"]) == 6
    assert sum(row["status"] == "comp_off" for row in result["entries"]) == 6
    assert result["summary"]["coverage_gaps"] > 0  # approved February leave is uncovered in the single-worker sample
    assert not any(row["conflict_type"] == "preferred_weekly_off" for row in result["conflicts"])
    unsafe = {"approved_unavailability", "hard_weekly_off", "allocation_overload", "incompatible_shifts", "invalid_assignment"}
    assert not any(row["conflict_type"] in unsafe for row in result["conflicts"])
    report = coverage_report(data, 2026, 2, result["entries"])
    assert sum(row["gap"] > 0 for row in report) == result["summary"]["coverage_gaps"]

    december = generate_month(data, 2026, 12)
    assert december["summary"]["coverage_gaps"] == 0
    assert december["summary"]["errors"] == 0
    assert december["summary"]["warnings"] == 0
    assert december["status"] == "validated"


def check_larger_roster() -> None:
    data = sample_data()
    data["employees"] = []
    data["brands"] = []
    data["employee_assignments"] = []
    data["work_rules"] = []
    for index in range(30):
        employee_id = f"e{index:02d}"
        brand_index = index if index < 25 else index - 25
        brand_id = f"b{brand_index:02d}"
        data["employees"].append({"id": employee_id, "employee_code": employee_id, "first_name": "Worker", "last_name": str(index), "active": True})
        if brand_index < 25 and not any(row["id"] == brand_id for row in data["brands"]):
            data["brands"].append({"id": brand_id, "name": f"Brand {brand_index}", "active": True})
        data["employee_assignments"].append({"id": f"a{index}", "employee_id": employee_id, "brand_id": brand_id, "process_id": "pr1", "allocation_percent": 100, "shift_name": "day", "starts_on": "2024-01-01", "active": True})
    for index in range(25):
        data["work_rules"].append({"id": f"w{index}", "brand_id": f"b{index:02d}", "process_id": "pr1", "operating_weekdays": [0, 1, 2, 3, 4, 5, 6], "works_on_public_holidays": True, "min_staff_weekday": 1, "min_staff_saturday": 1, "min_staff_sunday": 1, "effective_from": "2024-01-01"})
    result = generate_month(data, 2026, 12)
    assert result["summary"]["employees"] == 30
    assert result["summary"]["coverage_gaps"] == 0
    assert result["status"] == "validated"


def main() -> None:
    checks = [
        check_monthly_coverage,
        check_approved_leave_creates_gap,
        check_required_and_preferred_weekly_offs,
        check_holiday_calendar,
        check_warning_paths,
        check_manual_change_validation_and_comparison,
        check_hard_conflicts_and_multi_assignment_limits,
        check_assignment_overlap_validation,
        check_saved_coverage_report_includes_gaps,
        check_realistic_seed_dataset_offline,
        check_larger_roster,
    ]
    for check in checks:
        check()
        print(f"PASS: {check.__name__}")
    print(f"All {len(checks)} scheduler checks passed.")


if __name__ == "__main__":
    main()

