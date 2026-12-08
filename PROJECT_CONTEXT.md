# Project Context — Smart Roster Management System

## Purpose

A browser-based management tool for monthly workforce scheduling across brands, processes, and operational pods. It uses the existing Supabase database and helps managers configure coverage rules, prepare rosters, review conflicts, and export schedules.

## Architecture

- Streamlit interface: `app.py`.
- Supabase connection: `src/db/supabase_client.py`, using server-side environment values.
- Scheduling engine: `src/scheduling/engine.py`, using OR-Tools CP-SAT.
- Database schema: `database/schema.sql`.
- Fictional sample records: `data/seed_data.py`.
- Dependencies: Streamlit, Supabase Python client, pandas, Plotly, OR-Tools, and openpyxl.

## Data model

Employees belong to pods. Pods may have a lead employee. `employee_assignments` links employees to brands and processes with allocation percentages, shifts, and effective dates. Work rules define operating days, public-holiday behavior, and staffing minimums for each brand/process pair. Availability, weekly offs, holidays, roster entries, and scheduling conflicts are stored separately.

## Scheduling behavior

The solver plans daily assignments against active employee assignments and effective work rules. Approved leave, comp-off, unavailability, required weekly offs, closed operating dates, incompatible shifts, and allocation above 100% are treated as hard constraints. Preferred weekly offs and balanced workload are soft preferences. Coverage shortages and configuration warnings are shown for manager review.

## Manager workflow

Managers maintain employee, brand, process, pod, assignment, availability, and coverage-rule records. They build a monthly preview, review coverage and conflicts, compare changes with the saved schedule, optionally make a schedule adjustment and revalidate it, then confirm saving. Saved rosters can be viewed by company, pod, brand, process, or employee and exported to CSV or Excel. The app does not publish rosters.

## Security and limitations

The app uses the Supabase service-role key on the server because the current row-level security policies do not permit manager writes with the anon key. A shared `APP_PASSWORD` gates the manager dashboard for a controlled demo; it is not individual sign-in or role-based access control. Use fictional records for demos and do not commit `.env` or Streamlit secrets. Regional holidays cannot be mapped to employees because the employee table has no region field. Replacing a saved roster uses multiple database requests, not one transaction, so inspect a roster if a write is interrupted.

## Verification

Offline checks are in `tests/scheduler_checks.py` and `tests/manager_change_smoke.py`. They cover the fictional seed data, monthly coverage, availability, weekly offs, holidays, warning and error cases, assignment overlap limits, saved coverage gaps, staffing scale, and schedule-change validation. The seed check stubs database writes in memory. Live Supabase writes and hosted deployment must be verified in the owner’s demo environment.
