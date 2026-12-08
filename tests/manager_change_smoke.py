"""Focused offline scheduler regression check.

Run with: python tests/manager_change_smoke.py
No live Supabase data is touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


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


def check_solver_detects_change() -> None:
    from src.scheduling.engine import generate_month, validate_month

    data = sample_data()
    generated = generate_month(data, 2026, 12)
    assert generated["summary"]["coverage_gaps"] == 0
    changed = [dict(row) for row in generated["entries"]]
    first_working = next(row for row in changed if row["status"] == "working")
    first_working.update({"status": "leave", "brand_id": None, "process_id": None, "shift_name": None})
    conflicts = validate_month(data, 2026, 12, changed)
    assert any(row["conflict_type"] == "coverage_gap" for row in conflicts)


if __name__ == "__main__":
    check_solver_detects_change()
    print("PASS: solver generation and manager-change coverage validation")
