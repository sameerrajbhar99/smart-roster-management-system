"""Monthly roster planning over the  Supabase schema."""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from ortools.sat.python import cp_model


def month_dates(year: int, month: int) -> list[date]:
    last_day = calendar.monthrange(year, month)[1]
    return [date(year, month, day) for day in range(1, last_day + 1)]


def _date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _covers(row: dict, day: date, start_key: str, end_key: str) -> bool:
    start, end = _date(row.get(start_key)), _date(row.get(end_key))
    return start is not None and start <= day and (end is None or day <= end)


def would_exceed_daily_allocation(
    assignments: list[dict], employee_id: str, starts_on: Any, ends_on: Any,
    allocation_percent: int, exclude_assignment_id: str | None = None,
) -> bool:
    """Check allocation across every date where the proposed assignment overlaps.

    Allocation can only increase at an assignment's start date, so checking the
    proposed start plus overlapping assignment start dates finds the maximum.
    """
    target_start, target_end = _date(starts_on), _date(ends_on)
    if target_start is None:
        raise ValueError("An assignment start date is required.")
    if target_end is not None and target_end < target_start:
        raise ValueError("Assignment end date must not be before its start date.")

    relevant: list[tuple[date, date | None, int]] = []
    check_dates = {target_start}
    for row in assignments:
        if row.get("id") == exclude_assignment_id or not row.get("active") or row.get("employee_id") != employee_id:
            continue
        row_start, row_end = _date(row.get("starts_on")), _date(row.get("ends_on"))
        if row_start is None or (target_end is not None and row_start > target_end):
            continue
        if row_end is not None and row_end < target_start:
            continue
        relevant.append((row_start, row_end, int(row.get("allocation_percent", 100) or 100)))
        if row_start > target_start:
            check_dates.add(row_start)

    for day in check_dates:
        if target_end is not None and day > target_end:
            continue
        total = int(allocation_percent)
        total += sum(value for start, end, value in relevant if start <= day and (end is None or day <= end))
        if total > 100:
            return True
    return False


def _active_rule(rules: list[dict], pair: tuple[str, str], day: date) -> dict | None:
    matching = [
        row for row in rules
        if (row.get("brand_id"), row.get("process_id")) == pair
        and _covers(row, day, "effective_from", "effective_to")
    ]
    return max(matching, key=lambda r: str(r.get("effective_from", "")), default=None)


def _active_weekly_offs(rows: list[dict], employee_id: str, day: date) -> list[dict]:
    return [
        row for row in rows
        if row.get("employee_id") == employee_id
        and int(row.get("day_of_week", -1)) == (day.weekday() + 1) % 7
        and _covers(row, day, "effective_from", "effective_to")
    ]


def _global_holidays(rows: list[dict], days: list[date]) -> dict[date, list[dict]]:
    month_set = set(days)
    result: dict[date, list[dict]] = defaultdict(list)
    for row in rows:
        day = _date(row.get("holiday_date"))
        if day in month_set and row.get("applies_to_all", True):
            result[day].append(row)
    return result


def _availability_by_employee(rows: list[dict], days: list[date]) -> dict[tuple[str, date], list[dict]]:
    month_set = set(days)
    result: dict[tuple[str, date], list[dict]] = defaultdict(list)
    for row in rows:
        day = _date(row.get("availability_date"))
        if day in month_set:
            result[(row.get("employee_id"), day)].append(row)
    return result


def _operating(rule: dict, day: date, is_public_holiday: bool) -> bool:
    # PostgreSQL DOW is Sunday=0 through Saturday=6.
    postgres_dow = (day.weekday() + 1) % 7
    operating_days = {int(value) for value in (rule.get("operating_weekdays") or [])}
    return postgres_dow in operating_days and (
        not is_public_holiday or bool(rule.get("works_on_public_holidays"))
    )


def _minimum(rule: dict, day: date) -> int:
    if day.weekday() == 5:
        key = "min_staff_saturday"
    elif day.weekday() == 6:
        key = "min_staff_sunday"
    else:
        key = "min_staff_weekday"
    return max(0, int(rule.get(key, 0) or 0))


def _conflict(
    kind: str,
    severity: str,
    message: str,
    day: date | None = None,
    employee_id: str | None = None,
    brand_id: str | None = None,
    process_id: str | None = None,
) -> dict:
    return {
        "conflict_type": kind,
        "severity": severity,
        "conflict_date": day.isoformat() if day else None,
        "employee_id": employee_id,
        "brand_id": brand_id,
        "process_id": process_id,
        "message": message,
        "resolved": False,
    }


def generate_month(data: dict[str, list[dict]], year: int, month: int) -> dict:
    """Create one daily row per active employee and solve required daily coverage."""
    days = month_dates(year, month)
    day_set = set(days)
    employees = [row for row in data.get("employees", []) if row.get("active")]
    employee_by_id = {row["id"]: row for row in employees}
    brand_by_id = {row["id"]: row for row in data.get("brands", [])}
    process_by_id = {row["id"]: row for row in data.get("processes", [])}
    active_assignments = [
        row for row in data.get("employee_assignments", [])
        if row.get("active") and row.get("employee_id") in employee_by_id
        and brand_by_id.get(row.get("brand_id"), {}).get("active")
        and process_by_id.get(row.get("process_id"), {}).get("active")
    ]
    work_rules = data.get("work_rules", [])
    weekly_rules = data.get("weekly_off_rules", [])
    availability = _availability_by_employee(data.get("employee_availability", []), days)
    holidays = _global_holidays(data.get("public_holidays", []), days)
    assignment_pairs = {(r.get("brand_id"), r.get("process_id")) for r in active_assignments}
    rule_pairs = {
        (r.get("brand_id"), r.get("process_id")) for r in work_rules
        if brand_by_id.get(r.get("brand_id"), {}).get("active")
        and process_by_id.get(r.get("process_id"), {}).get("active")
    }
    pairs = sorted(assignment_pairs | rule_pairs)

    # Missing calendars are called out. Managers can add the missing rule below;
    # the scheduler won't guess a client's operating days or staffing requirement.
    missing_rules = [
        pair for pair in pairs
        if not any((rule.get("brand_id"), rule.get("process_id")) == pair for rule in work_rules)
    ]
    effective_rule_gaps = [
        (pair, [day for day in days if _active_rule(work_rules, pair, day) is None])
        for pair in assignment_pairs
        if any((rule.get("brand_id"), rule.get("process_id")) == pair for rule in work_rules)
        and any(_active_rule(work_rules, pair, day) is None for day in days)
    ]
    demands: dict[tuple[str, str, date], int] = {}
    candidates: dict[tuple[str, str, date], dict[str, dict]] = {}
    hard_blocked: set[tuple[str, date]] = set()
    preferred_off: set[tuple[str, date]] = set()

    for employee in employees:
        for day in days:
            approved = [
                row for row in availability.get((employee["id"], day), [])
                if row.get("approval_status") == "approved"
            ]
            if any(row.get("availability_type") in {"planned_leave", "comp_off", "unavailable"} for row in approved):
                hard_blocked.add((employee["id"], day))
            offs = _active_weekly_offs(weekly_rules, employee["id"], day)
            if any(not row.get("is_preferred") for row in offs):
                hard_blocked.add((employee["id"], day))
            if any(row.get("is_preferred") for row in offs):
                preferred_off.add((employee["id"], day))

    assignment_by_pair: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in active_assignments:
        assignment_by_pair[(row["brand_id"], row["process_id"])].append(row)

    for pair in pairs:
        for day in days:
            rule = _active_rule(work_rules, pair, day)
            if rule is None:
                continue
            if not _operating(rule, day, bool(holidays.get(day))):
                continue
            minimum = _minimum(rule, day)
            if minimum <= 0:
                continue
            key = (pair[0], pair[1], day)
            demands[key] = minimum
            eligible: dict[str, dict] = {}
            for assignment in assignment_by_pair.get(pair, []):
                employee_id = assignment["employee_id"]
                if employee_id in employee_by_id and _covers(assignment, day, "starts_on", "ends_on") and (employee_id, day) not in hard_blocked:
                    current = eligible.get(employee_id)
                    if current is None or str(assignment.get("starts_on", "")) > str(current.get("starts_on", "")):
                        eligible[employee_id] = assignment
            candidates[key] = eligible

    model = cp_model.CpModel()
    work_vars: dict[tuple[str, str, str, date], Any] = {}
    shortfalls: dict[tuple[str, str, date], Any] = {}
    employee_day_vars: dict[tuple[str, date], list[tuple[Any, int]]] = defaultdict(list)
    employee_day_shifts: dict[tuple[str, date], set[str]] = defaultdict(set)
    shift_choice_vars: dict[tuple[str, date, str], Any] = {}
    objective_terms = []

    for key, minimum in demands.items():
        brand_id, process_id, day = key
        for employee_id, assignment in candidates.get(key, {}).items():
            variable = model.NewBoolVar(f"x_{employee_id}_{brand_id}_{process_id}_{day.isoformat()}")
            work_vars[(employee_id, brand_id, process_id, day)] = variable
            allocation = max(1, int(assignment.get("allocation_percent", 100) or 100))
            employee_day_vars[(employee_id, day)].append((variable, allocation))
            shift_name = str(assignment.get("shift_name") or "day")
            shift_key = (employee_id, day, shift_name)
            if shift_key not in shift_choice_vars:
                shift_choice_vars[shift_key] = model.NewBoolVar(f"shift_{employee_id}_{day.isoformat()}_{shift_name}")
                employee_day_shifts[(employee_id, day)].add(shift_name)
            model.Add(variable <= shift_choice_vars[shift_key])
            objective_terms.append(variable * (31 if (employee_id, day) in preferred_off else 1))
        shortage = model.NewIntVar(0, minimum, f"gap_{brand_id}_{process_id}_{day.isoformat()}")
        shortfalls[key] = shortage
        model.Add(sum(work_vars[(employee_id, brand_id, process_id, day)] for employee_id in candidates.get(key, {})) + shortage == minimum)
        objective_terms.append(shortage * 1000000)

    employee_days: dict[str, list[Any]] = defaultdict(list)
    for (employee_id, day), variable_allocations in employee_day_vars.items():
        model.Add(sum(variable * allocation for variable, allocation in variable_allocations) <= 100)
        model.Add(sum(shift_choice_vars[(employee_id, day, shift)] for shift in employee_day_shifts[(employee_id, day)]) <= 1)
        worked_day = model.NewBoolVar(f"worked_{employee_id}_{day.isoformat()}")
        for variable, _allocation in variable_allocations:
            model.Add(variable <= worked_day)
        model.Add(worked_day <= sum(variable for variable, _allocation in variable_allocations))
        employee_days[employee_id].append(worked_day)

    # Spread required shifts as evenly as eligibility permits.
    workload_vars = []
    for employee in employees:
        employee_id = employee["id"]
        workload = model.NewIntVar(0, len(days), f"load_{employee_id}")
        model.Add(workload == sum(employee_days.get(employee_id, [])))
        workload_vars.append(workload)
    if workload_vars:
        low = model.NewIntVar(0, len(days), "lowest_workload")
        high = model.NewIntVar(0, len(days), "highest_workload")
        model.AddMinEquality(low, workload_vars)
        model.AddMaxEquality(high, workload_vars)
        objective_terms.append((high - low) * 5)
    model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 20.0
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 17
    solve_status = solver.Solve(model)
    if solve_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("The planner could not find a schedule. Try a smaller month or review the inputs.")

    selected: dict[tuple[str, date], list[tuple[dict, str, str]]] = defaultdict(list)
    coverage: dict[tuple[str, str, date], int] = defaultdict(int)
    for (employee_id, brand_id, process_id, day), variable in work_vars.items():
        if solver.Value(variable):
            assignment = candidates[(brand_id, process_id, day)][employee_id]
            selected[(employee_id, day)].append((assignment, brand_id, process_id))
            coverage[(brand_id, process_id, day)] += 1

    entries: list[dict] = []
    for employee_id, employee in employee_by_id.items():
        for day in days:
            picked = selected.get((employee_id, day), [])
            day_availability = availability.get((employee_id, day), [])
            approved = [r for r in day_availability if r.get("approval_status") == "approved"]
            if picked:
                for assignment, brand_id, process_id in picked:
                    entries.append({
                        "employee_id": employee_id, "assignment_date": day.isoformat(),
                        "brand_id": brand_id, "process_id": process_id, "status": "working",
                        "shift_name": assignment.get("shift_name") or "day", "notes": None,
                    })
                continue
            time_off = next((r for r in approved if r.get("availability_type") in {"planned_leave", "unavailable", "comp_off"}), None)
            if time_off and time_off.get("availability_type") == "comp_off":
                status, note = "comp_off", time_off.get("reason")
            elif time_off:
                status, note = "leave", time_off.get("reason") or "Unavailable"
            elif _active_weekly_offs(weekly_rules, employee_id, day):
                status, note = "weekly_off", None
            elif holidays.get(day):
                active_pairs = {
                    (r["brand_id"], r["process_id"]) for r in active_assignments
                    if r.get("employee_id") == employee_id and _covers(r, day, "starts_on", "ends_on")
                }
                open_pairs = any(
                    (rule := _active_rule(work_rules, pair, day)) is not None
                    and _operating(rule, day, True)
                    for pair in active_pairs
                )
                status, note = ("unassigned", "Holiday; assigned process is operating") if open_pairs else ("public_holiday", None)
            else:
                status, note = "unassigned", None
            entries.append({
                "employee_id": employee_id, "assignment_date": day.isoformat(),
                "brand_id": None, "process_id": None, "status": status,
                "shift_name": None, "notes": note,
            })

    conflicts = validate_month(data, year, month, entries, coverage)
    for pair in missing_rules:
        brand_name = brand_by_id.get(pair[0], {}).get("name", "Unknown brand")
        process_name = process_by_id.get(pair[1], {}).get("name", "Unknown process")
        conflicts.append(_conflict(
            "missing_work_rule", "warning",
            f"{brand_name} / {process_name} has assignments but no coverage rule; it was not scheduled.",
            brand_id=pair[0], process_id=pair[1],
        ))
    for pair, uncovered_days in effective_rule_gaps:
        brand_name = brand_by_id.get(pair[0], {}).get("name", "Unknown brand")
        process_name = process_by_id.get(pair[1], {}).get("name", "Unknown process")
        conflicts.append(_conflict(
            "work_rule_date_gap", "warning",
            f"{brand_name} / {process_name} has no effective work rule on {len(uncovered_days)} date(s) in this month; those dates were not scheduled.",
            day=uncovered_days[0], brand_id=pair[0], process_id=pair[1],
        ))
    regional = [r for r in data.get("public_holidays", []) if _date(r.get("holiday_date")) in day_set and not r.get("applies_to_all", True)]
    for holiday in regional:
        conflicts.append(_conflict(
            "regional_holiday_unmapped", "warning",
            f"{holiday.get('name')} is regional, but the employee table has no region field; this holiday was not applied automatically.",
            day=_date(holiday.get("holiday_date")),
        ))

    errors = sum(c["severity"] == "error" for c in conflicts)
    working = sum(entry["status"] == "working" for entry in entries)
    brand_names = {row["id"]: row.get("name", row["id"]) for row in data.get("brands", [])}
    process_names = {row["id"]: row.get("name", row["id"]) for row in data.get("processes", [])}
    coverage_rows = [
        {
            "date": day.isoformat(), "brand_id": brand_id, "process_id": process_id,
            "brand": brand_names.get(brand_id, brand_id),
            "process": process_names.get(process_id, process_id),
            "required": required, "scheduled": coverage.get((brand_id, process_id, day), 0),
            "gap": max(0, required - coverage.get((brand_id, process_id, day), 0)),
        }
        for (brand_id, process_id, day), required in demands.items()
    ]
    return {
        "entries": entries,
        "conflicts": conflicts,
        "coverage": coverage_rows,
        "status": "validated" if errors == 0 else "draft",
        "summary": {
            "employees": len(employees), "working_days": working,
            "coverage_gaps": sum(c["conflict_type"] == "coverage_gap" for c in conflicts),
            "errors": errors,
            "warnings": sum(c["severity"] == "warning" for c in conflicts),
        },
    }


def coverage_report(
    data: dict[str, list[dict]], year: int, month: int, entries: list[dict],
) -> list[dict]:
    """Report required and scheduled staff for every open brand/process day."""
    days = month_dates(year, month)
    day_set = set(days)
    brands = {row["id"]: row for row in data.get("brands", []) if row.get("active")}
    processes = {row["id"]: row for row in data.get("processes", []) if row.get("active")}
    rules = data.get("work_rules", [])
    pairs = {
        (row.get("brand_id"), row.get("process_id")) for row in rules
        if row.get("brand_id") in brands and row.get("process_id") in processes
    }
    holidays = _global_holidays(data.get("public_holidays", []), days)
    scheduled: dict[tuple[str, str, date], int] = defaultdict(int)
    for row in entries:
        day = _date(row.get("assignment_date"))
        if row.get("status") == "working" and day in day_set:
            scheduled[(row.get("brand_id"), row.get("process_id"), day)] += 1

    report = []
    for brand_id, process_id in sorted(pairs):
        for day in days:
            rule = _active_rule(rules, (brand_id, process_id), day)
            if not rule or not _operating(rule, day, bool(holidays.get(day))):
                continue
            required = _minimum(rule, day)
            if required <= 0:
                continue
            count = scheduled.get((brand_id, process_id, day), 0)
            report.append({
                "date": day.isoformat(), "brand_id": brand_id, "process_id": process_id,
                "brand": brands[brand_id].get("name", brand_id),
                "process": processes[process_id].get("name", process_id),
                "required": required, "scheduled": count,
                "gap": max(0, required - count),
            })
    return report


def validate_month(
    data: dict[str, list[dict]], year: int, month: int, entries: list[dict],
    known_coverage: dict[tuple[str, str, date], int] | None = None,
) -> list[dict]:
    """Check daily coverage, availability, rule days, and employee collisions."""
    days = month_dates(year, month)
    day_set = set(days)
    employees = {r["id"]: r for r in data.get("employees", []) if r.get("active")}
    brands = {r["id"]: r for r in data.get("brands", [])}
    processes = {r["id"]: r for r in data.get("processes", [])}
    rules = data.get("work_rules", [])
    assignments = [
        r for r in data.get("employee_assignments", []) if r.get("active")
        and r.get("employee_id") in employees and brands.get(r.get("brand_id"), {}).get("active")
        and processes.get(r.get("process_id"), {}).get("active")
    ]
    holidays = _global_holidays(data.get("public_holidays", []), days)
    availability = _availability_by_employee(data.get("employee_availability", []), days)
    weekly = data.get("weekly_off_rules", [])
    active_entries = [r for r in entries if r.get("status") == "working"]
    conflicts: list[dict] = []
    allocation_per_day: dict[tuple[str, str], int] = defaultdict(int)
    shifts_per_day: dict[tuple[str, str], set[str]] = defaultdict(set)
    coverage: dict[tuple[str, str, date], int] = defaultdict(int)
    for entry in active_entries:
        day = _date(entry.get("assignment_date"))
        employee_id, brand_id, process_id = entry.get("employee_id"), entry.get("brand_id"), entry.get("process_id")
        if not day or day not in day_set:
            continue
        coverage[(brand_id, process_id, day)] += 1
        shifts_per_day[(employee_id, day.isoformat())].add(str(entry.get("shift_name") or "day"))
        matches = [
            a for a in assignments if a.get("employee_id") == employee_id
            and a.get("brand_id") == brand_id and a.get("process_id") == process_id
            and _covers(a, day, "starts_on", "ends_on")
        ]
        if not matches:
            conflicts.append(_conflict("invalid_assignment", "error", "Employee is scheduled outside an active brand/process assignment.", day, employee_id, brand_id, process_id))
        else:
            latest = max(matches, key=lambda r: str(r.get("starts_on", "")))
            allocation_per_day[(employee_id, day.isoformat())] += max(1, int(latest.get("allocation_percent", 100) or 100))
        if any(r.get("approval_status") == "approved" and r.get("availability_type") in {"planned_leave", "comp_off", "unavailable"} for r in availability.get((employee_id, day), [])):
            conflicts.append(_conflict("approved_unavailability", "error", "Employee is scheduled on approved leave, comp-off, or an unavailable date.", day, employee_id, brand_id, process_id))
        off_rows = _active_weekly_offs(weekly, employee_id, day)
        if any(not r.get("is_preferred") for r in off_rows):
            conflicts.append(_conflict("hard_weekly_off", "error", "Employee is scheduled on a required weekly-off day.", day, employee_id, brand_id, process_id))
        rule = _active_rule(rules, (brand_id, process_id), day)
        if rule and not _operating(rule, day, bool(holidays.get(day))):
            conflicts.append(_conflict("closed_day_assignment", "error", "Employee is scheduled when this brand/process is closed.", day, employee_id, brand_id, process_id))
        if any(r.get("is_preferred") for r in off_rows):
            conflicts.append(_conflict("preferred_weekly_off", "warning", "Coverage required work on an employee's preferred weekly-off day.", day, employee_id, brand_id, process_id))
        if any(r.get("approval_status") == "pending" and r.get("availability_type") in {"planned_leave", "comp_off", "unavailable"} for r in availability.get((employee_id, day), [])):
            conflicts.append(_conflict("pending_availability", "warning", "A pending time-off record overlaps this scheduled shift.", day, employee_id, brand_id, process_id))

    for (employee_id, day_text), allocation in allocation_per_day.items():
        if allocation > 100:
            conflicts.append(_conflict("allocation_overload", "error", f"Employee is assigned {allocation}% across simultaneous work on this date.", date.fromisoformat(day_text), employee_id))
    for (employee_id, day_text), shift_names in shifts_per_day.items():
        if len(shift_names) > 1:
            conflicts.append(_conflict("incompatible_shifts", "error", "Employee has assignments in more than one shift on the same date.", date.fromisoformat(day_text), employee_id))

    pairs = {
        (r.get("brand_id"), r.get("process_id")) for r in rules
        if brands.get(r.get("brand_id"), {}).get("active")
        and processes.get(r.get("process_id"), {}).get("active")
    }
    for pair in pairs:
        for day in days:
            rule = _active_rule(rules, pair, day)
            if not rule or not _operating(rule, day, bool(holidays.get(day))):
                continue
            required = _minimum(rule, day)
            if required <= 0:
                continue
            checked_coverage = coverage if known_coverage is None else known_coverage
            count = checked_coverage.get((pair[0], pair[1], day), 0)
            if count < required:
                conflicts.append(_conflict(
                    "coverage_gap", "error",
                    f"{brands.get(pair[0], {}).get('name', 'Brand')} / {processes.get(pair[1], {}).get('name', 'Process')} requires {required} employee(s), but only {count} are scheduled.",
                    day, brand_id=pair[0], process_id=pair[1],
                ))
    return conflicts


def compare_entries(
    old_rows: list[dict], new_rows: list[dict], employee_names: dict[str, str],
    brand_names: dict[str, str] | None = None, process_names: dict[str, str] | None = None,
) -> list[dict]:
    """Return changed employee/date rows for a regenerate preview."""
    def signatures(rows: list[dict]) -> dict[tuple, list[dict]]:
        grouped: dict[tuple, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[(row.get("employee_id"), str(row.get("assignment_date"))[:10])].append(row)
        return grouped

    def signature(rows: list[dict] | None) -> tuple:
        if not rows:
            return ()
        return tuple(sorted((r.get("status"), r.get("brand_id"), r.get("process_id"), r.get("shift_name")) for r in rows))

    old = signatures(old_rows)
    new = signatures(new_rows)
    changed = []
    for key in sorted(old.keys() | new.keys(), key=lambda x: (x[1], employee_names.get(x[0], x[0]))):
        before, after = old.get(key, []), new.get(key, [])
        if signature(before) != signature(after):
            changed.append({
                "Date": key[1], "Employee": employee_names.get(key[0], key[0]),
                "Previous": _assignment_label(before, brand_names or {}, process_names or {}),
                "Preview": _assignment_label(after, brand_names or {}, process_names or {}),
            })
    return changed


def _assignment_label(rows: list[dict], brand_names: dict[str, str], process_names: dict[str, str]) -> str:
    if not rows:
        return "No roster row"
    working = [row for row in rows if row.get("status") == "working"]
    if working:
        return "; ".join(
            f"{brand_names.get(row.get('brand_id'), row.get('brand_id'))} / {process_names.get(row.get('process_id'), row.get('process_id'))}"
            for row in working
        )
    return str(rows[0].get("status", "Unassigned")).replace("_", " ").title()
