# Smart Roster Management System

A Streamlit dashboard for creating and reviewing monthly staff rosters across brands, processes, and operational pods.

## Deployment

**Live demo:** [Open the password-protected demo](https://smart-roster-management-system-7tqxjkcbof8psjwfvtehq7.streamlit.app/). Demo password is shared on request.

## What the assignment asked for

- Maintain employees, pods, brands, processes, work rules, availability, weekly offs, and holidays.
- Generate monthly rosters, check coverage and conflicts, let a manager review or adjust a draft, and export reports as CSV or Excel.
- Keep roster publishing under manager control.

## Architecture and scheduling answers

1. **How are the entities related?** Employees belong to pods. Employee assignments connect employees to brands and processes, with allocation, shift, and effective dates. Separate records hold work rules, availability, weekly offs, holidays, rosters, and conflicts.
2. **How are schedules generated?** OR-Tools CP-SAT fills daily coverage from active assignments and work rules. Approved time off, required weekly offs, closed days, shift compatibility, minimum staffing, and the 100% daily allocation limit are hard constraints. Preferred weekly offs and workload balance are preferences.
3. **How do single-person and shared brands work?** The same model supports one or multiple eligible employees per brand/process. An employee can cover multiple assignments only when allocation and shifts remain compatible.
4. **What if the only assigned employee is unavailable?** The solver excludes that employee for the approved absence, reports the coverage gap, and leaves the roster in draft for manager review.
5. **How are conflicts handled?** The app reports coverage gaps, invalid assignments, unavailable or over-allocated staff, shift conflicts, pending time off, and missing calendar rules. Errors prevent validation.
6. **What is automated and what remains with the manager?** Generation, validation, comparisons, coverage reports, and exports are automated. Managers configure rules, review results, make adjustments, and confirm saving. Publishing remains a manager decision.
7. **How would the system scale if the team doubled?** Add paginated queries and database aggregates, review indexes, and move schedule generation to a background job with saved run history. Benchmark with larger representative data.
8. **What would be improved next?** Add individual sign-in and roles, transaction-safe saves with an audit trail, and a reviewed approval/publishing workflow.

## Run and verify

Install dependencies with `pip install -r requirements.txt`, configure the server values listed in `.env.example`, then run `streamlit run app.py`.

Offline checks:

```powershell
python tests\scheduler_checks.py
python tests\manager_change_smoke.py
```

These checks use fictional or in-memory data and do not contact Supabase.

