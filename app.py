"""Smart Roster Management dashboard for existing data."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

from src.db.supabase_client import get_supabase_client
from src.scheduling.engine import compare_entries, coverage_report, generate_month, validate_month, would_exceed_daily_allocation

st.set_page_config(page_title="Smart Roster | Management", page_icon="📊", layout="wide")

TABLES = {
    "Employees": "employees", "Brands": "brands", "Processes": "processes",
    "Pods": "pods", "Assignments": "employee_assignments",
    "Availability": "employee_availability", "Weekly offs": "weekly_off_rules",
    "Public holidays": "public_holidays",
}


def read_rows(db: Any, table: str, order: str | None = None) -> list[dict]:
    query = db.table(table).select("*")
    if order:
        query = query.order(order)
    return query.execute().data or []


def show_error(action: str, exc: Exception) -> None:
    st.error(f"Could not {action}. Check required values, uniqueness and database access, then try again.")


def write_row(db: Any, table: str, values: dict, row_id: str | None = None) -> None:
    if row_id:
        db.table(table).update(values).eq("id", row_id).execute()
    else:
        db.table(table).insert(values).execute()


def names(rows: list[dict], label: str) -> dict[str, str]:
    return {r["id"]: str(r.get(label, "")) for r in rows}


def display_name(employee: dict) -> str:
    return f"{employee.get('employee_code','')} · {employee.get('first_name','')} {employee.get('last_name','')}".strip()


def _secret(name: str) -> str | None:
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None


def require_access() -> None:
    """Gate the service-role dashboard behind a server-side shared password."""
    password = _secret("APP_PASSWORD")
    if not password:
        st.error("Access is not configured. Set a strong APP_PASSWORD in the server environment or Streamlit secrets.")
        st.stop()
    if st.session_state.get("authenticated"):
        if st.sidebar.button("Log out"):
            st.session_state.pop("authenticated", None)
            st.rerun()
        return
    st.title("Smart Roster Management")
    st.caption("Manager sign-in")
    with st.form("manager_sign_in"):
        supplied = st.text_input("Access password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        if hmac.compare_digest(supplied.encode("utf-8"), password.encode("utf-8")):
            st.session_state["authenticated"] = True
            st.rerun()
        st.error("Password was not accepted.")
    st.stop()


def render_dashboard(data: dict[str, list[dict]]) -> None:
    employees, brands, pods, processes = (data[k] for k in ("employees", "brands", "pods", "processes"))
    active_employees = [r for r in employees if r.get("active")]
    active_brands = [r for r in brands if r.get("active")]
    a, b, c, d = st.columns(4)
    a.metric("Total employees", len(employees))
    b.metric("Active brands", len(active_brands))
    c.metric("Pods", len(pods))
    d.metric("Total processes", len(processes))

    left, right = st.columns(2)
    with left:
        st.subheader("Employees by pod")
        pod_labels = names(pods, "name")
        pod_counts = {pod_labels.get(p["id"], "Unknown pod"): 0 for p in pods}
        for employee in active_employees:
            label = pod_labels.get(employee.get("pod_id"), "Unknown pod")
            pod_counts[label] = pod_counts.get(label, 0) + 1
        st.bar_chart(pd.Series(pod_counts, name="Employees"))
    with right:
        st.subheader("Employees by process")
        proc_labels = names(processes, "name")
        counts: dict[str, set[str]] = {}
        for assignment in data["employee_assignments"]:
            if assignment.get("active"):
                label = proc_labels.get(assignment.get("process_id"), "Unknown process")
                counts.setdefault(label, set()).add(assignment.get("employee_id", ""))
        st.bar_chart(pd.Series({k: len(v) for k, v in counts.items()} or {"No active assignments": 0}, name="Employees"))

    left, right = st.columns(2)
    with left:
        st.subheader("Brand allocation")
        brand_labels = names(brands, "name")
        allocation_counts: dict[str, set[str]] = {v: set() for v in brand_labels.values()}
        for assignment in data["employee_assignments"]:
            if assignment.get("active"):
                brand = brand_labels.get(assignment.get("brand_id"))
                if brand:
                    allocation_counts[brand].add(assignment.get("employee_id", ""))
        summary = [{"Brand": brand, "Assigned employees": len(ids)} for brand, ids in allocation_counts.items()]
        st.dataframe(pd.DataFrame(summary), width="stretch", hide_index=True)
    with right:
        st.subheader("Availability summary")
        av = data["employee_availability"]
        weekly = data["weekly_off_rules"]
        holidays = data["public_holidays"]
        av_counts: dict[str, int] = {}
        for row in av:
            typ = row.get("availability_type", "unknown").replace("_", " ").title()
            av_counts[typ] = av_counts.get(typ, 0) + 1
        st.dataframe(pd.DataFrame([
            {"Record type": "Planned leave", "Records": av_counts.get("Planned Leave", 0)},
            {"Record type": "Comp-off", "Records": av_counts.get("Comp Off", 0)},
            {"Record type": "Other availability", "Records": sum(n for k, n in av_counts.items() if k not in ("Planned Leave", "Comp Off"))},
            {"Record type": "Weekly-off rules", "Records": len(weekly)},
            {"Record type": "Public holidays", "Records": len(holidays)},
        ]), width="stretch", hide_index=True)


def employee_page(db: Any, data: dict[str, list[dict]]) -> None:
    st.header("Employees")
    employees, pods = data["employees"], data["pods"]
    pod_lookup = names(pods, "name")
    search = st.text_input("Search by code, name or email", key="employee_search").strip().lower()
    status = st.selectbox("Status filter", ["All", "Active", "Inactive"], key="employee_status")
    filtered = [e for e in employees if (not search or search in " ".join(str(e.get(k, "")) for k in ("employee_code", "first_name", "last_name", "email")).lower()) and (status == "All" or bool(e.get("active")) == (status == "Active"))]
    st.dataframe(pd.DataFrame([{"Code": e.get("employee_code"), "Name": f"{e.get('first_name')} {e.get('last_name')}", "Email": e.get("email"), "Pod": pod_lookup.get(e.get("pod_id"), "Unknown"), "Status": "Active" if e.get("active") else "Inactive"} for e in filtered]), width="stretch", hide_index=True)
    add_tab, edit_tab = st.tabs(["Add employee", "Edit employee"])
    with add_tab:
        with st.form("employee_add"):
            code = st.text_input("Employee code *").strip()
            first = st.text_input("First name *").strip()
            last = st.text_input("Last name *").strip()
            email = st.text_input("Email *").strip()
            pod_id = st.selectbox("Pod *", list(pod_lookup), format_func=lambda x: pod_lookup[x]) if pod_lookup else None
            timezone = st.text_input("Timezone", value="Asia/Kolkata")
            lead = st.checkbox("Pod lead")
            save = st.form_submit_button("Add employee", type="primary")
        if save:
            if not all((code, first, last, email, pod_id)) or "@" not in email:
                st.warning("Enter the required fields and a valid email address.")
            else:
                try:
                    write_row(db, "employees", {"employee_code": code, "first_name": first, "last_name": last, "email": email, "pod_id": pod_id, "timezone": timezone or "Asia/Kolkata", "is_pod_lead": lead, "active": True})
                    st.success("Employee added."); st.rerun()
                except Exception as exc: show_error("add employee", exc)
    with edit_tab:
        if employees and pod_lookup:
            selected = st.selectbox("Employee", [e["id"] for e in employees], format_func=lambda x: display_name(next(e for e in employees if e["id"] == x)), key="employee_edit_select")
            row = next(e for e in employees if e["id"] == selected)
            with st.form("employee_edit"):
                code = st.text_input("Employee code *", value=row.get("employee_code", ""))
                first = st.text_input("First name *", value=row.get("first_name", ""))
                last = st.text_input("Last name *", value=row.get("last_name", ""))
                email = st.text_input("Email *", value=row.get("email", ""))
                pod_ids = list(pod_lookup); current_pod = row.get("pod_id")
                pod_id = st.selectbox("Pod *", pod_ids, index=pod_ids.index(current_pod) if current_pod in pod_ids else 0, format_func=lambda x: pod_lookup[x])
                timezone = st.text_input("Timezone", value=row.get("timezone", "Asia/Kolkata"))
                lead = st.checkbox("Pod lead", value=bool(row.get("is_pod_lead")))
                active = st.checkbox("Active", value=bool(row.get("active")))
                confirm = st.checkbox("Confirm deactivation", disabled=bool(row.get("active")) is False or active)
                save = st.form_submit_button("Save employee", type="primary")
            if save:
                if not all((code.strip(), first.strip(), last.strip(), email.strip())) or "@" not in email:
                    st.warning("Enter the required fields and a valid email address.")
                elif not active and not confirm:
                    st.warning("Confirm deactivation before saving.")
                else:
                    try:
                        write_row(db, "employees", {"employee_code": code.strip(), "first_name": first.strip(), "last_name": last.strip(), "email": email.strip(), "pod_id": pod_id, "timezone": timezone.strip() or "Asia/Kolkata", "is_pod_lead": lead, "active": active}, selected)
                        st.success("Employee updated."); st.rerun()
                    except Exception as exc: show_error("update employee", exc)


def brand_page(db: Any, data: dict[str, list[dict]]) -> None:
    st.header("Brands & assignments")
    brands, employees, processes = data["brands"], data["employees"], data["processes"]
    bnames, enames, pnames = names(brands, "name"), {e["id"]: display_name(e) for e in employees}, names(processes, "name")
    q = st.text_input("Search brands", key="brand_search").lower().strip()
    st.dataframe(pd.DataFrame([{"Brand": b.get("name"), "Status": "Active" if b.get("active") else "Inactive", "Timezone": b.get("timezone"), "Assigned employees": ", ".join(sorted({enames.get(a.get("employee_id"), "") for a in data["employee_assignments"] if a.get("brand_id") == b["id"] and a.get("active")}))} for b in brands if not q or q in b.get("name", "").lower()]), width="stretch", hide_index=True)
    add_tab, edit_tab, assign_tab, manage_tab = st.tabs(["Add brand", "Edit brand", "Assign employee", "Manage assignments"])
    with add_tab:
        with st.form("brand_add"):
            name = st.text_input("Brand name *").strip(); timezone = st.text_input("Timezone", value="Asia/Kolkata"); notes = st.text_area("Notes")
            save = st.form_submit_button("Add brand", type="primary")
        if save:
            if not name: st.warning("Brand name is required.")
            else:
                try: write_row(db, "brands", {"name": name, "timezone": timezone or "Asia/Kolkata", "notes": notes or None, "active": True}); st.success("Brand added."); st.rerun()
                except Exception as exc: show_error("add brand", exc)
    with edit_tab:
        if brands:
            selected = st.selectbox("Brand", [b["id"] for b in brands], format_func=lambda x: bnames[x], key="brand_edit_select"); row = next(b for b in brands if b["id"] == selected)
            with st.form("brand_edit"):
                name = st.text_input("Brand name *", value=row.get("name", "")); timezone = st.text_input("Timezone", value=row.get("timezone", "Asia/Kolkata")); notes = st.text_area("Notes", value=row.get("notes") or ""); active = st.checkbox("Active", value=bool(row.get("active"))); confirm = st.checkbox("Confirm deactivation", disabled=bool(row.get("active")) is False or active); save = st.form_submit_button("Save brand", type="primary")
            if save:
                if not name.strip(): st.warning("Brand name is required.")
                elif not active and not confirm: st.warning("Confirm deactivation before saving.")
                else:
                    try: write_row(db, "brands", {"name": name.strip(), "timezone": timezone or "Asia/Kolkata", "notes": notes or None, "active": active}, selected); st.success("Brand updated."); st.rerun()
                    except Exception as exc: show_error("update brand", exc)
    active_employees = [e for e in employees if e.get("active")]; active_brands = [b for b in brands if b.get("active")]; active_processes = [p for p in processes if p.get("active")]
    with assign_tab:
        if active_employees and active_brands and active_processes:
            with st.form("assignment_add"):
                employee_id = st.selectbox("Employee", [e["id"] for e in active_employees], format_func=lambda x: enames[x]); brand_id = st.selectbox("Brand", [b["id"] for b in active_brands], format_func=lambda x: bnames[x]); process_id = st.selectbox("Process", [p["id"] for p in active_processes], format_func=lambda x: pnames[x]); allocation = st.number_input("Allocation percent", min_value=1, max_value=100, value=100); shift = st.text_input("Shift", value="day"); starts = st.date_input("Starts on", value=date.today()); save = st.form_submit_button("Assign employee", type="primary")
            if save:
                overloaded = would_exceed_daily_allocation(
                    data["employee_assignments"], employee_id, starts, None, allocation,
                )
                duplicate = any(a.get("employee_id") == employee_id and a.get("brand_id") == brand_id and a.get("process_id") == process_id and a.get("starts_on") == starts.isoformat() for a in data["employee_assignments"])
                if overloaded: st.warning("This assignment would put the employee above 100% allocation during its effective dates.")
                elif duplicate: st.warning("An assignment for this employee, brand, process and start date already exists.")
                else:
                    try: write_row(db, "employee_assignments", {"employee_id": employee_id, "brand_id": brand_id, "process_id": process_id, "allocation_percent": allocation, "shift_name": shift or "day", "starts_on": starts.isoformat(), "active": True}); st.success("Assignment added."); st.rerun()
                    except Exception as exc: show_error("assign employee", exc)
        else: st.info("Add an active employee, brand and process before creating an assignment.")
    with manage_tab:
        assignments = data["employee_assignments"]
        if assignments:
            selected = st.selectbox("Assignment", [a["id"] for a in assignments], format_func=lambda x: f"{enames.get(next(a for a in assignments if a['id']==x).get('employee_id'),'?')} → {bnames.get(next(a for a in assignments if a['id']==x).get('brand_id'),'?')} / {pnames.get(next(a for a in assignments if a['id']==x).get('process_id'),'?')}", key="assignment_select")
            row = next(a for a in assignments if a["id"] == selected)
            with st.form("assignment_edit"):
                allocation = st.number_input("Allocation percent", min_value=1, max_value=100, value=int(row.get("allocation_percent", 100))); shift = st.text_input("Shift", value=row.get("shift_name", "day")); starts = st.date_input("Starts on", value=date.fromisoformat(row.get("starts_on", date.today().isoformat()))); ends = st.date_input("Ends on (optional; leave blank)", value=date.fromisoformat(row["ends_on"]) if row.get("ends_on") else None); active = st.checkbox("Active", value=bool(row.get("active"))); confirm = st.checkbox("Confirm assignment deactivation", disabled=bool(row.get("active")) is False or active); save = st.form_submit_button("Save assignment", type="primary")
            if save:
                if ends and ends < starts: st.warning("End date must be on or after start date.")
                elif not active and not confirm: st.warning("Confirm deactivation before saving.")
                else:
                    overloaded = active and would_exceed_daily_allocation(
                        assignments, row.get("employee_id"), starts, ends, allocation,
                        exclude_assignment_id=selected,
                    )
                    if overloaded:
                        st.warning("This change would put the employee above 100% allocation during its effective dates.")
                        return
                    try: write_row(db, "employee_assignments", {"allocation_percent": allocation, "shift_name": shift or "day", "starts_on": starts.isoformat(), "ends_on": ends.isoformat() if ends else None, "active": active}, selected); st.success("Assignment updated."); st.rerun()
                    except Exception as exc: show_error("update assignment", exc)


def catalog_page(db: Any, data: dict[str, list[dict]], which: str) -> None:
    is_pod = which == "Pods"; table = "pods" if is_pod else "processes"; rows = data[table]
    st.header(which)
    if is_pod:
        emap = {e["id"]: display_name(e) for e in data["employees"]}
        st.dataframe(pd.DataFrame([{"Pod": p.get("name"), "Lead": emap.get(p.get("lead_employee_id"), "Not assigned"), "Employees": sum(e.get("pod_id") == p["id"] and bool(e.get("active")) for e in data["employees"]), "Description": p.get("description")} for p in rows]), width="stretch", hide_index=True)
        add, edit = st.tabs(["Add pod", "Edit pod"])
        def pod_form(row: dict | None, key: str) -> None:
            with st.form(key):
                name = st.text_input("Pod name *", value=(row or {}).get("name", "")); description = st.text_area("Description", value=(row or {}).get("description") or ""); eligible = [e for e in data["employees"] if e.get("active") and (not row or e.get("pod_id") == row.get("id"))]; lead_opts = [""] + [e["id"] for e in eligible]; cur = (row or {}).get("lead_employee_id") or ""; lead = st.selectbox("Pod lead", lead_opts, index=lead_opts.index(cur) if cur in lead_opts else 0, format_func=lambda x: "No lead" if not x else emap[x]); save = st.form_submit_button("Save pod" if row else "Add pod", type="primary")
            if save:
                if not name.strip(): st.warning("Pod name is required.")
                elif lead and not any(e["id"] == lead and e.get("pod_id") == (row or {}).get("id") for e in eligible): st.warning("Select a current member of this pod as lead.")
                else:
                    try:
                        if row: write_row(db, table, {"name": name.strip(), "description": description or None, "lead_employee_id": lead or None}, row["id"])
                        else: write_row(db, table, {"name": name.strip(), "description": description or None, "lead_employee_id": None})
                        st.success("Pod saved."); st.rerun()
                    except Exception as exc: show_error("save pod", exc)
        with add: pod_form(None, "pod_add")
        with edit:
            if rows:
                chosen = st.selectbox("Pod", [p["id"] for p in rows], format_func=lambda x: names(rows, "name")[x], key="pod_edit_select"); pod_form(next(p for p in rows if p["id"] == chosen), "pod_edit")
    else:
        st.dataframe(pd.DataFrame([{"Code": p.get("code"), "Process": p.get("name"), "Status": "Active" if p.get("active") else "Inactive", "Description": p.get("description")} for p in rows]), width="stretch", hide_index=True)
        add, edit = st.tabs(["Add process", "Edit process"])
        with add:
            with st.form("process_add"):
                code = st.text_input("Process code *"); name = st.text_input("Process name *"); description = st.text_area("Description"); save = st.form_submit_button("Add process", type="primary")
            if save:
                if not code.strip() or not name.strip(): st.warning("Code and name are required.")
                else:
                    try: write_row(db, table, {"code": code.strip().upper(), "name": name.strip(), "description": description or None, "active": True}); st.success("Process added."); st.rerun()
                    except Exception as exc: show_error("add process", exc)
        with edit:
            if rows:
                selected = st.selectbox("Process", [p["id"] for p in rows], format_func=lambda x: f"{next(p for p in rows if p['id']==x).get('code')} · {next(p for p in rows if p['id']==x).get('name')}", key="process_edit_select"); row = next(p for p in rows if p["id"] == selected)
                with st.form("process_edit"):
                    code = st.text_input("Process code *", value=row.get("code", "")); name = st.text_input("Process name *", value=row.get("name", "")); description = st.text_area("Description", value=row.get("description") or ""); active = st.checkbox("Active", value=bool(row.get("active"))); confirm = st.checkbox("Confirm deactivation", disabled=bool(row.get("active")) is False or active); save = st.form_submit_button("Save process", type="primary")
                if save:
                    if not code.strip() or not name.strip(): st.warning("Code and name are required.")
                    elif not active and not confirm: st.warning("Confirm deactivation before saving.")
                    else:
                        try: write_row(db, table, {"code": code.strip().upper(), "name": name.strip(), "description": description or None, "active": active}, selected); st.success("Process updated."); st.rerun()
                        except Exception as exc: show_error("update process", exc)


DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def work_rules_page(db: Any, data: dict[str, list[dict]]) -> None:
    st.header("Coverage rules")
    st.caption("Set each brand/process operating calendar and minimum staffing before planning rosters.")
    brands = [b for b in data["brands"] if b.get("active")]
    processes = [p for p in data["processes"] if p.get("active")]
    brand_names, process_names = names(brands, "name"), names(processes, "name")
    rows = data["work_rules"]
    display_rows = []
    for row in rows:
        display_rows.append({
            "Brand": brand_names.get(row.get("brand_id"), "Inactive/missing brand"),
            "Process": process_names.get(row.get("process_id"), "Inactive/missing process"),
            "Operating days": ", ".join(DAY_NAMES[int(d)] for d in row.get("operating_weekdays", [])),
            "Public holidays": "Open" if row.get("works_on_public_holidays") else "Closed",
            "Weekday / Sat / Sun": f"{row.get('min_staff_weekday', 0)} / {row.get('min_staff_saturday', 0)} / {row.get('min_staff_sunday', 0)}",
            "Effective": f"{row.get('effective_from')} → {row.get('effective_to') or 'ongoing'}",
        })
    st.dataframe(pd.DataFrame(display_rows), width="stretch", hide_index=True)
    add_tab, edit_tab = st.tabs(["Add rule", "Edit rule"])
    pair_options = [(b["id"], p["id"]) for b in brands for p in processes]
    pair_labels = {
        (b["id"], p["id"]): f"{b.get('name')} · {p.get('name')}"
        for b in brands for p in processes
    }

    def rule_form(row: dict | None, key: str) -> None:
        if not pair_options:
            st.info("Add an active brand and process first.")
            return
        with st.form(key):
            current_pair = ((row or {}).get("brand_id"), (row or {}).get("process_id"))
            if row and current_pair not in pair_options:
                pair_choices = [current_pair] + pair_options
            else:
                pair_choices = pair_options
            selected_pair = st.selectbox(
                "Brand / process", pair_choices,
                index=pair_choices.index(current_pair) if row and current_pair in pair_choices else 0,
                format_func=lambda pair: pair_labels.get(pair, "Existing inactive brand/process"),
            )
            default_days = [int(d) for d in (row or {}).get("operating_weekdays", [0, 1, 2, 3, 4, 5, 6])]
            operating = st.multiselect(
                "Operating days", list(range(7)), default=default_days,
                format_func=lambda d: DAY_NAMES[d],
            )
            holiday_open = st.checkbox("Works on public holidays", value=bool((row or {}).get("works_on_public_holidays", False)))
            weekday_min = st.number_input("Minimum staff, Monday–Friday", min_value=0, max_value=100, value=int((row or {}).get("min_staff_weekday", 1)))
            saturday_min = st.number_input("Minimum staff, Saturday", min_value=0, max_value=100, value=int((row or {}).get("min_staff_saturday", 1)))
            sunday_min = st.number_input("Minimum staff, Sunday", min_value=0, max_value=100, value=int((row or {}).get("min_staff_sunday", 1)))
            start = st.date_input("Effective from", value=date.fromisoformat((row or {}).get("effective_from", date.today().isoformat())))
            end_value = (row or {}).get("effective_to")
            end = st.date_input("Effective to (optional)", value=date.fromisoformat(end_value) if end_value else None)
            save = st.form_submit_button("Save rule" if row else "Add rule", type="primary")
        if save:
            if not operating:
                st.warning("Choose at least one operating day.")
            elif end and end < start:
                st.warning("Effective-to date must be on or after effective-from date.")
            elif not row and any(
                r.get("brand_id") == selected_pair[0] and r.get("process_id") == selected_pair[1]
                and r.get("effective_from") == start.isoformat() for r in rows
            ):
                st.warning("A rule already exists for this brand/process and effective-from date.")
            else:
                values = {
                    "brand_id": selected_pair[0], "process_id": selected_pair[1],
                    "operating_weekdays": sorted(operating), "works_on_public_holidays": holiday_open,
                    "min_staff_weekday": weekday_min, "min_staff_saturday": saturday_min,
                    "min_staff_sunday": sunday_min, "effective_from": start.isoformat(),
                    "effective_to": end.isoformat() if end else None,
                }
                try:
                    write_row(db, "work_rules", values, row.get("id") if row else None)
                    st.success("Coverage rule saved.")
                    st.rerun()
                except Exception as exc:
                    show_error("save coverage rule", exc)

    with add_tab:
        rule_form(None, "work_rule_add")
    with edit_tab:
        if rows:
            selected = st.selectbox(
                "Rule", [r["id"] for r in rows],
                format_func=lambda x: f"{pair_labels.get((next(r for r in rows if r['id']==x).get('brand_id'), next(r for r in rows if r['id']==x).get('process_id')), 'Existing rule')} · from {next(r for r in rows if r['id']==x).get('effective_from')}",
                key="work_rule_select",
            )
            rule_form(next(r for r in rows if r["id"] == selected), "work_rule_edit")
        else:
            st.info("No coverage rules exist yet.")


def _insert_batches(db: Any, table: str, rows: list[dict], batch_size: int = 400) -> None:
    for offset in range(0, len(rows), batch_size):
        db.table(table).insert(rows[offset:offset + batch_size]).execute()


def _stable_rows_signature(rows: list[dict]) -> str:
    normalized = sorted(rows, key=lambda row: str(row.get("id", "")))
    payload = json.dumps(normalized, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _roster_input_signature(data: dict[str, list[dict]]) -> str:
    tables = (
        "employees", "brands", "processes", "employee_assignments", "work_rules",
        "employee_availability", "weekly_off_rules", "public_holidays",
    )
    normalized = {
        table: sorted(data.get(table, []), key=lambda row: str(row.get("id", "")))
        for table in tables
    }
    payload = json.dumps(normalized, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _save_roster(db: Any, pack: dict) -> str:
    month = pack["month"]
    current = db.table("rosters").select("*").eq("roster_month", month).execute().data or []
    current_row = current[0] if current else None
    current_id = current_row.get("id") if current_row else None
    if current_id != pack.get("roster_id"):
        raise ValueError("Roster data changed after the preview. Build a new preview first.")
    if current_row and current_row.get("status") in {"published", "archived"}:
        raise ValueError("Published or archived rosters cannot be replaced here.")
    if current_row:
        old_assignments = db.table("roster_assignments").select("*").eq("roster_id", current_id).execute().data or []
        old_conflicts = db.table("scheduling_conflicts").select("*").eq("roster_id", current_id).execute().data or []
        if _stable_rows_signature(old_assignments) != pack.get("saved_assignments_signature") or _stable_rows_signature(old_conflicts) != pack.get("saved_conflicts_signature"):
            raise ValueError("The saved roster changed after the preview. Build a new preview first.")
    now = datetime.now(timezone.utc).isoformat()
    if current_row:
        roster_id = current_row["id"]
        db.table("rosters").update({"status": "draft", "generated_at": now}).eq("id", roster_id).execute()
        db.table("roster_assignments").delete().eq("roster_id", roster_id).execute()
        db.table("scheduling_conflicts").delete().eq("roster_id", roster_id).execute()
    else:
        created = db.table("rosters").insert({
            "roster_month": month, "status": "draft", "generated_at": now,
            "notes": "CP-SAT planning output; not published.",
        }).execute().data or []
        if created:
            roster_id = created[0]["id"]
        else:
            lookup = db.table("rosters").select("id").eq("roster_month", month).execute().data or []
            if not lookup:
                raise RuntimeError("The new roster record could not be read back.")
            roster_id = lookup[0]["id"]
    assignment_rows = [{"roster_id": roster_id, **row} for row in pack["result"]["entries"]]
    conflict_rows = [{"roster_id": roster_id, **row} for row in pack["result"]["conflicts"]]
    _insert_batches(db, "roster_assignments", assignment_rows)
    _insert_batches(db, "scheduling_conflicts", conflict_rows)
    db.table("rosters").update({"status": pack["result"]["status"], "generated_at": now}).eq("id", roster_id).execute()
    return roster_id


def _saved_roster_view(db: Any, data: dict[str, list[dict]]) -> None:
    rosters = data["rosters"]
    st.subheader("Saved rosters")
    if not rosters:
        st.info("No monthly rosters have been saved yet.")
        return
    selected = st.selectbox(
        "Roster month", [r["id"] for r in rosters],
        format_func=lambda x: f"{next(r for r in rosters if r['id']==x).get('roster_month')} · {next(r for r in rosters if r['id']==x).get('status','draft').title()}",
        key="saved_roster_select",
    )
    roster = next(r for r in rosters if r["id"] == selected)
    entries = db.table("roster_assignments").select("*").eq("roster_id", selected).order("assignment_date").execute().data or []
    conflicts = db.table("scheduling_conflicts").select("*").eq("roster_id", selected).order("conflict_date").execute().data or []
    employee_names = {e["id"]: display_name(e) for e in data["employees"]}
    brand_names, process_names = names(data["brands"], "name"), names(data["processes"], "name")
    table_rows = [{
        "Date": row.get("assignment_date"), "Employee": employee_names.get(row.get("employee_id"), "Inactive employee"),
        "Pod": next((p.get("name") for p in data["pods"] if p.get("id") == next((e.get("pod_id") for e in data["employees"] if e.get("id") == row.get("employee_id")), None)), "Unknown pod"),
        "Status": str(row.get("status", "")).replace("_", " ").title(),
        "Brand": brand_names.get(row.get("brand_id"), "—"),
        "Process": process_names.get(row.get("process_id"), "—"),
        "Shift": row.get("shift_name") or "—", "Notes": row.get("notes") or "",
    } for row in entries]
    st.caption(f"Status: **{roster.get('status', 'draft').title()}** · {len(entries)} schedule rows · {sum(r.get('status') == 'working' for r in entries)} working assignments")
    schedule_df = pd.DataFrame(table_rows)
    view_level = st.selectbox("Roster view", ["Company", "Pod", "Brand", "Process", "Employee"], key="roster_view_level")
    level_column = {"Company": None, "Pod": "Pod", "Brand": "Brand", "Process": "Process", "Employee": "Employee"}[view_level]
    if level_column:
        level_values = sorted(schedule_df[level_column].dropna().astype(str).unique().tolist())
        choice = st.selectbox(f"Choose {view_level.lower()}", level_values, key=f"roster_view_{view_level.lower()}")
        schedule_df = schedule_df[schedule_df[level_column] == choice]
    st.dataframe(schedule_df, width="stretch", hide_index=True)
    roster_month = date.fromisoformat(str(roster.get("roster_month"))[:10])
    coverage_rows = coverage_report(data, roster_month.year, roster_month.month, entries)
    coverage_df = pd.DataFrame([{
        "Date": row["date"], "Brand": row["brand"], "Process": row["process"],
        "Required": row["required"], "Scheduled": row["scheduled"], "Gap": row["gap"],
    } for row in coverage_rows])
    if not coverage_df.empty:
        st.subheader("Daily coverage against current rules")
        st.caption("Coverage includes zero-staff days and reflects the current work rules.")
        st.dataframe(coverage_df, width="stretch", hide_index=True)
    findings_rows = [{
        "Severity": row.get("severity", "").title(), "Date": row.get("conflict_date") or "—",
        "Issue": str(row.get("conflict_type", "")).replace("_", " ").title(), "Message": row.get("message"),
    } for row in conflicts]
    csv_bytes = schedule_df.to_csv(index=False).encode("utf-8-sig")
    st.download_button("Download current view as CSV", csv_bytes, file_name=f"roster-{roster.get('roster_month')}-{view_level.lower()}.csv", mime="text/csv")
    try:
        xlsx_buffer = io.BytesIO()
        with pd.ExcelWriter(xlsx_buffer, engine="openpyxl") as writer:
            schedule_df.to_excel(writer, sheet_name="Roster", index=False)
            (coverage_df if not coverage_df.empty else pd.DataFrame(columns=["Date", "Brand", "Process", "Required", "Scheduled", "Gap"])).to_excel(writer, sheet_name="Coverage", index=False)
            pd.DataFrame(findings_rows, columns=["Severity", "Date", "Issue", "Message"]).to_excel(writer, sheet_name="Findings", index=False)
        st.download_button("Download roster report as Excel", xlsx_buffer.getvalue(), file_name=f"roster-{roster.get('roster_month')}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except ImportError:
        st.info("Excel export needs openpyxl. CSV export is available.")
    if conflicts:
        st.subheader("Coverage and schedule findings")
        st.dataframe(pd.DataFrame(findings_rows), width="stretch", hide_index=True)
    else:
        st.success("No coverage gaps or validation warnings were recorded for this roster.")


def roster_page(db: Any, data: dict[str, list[dict]]) -> None:
    st.header("Monthly roster planner")
    st.caption("Build a reviewable preview, check coverage gaps, then save it as draft or validated. This page does not publish rosters.")
    month_input = st.date_input("Choose any date in the roster month", value=date.today().replace(day=1), key="roster_month_input")
    month_start = month_input.replace(day=1)
    month_key = month_start.isoformat()
    existing = next((r for r in data["rosters"] if str(r.get("roster_month", ""))[:10] == month_key), None)
    input_signature = _roster_input_signature(data)
    if existing:
        st.info(f"A {existing.get('status', 'draft')} roster already exists for {month_start.strftime('%B %Y')}.")
        if existing.get("status") in {"published", "archived"}:
            st.warning("Published or archived rosters are locked from replacement here.")
    preview_key = "roster_preview_pack"
    if st.button("Build roster preview", type="primary"):
        try:
            result = generate_month(data, month_start.year, month_start.month)
            old_rows = []
            old_conflicts = []
            if existing:
                old_rows = db.table("roster_assignments").select("*").eq("roster_id", existing["id"]).execute().data or []
                old_conflicts = db.table("scheduling_conflicts").select("*").eq("roster_id", existing["id"]).execute().data or []
            employee_names = {e["id"]: display_name(e) for e in data["employees"]}
            brand_names, process_names = names(data["brands"], "name"), names(data["processes"], "name")
            changes = compare_entries(old_rows, result["entries"], employee_names, brand_names, process_names) if existing else []
            st.session_state[preview_key] = {
                "month": month_key, "roster_id": existing.get("id") if existing else None,
                "result": result, "changes": changes, "input_signature": input_signature,
                "base_entries": [dict(row) for row in result["entries"]], "saved_entries": [dict(row) for row in old_rows],
                "saved_assignments_signature": _stable_rows_signature(old_rows),
                "saved_conflicts_signature": _stable_rows_signature(old_conflicts),
            }
            st.rerun()
        except Exception as exc:
            st.error("Could not build the preview. Check that coverage rules, assignments, and database data are valid.")

    pack = st.session_state.get(preview_key)
    if pack and pack.get("month") == month_key:
        result = pack["result"]
        inputs_unchanged = pack.get("input_signature") == input_signature
        st.subheader(f"Preview · {month_start.strftime('%B %Y')}")
        if not inputs_unchanged:
            st.warning("Assignments, availability, or coverage rules changed after this preview. Build a fresh preview before saving.")
        a, b, c, d, e = st.columns(5)
        a.metric("Employees", result["summary"]["employees"])
        b.metric("Working assignments", result["summary"]["working_days"])
        c.metric("Coverage gaps", result["summary"]["coverage_gaps"])
        d.metric("Errors", result["summary"]["errors"])
        e.metric("Warnings", result["summary"]["warnings"])
        st.caption(f"Preview status: **{result['status'].title()}**. Soft weekly-off preferences may be overridden when coverage needs it.")
        if result["coverage"]:
            brand_names, process_names = names(data["brands"], "name"), names(data["processes"], "name")
            selected_brand = st.selectbox("Coverage brand filter", ["All brands"] + list(brand_names), format_func=lambda x: "All brands" if x == "All brands" else brand_names[x], key="preview_brand_filter")
            coverage_rows = result["coverage"] if selected_brand == "All brands" else [r for r in result["coverage"] if r["brand_id"] == selected_brand]
            st.dataframe(pd.DataFrame([{
                "Date": row["date"], "Brand": row["brand"], "Process": row["process"],
                "Required": row["required"], "Scheduled": row["scheduled"], "Gap": row["gap"],
            } for row in coverage_rows]), width="stretch", hide_index=True)
        if result["conflicts"]:
            st.subheader("Items to review")
            st.dataframe(pd.DataFrame([{
                "Severity": row["severity"].title(), "Date": row.get("conflict_date") or "—",
                "Issue": row["conflict_type"].replace("_", " ").title(), "Message": row["message"],
            } for row in result["conflicts"]]), width="stretch", hide_index=True)
        else:
            st.success("All required coverage is met and no validation findings were raised.")
        if pack["changes"]:
            st.subheader("Changes from the saved roster")
            st.caption(f"{len(pack['changes'])} employee/date row(s) would change after regenerating with the current availability and rules.")
            st.dataframe(pd.DataFrame(pack["changes"]), width="stretch", hide_index=True)
        elif pack["roster_id"]:
            st.success("The preview matches the saved roster.")
        if pack.get("manual_changes"):
            st.subheader("Manager changes to this preview")
            st.dataframe(pd.DataFrame(pack["manual_changes"]), width="stretch", hide_index=True)

        with st.expander("Make a manager change and validate it"):
            entries = result["entries"]
            if entries:
                labels = [f"{row.get('assignment_date')} · {display_name(next((e for e in data['employees'] if e.get('id') == row.get('employee_id')), {'employee_code':'?', 'first_name':'Unknown'}))} · {str(row.get('status','')).replace('_',' ').title()} · {next((b.get('name') for b in data['brands'] if b.get('id') == row.get('brand_id')), '—')}" for row in entries]
                with st.form("manual_roster_change"):
                    row_index = st.selectbox("Employee/date row", range(len(entries)), format_func=lambda i: labels[i])
                    target = entries[row_index]
                    new_status = st.selectbox("New status", ["working", "weekly_off", "public_holiday", "leave", "comp_off", "unassigned"], index=["working", "weekly_off", "public_holiday", "leave", "comp_off", "unassigned"].index(target.get("status", "unassigned")))
                    eligible = [a for a in data["employee_assignments"] if a.get("active") and a.get("employee_id") == target.get("employee_id") and str(a.get("starts_on", ""))[:10] <= str(target.get("assignment_date", "")) and (not a.get("ends_on") or str(a.get("ends_on"))[:10] >= str(target.get("assignment_date", "")))]
                    assignment_ids = [a.get("id") for a in eligible]
                    assignment_choice = st.selectbox("Brand/process assignment", assignment_ids, format_func=lambda aid: next((f"{next((b.get('name') for b in data['brands'] if b.get('id') == a.get('brand_id')), 'Brand')} / {next((p.get('name') for p in data['processes'] if p.get('id') == a.get('process_id')), 'Process')} · {a.get('allocation_percent', 100)}%" for a in eligible if a.get("id") == aid), "Select assignment"), disabled=new_status != "working") if assignment_ids else None
                    note = st.text_input("Manager note", value=target.get("notes") or "")
                    apply_change = st.form_submit_button("Apply change and revalidate", type="primary")
                if apply_change:
                    changed_entries = [dict(row) for row in entries]
                    changed = changed_entries[row_index]
                    changed["status"] = new_status
                    changed["notes"] = note.strip() or None
                    if new_status == "working" and assignment_choice:
                        chosen = next(a for a in eligible if a.get("id") == assignment_choice)
                        changed.update({"brand_id": chosen.get("brand_id"), "process_id": chosen.get("process_id"), "shift_name": chosen.get("shift_name") or "day"})
                    elif new_status != "working":
                        changed.update({"brand_id": None, "process_id": None, "shift_name": None})
                    retained_warnings = [c for c in result["conflicts"] if c.get("severity") == "warning" and c.get("conflict_type") in {"missing_work_rule", "work_rule_date_gap", "regional_holiday_unmapped"}]
                    checked = validate_month(data, month_start.year, month_start.month, changed_entries)
                    checked.extend(retained_warnings)
                    for coverage_row in result["coverage"]:
                        coverage_row["scheduled"] = sum(1 for row in changed_entries if row.get("status") == "working" and row.get("assignment_date") == coverage_row["date"] and row.get("brand_id") == coverage_row["brand_id"] and row.get("process_id") == coverage_row["process_id"])
                        coverage_row["gap"] = max(0, coverage_row["required"] - coverage_row["scheduled"])
                    result["entries"] = changed_entries
                    result["conflicts"] = checked
                    result["summary"].update({"working_days": sum(row.get("status") == "working" for row in changed_entries), "coverage_gaps": sum(c.get("conflict_type") == "coverage_gap" for c in checked), "errors": sum(c.get("severity") == "error" for c in checked), "warnings": sum(c.get("severity") == "warning" for c in checked)})
                    result["status"] = "validated" if result["summary"]["errors"] == 0 else "draft"
                    pack["result"] = result
                    pack["manual_changes"] = compare_entries(pack.get("base_entries", []), changed_entries, {e["id"]: display_name(e) for e in data["employees"]}, names(data["brands"], "name"), names(data["processes"], "name"))
                    st.session_state[preview_key] = pack
                    st.rerun()

        if existing and existing.get("status") not in {"published", "archived"}:
            confirm_replace = st.checkbox("I understand this will replace the saved assignments and findings for this month.", key=f"confirm_roster_replace_{month_key}")
        else:
            confirm_replace = False
        if existing and existing.get("status") in {"published", "archived"}:
            st.button("Save roster", disabled=True)
        else:
            can_save = inputs_unchanged and (not pack["roster_id"] or confirm_replace)
            if st.button("Save roster", type="primary", disabled=not can_save):
                try:
                    _save_roster(db, pack)
                    st.session_state.pop(preview_key, None)
                    st.success("Roster saved. It remains unpublished and can be reviewed below.")
                    st.rerun()
                except Exception as exc:
                    st.error("Roster was not saved. Refresh the preview and check database access before retrying.")

    st.divider()
    _saved_roster_view(db, data)


def availability_page(db: Any, data: dict[str, list[dict]]) -> None:
    st.header("Availability")
    employees = data["employees"]; emap = {e["id"]: display_name(e) for e in employees}; all_ids = list(emap)
    leaves, weekly, holidays = st.tabs(["Leave & comp-off", "Weekly offs", "Public holidays"])
    with leaves:
        table = "employee_availability"; rows = data[table]
        st.dataframe(pd.DataFrame([{"Employee": emap.get(r.get("employee_id"), "Unknown"), "Date": r.get("availability_date"), "Type": str(r.get("availability_type", "")).replace("_", " ").title(), "Approval": r.get("approval_status"), "Reason": r.get("reason")} for r in rows]), width="stretch", hide_index=True)
        add, edit = st.tabs(["Add availability", "Edit availability"])
        with add:
            with st.form("availability_add"):
                employee = st.selectbox("Employee", all_ids, format_func=lambda x: emap[x]) if all_ids else None; kind = st.selectbox("Type", ["planned_leave", "comp_off", "available", "unavailable"], format_func=lambda x: x.replace("_", " ").title()); day = st.date_input("Date"); approval = st.selectbox("Approval status", ["pending", "approved", "rejected"]); reason = st.text_area("Reason"); save = st.form_submit_button("Add availability", type="primary")
            if save:
                if not employee: st.warning("Add an employee first.")
                else:
                    try: write_row(db, table, {"employee_id": employee, "availability_date": day.isoformat(), "availability_type": kind, "approval_status": approval, "reason": reason or None}); st.success("Availability record added."); st.rerun()
                    except Exception as exc: show_error("add availability", exc)
        with edit:
            if rows:
                selected = st.selectbox("Record", [r["id"] for r in rows], format_func=lambda x: f"{emap.get(next(r for r in rows if r['id']==x).get('employee_id'),'?')} · {next(r for r in rows if r['id']==x).get('availability_date')} · {next(r for r in rows if r['id']==x).get('availability_type')}", key="availability_select"); row = next(r for r in rows if r["id"] == selected)
                with st.form("availability_edit"):
                    employee = st.selectbox("Employee", all_ids, index=all_ids.index(row["employee_id"]) if row.get("employee_id") in all_ids else 0, format_func=lambda x: emap[x]); kind = st.selectbox("Type", ["planned_leave", "comp_off", "available", "unavailable"], index=["planned_leave", "comp_off", "available", "unavailable"].index(row.get("availability_type"))); day = st.date_input("Date", value=date.fromisoformat(row["availability_date"])); approval = st.selectbox("Approval", ["pending", "approved", "rejected"], index=["pending", "approved", "rejected"].index(row.get("approval_status", "approved"))); reason = st.text_area("Reason", value=row.get("reason") or ""); save = st.form_submit_button("Save availability", type="primary")
                if save:
                    try: write_row(db, table, {"employee_id": employee, "availability_date": day.isoformat(), "availability_type": kind, "approval_status": approval, "reason": reason or None}, selected); st.success("Availability updated."); st.rerun()
                    except Exception as exc: show_error("update availability", exc)
    with weekly:
        rows = data["weekly_off_rules"]; day_names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
        st.dataframe(pd.DataFrame([{"Employee": emap.get(r.get("employee_id"), "Unknown"), "Day": day_names[int(r.get("day_of_week", 0))], "Preferred": r.get("is_preferred"), "From": r.get("effective_from"), "To": r.get("effective_to")} for r in rows]), width="stretch", hide_index=True)
        add, edit = st.tabs(["Add weekly off", "Edit weekly off"])
        with add:
            with st.form("weekly_add"):
                employee = st.selectbox("Employee", all_ids, format_func=lambda x: emap[x], key="weekly_employee") if all_ids else None; dow = st.selectbox("Day of week", range(7), format_func=lambda x: day_names[x]); preferred = st.checkbox("Preferred day", value=True); start = st.date_input("Effective from"); save = st.form_submit_button("Add weekly off", type="primary")
            if save:
                if not employee: st.warning("Add an employee first.")
                else:
                    try: write_row(db, "weekly_off_rules", {"employee_id": employee, "day_of_week": dow, "is_preferred": preferred, "effective_from": start.isoformat()}); st.success("Weekly-off rule added."); st.rerun()
                    except Exception as exc: show_error("add weekly off", exc)
        with edit:
            if rows:
                selected = st.selectbox("Weekly-off rule", [r["id"] for r in rows], format_func=lambda x: f"{emap.get(next(r for r in rows if r['id']==x).get('employee_id'),'?')} · {day_names[int(next(r for r in rows if r['id']==x).get('day_of_week',0))]} · {next(r for r in rows if r['id']==x).get('effective_from')}", key="weekly_select"); row = next(r for r in rows if r["id"] == selected)
                with st.form("weekly_edit"):
                    employee = st.selectbox("Employee", all_ids, index=all_ids.index(row["employee_id"]) if row.get("employee_id") in all_ids else 0, format_func=lambda x: emap[x]); dow = st.selectbox("Day", range(7), index=int(row.get("day_of_week", 0)), format_func=lambda x: day_names[x]); preferred = st.checkbox("Preferred day", value=bool(row.get("is_preferred"))); start = st.date_input("Effective from", value=date.fromisoformat(row["effective_from"])); end = st.date_input("Effective to (optional; leave blank)", value=date.fromisoformat(row["effective_to"]) if row.get("effective_to") else None); save = st.form_submit_button("Save weekly-off rule", type="primary")
                if save:
                    if end and end < start: st.warning("End date must be on or after start date.")
                    else:
                        try: write_row(db, "weekly_off_rules", {"employee_id": employee, "day_of_week": dow, "is_preferred": preferred, "effective_from": start.isoformat(), "effective_to": end.isoformat() if end else None}, selected); st.success("Weekly-off rule updated."); st.rerun()
                        except Exception as exc: show_error("update weekly off", exc)
    with holidays:
        rows = data["public_holidays"]
        st.dataframe(pd.DataFrame([{"Date": r.get("holiday_date"), "Holiday": r.get("name"), "Region": r.get("region"), "Applies to all": r.get("applies_to_all")} for r in rows]), width="stretch", hide_index=True)
        add, edit = st.tabs(["Add holiday", "Edit holiday"])
        with add:
            with st.form("holiday_add"):
                day = st.date_input("Holiday date"); name = st.text_input("Holiday name *"); region = st.text_input("Region", value="India"); all_staff = st.checkbox("Applies to all", value=True); save = st.form_submit_button("Add public holiday", type="primary")
            if save:
                if not name.strip() or not region.strip(): st.warning("Holiday name and region are required.")
                else:
                    try: write_row(db, "public_holidays", {"holiday_date": day.isoformat(), "name": name.strip(), "region": region.strip(), "applies_to_all": all_staff}); st.success("Public holiday added."); st.rerun()
                    except Exception as exc: show_error("add public holiday", exc)
        with edit:
            if rows:
                selected = st.selectbox("Holiday", [r["id"] for r in rows], format_func=lambda x: f"{next(r for r in rows if r['id']==x).get('holiday_date')} · {next(r for r in rows if r['id']==x).get('name')}", key="holiday_select"); row = next(r for r in rows if r["id"] == selected)
                with st.form("holiday_edit"):
                    day = st.date_input("Date", value=date.fromisoformat(row["holiday_date"])); name = st.text_input("Name *", value=row.get("name", "")); region = st.text_input("Region", value=row.get("region", "India")); all_staff = st.checkbox("Applies to all", value=bool(row.get("applies_to_all", True))); save = st.form_submit_button("Save holiday", type="primary")
                if save:
                    if not name.strip() or not region.strip(): st.warning("Holiday name and region are required.")
                    else:
                        try: write_row(db, "public_holidays", {"holiday_date": day.isoformat(), "name": name.strip(), "region": region.strip(), "applies_to_all": all_staff}, selected); st.success("Public holiday updated."); st.rerun()
                        except Exception as exc: show_error("update public holiday", exc)


def main() -> None:
    require_access()
    st.title("Smart Roster Management")
    st.caption("Monthly roster planning, review, and reporting")
    try:
        db = get_supabase_client()
        data = {table: read_rows(db, table, order) for table, order in [
            ("employees", "employee_code"), ("brands", "name"), ("processes", "name"),
            ("pods", "name"), ("employee_assignments", "starts_on"),
            ("employee_availability", "availability_date"), ("weekly_off_rules", "effective_from"),
            ("public_holidays", "holiday_date"), ("work_rules", "effective_from"),
            ("rosters", "roster_month")
        ]}
    except Exception as exc:
        st.error("The dashboard could not load its data. Verify the server-side Supabase settings and database access.")
        st.stop()
    page = st.sidebar.radio("Management", ["Dashboard", "Employees", "Brands", "Pods", "Processes", "Availability", "Coverage rules", "Rosters"])
    st.sidebar.caption("Database-backed management · monthly planning stays unpublished until reviewed")
    if page == "Dashboard": render_dashboard(data)
    elif page == "Employees": employee_page(db, data)
    elif page == "Brands": brand_page(db, data)
    elif page == "Pods": catalog_page(db, data, "Pods")
    elif page == "Processes": catalog_page(db, data, "Processes")
    elif page == "Availability": availability_page(db, data)
    elif page == "Coverage rules": work_rules_page(db, data)
    else: roster_page(db, data)


if __name__ == "__main__":
    main()
