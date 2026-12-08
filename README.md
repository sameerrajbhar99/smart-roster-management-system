# Smart Roster Management System

A Streamlit manager dashboard for preparing monthly employee schedules across brands, processes, and operational pods. It supports workforce records, client-specific calendars, availability, roster generation, conflict review, schedule adjustments, and reporting.

## Features

- Manage employees, brands, processes, pods, assignments, work calendars, holidays, leave, comp-off, availability, and weekly-off rules.
- Generate monthly plans with OR-Tools CP-SAT and review coverage gaps and conflicts before saving.
- Make a manager schedule adjustment and revalidate the full schedule.
- Compare a preview with a saved month and require confirmation before replacing it.
- View saved schedules by company, pod, brand, process, or employee.
- Export the current schedule view as CSV or download an Excel report with roster, coverage, and findings sheets.
- Keep schedules in draft or validated status. The app does not publish rosters.

## Local setup (Windows PowerShell)

From this project folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and a long private `APP_PASSWORD`. Keep `.env` on your computer and never commit or share it. Then run:

```powershell
streamlit run app.py
```

Sign in with the `APP_PASSWORD` you set. Do not rerun `database/schema.sql` or `data/seed_data.py` against a database that already has the intended records. For a new demo database only, create the tables once from `database/schema.sql`, then run `python data/seed_data.py` using that demo project server settings. The sample records are fictional.

## GitHub and Streamlit Community Cloud

1. Create a GitHub repository. Make it accessible to the reviewer if required. From this folder, run:

   ```powershell
   git init -b main
   git add .
   git commit -m "Smart Roster Management System"
   git remote add origin https://github.com/<your-account>/<your-repository>.git
   git push -u origin main
   ```

   `.gitignore` excludes `.env`, `.venv`, and Streamlit secrets. Check the staged files before pushing.
2. Use a separate Supabase project for the demo. Create its tables with `database/schema.sql`, seed fictional records, and test locally.
3. In Streamlit Community Cloud, create an app from the repository and set the main file to `app.py`.
4. Add these values under **Settings → Secrets**:

   ```toml
   SUPABASE_URL = "https://your-project.supabase.co"
   SUPABASE_SERVICE_ROLE_KEY = "your-server-side-service-role-key"
   APP_PASSWORD = "a-long-random-demo-password"
   ```

5. Deploy and check sign-in, dashboard data, schedule generation, manager change validation, and CSV/Excel downloads. Give the reviewer the app URL and demo password privately.

### Security notes

The app uses the Supabase service-role key on the server because the current row-level security policies do not allow manager writes with an anon key. The key is not shown in the interface or exports. `APP_PASSWORD` is a shared gate for a controlled demo, not individual accounts or role-based access. Use fictional data. Do not use this setup for real employee data or an unrestricted public service. Add individual sign-in, roles, and an audit trail before production use. Rotate any credential that may have been exposed.

Replacing a saved roster uses multiple database requests rather than one transaction. If a database write stops midway, inspect that saved month before retrying. Regional holidays cannot be mapped to employees because the current employee table has no region field. Published and archived schedules cannot be replaced in this app.

## Architecture and design answers

1. **How are the entities related?** Employees belong to pods, and a pod can name a lead employee. `employee_assignments` links employees to brands and processes with allocations, shifts, and effective dates. Work rules define calendars and minimum staffing per brand/process pair. Availability, weekly offs, holidays, schedules, and findings are stored separately.
2. **How are schedules generated and checked?** OR-Tools CP-SAT assigns eligible employees to required brand/process/date coverage. Approved leave and comp-off, required weekly offs, operating calendars, staffing minimums, compatible shifts, and the daily 100% allocation cap are hard constraints. Preferred weekly offs and workload balance are soft preferences.
3. **How do single-person and multi-person brands work?** The same assignment model supports one or several employees per brand/process. Employees can cover multiple processes or brands when their combined allocation and shift are compatible. Fictional sample records include both single-person and shared teams.
4. **What if the only assigned employee is unavailable?** Approved absence removes that employee from the solver candidate set. The schedule shows the resulting coverage gap and remains a draft until a manager reviews the issue.
5. **How are conflicts handled?** The app reports coverage gaps, invalid assignments, approved absence and required-off conflicts, allocation overload, incompatible shifts, pending time away, and missing calendar information. Errors prevent a schedule from being marked validated.
6. **What is automated and what stays with the manager?** Generation, validation, coverage checking, change comparison, and exports are automated. Managers configure rules, review findings, make adjustments, and confirm replacing a saved month. Publishing remains a separate manager decision.
7. **What would change if the team doubled?** Add paginated server-side queries and database aggregates, review indexes with query plans, and move planning into a background job with saved run history. Test solver time with larger representative data.
8. **What would be improved next?** Add individual accounts and manager roles, transaction-safe saves with an audit trail, and an approval/publishing workflow. Expand integration checks against a dedicated demo database.

## Checks

After installing requirements, run these offline checks from the project folder:

```powershell
python tests\scheduler_checks.py
python tests\manager_change_smoke.py
```

The scheduler checks cover staffing, time away, weekly offs, holidays, warning and error cases, schedule comparison, assignment-date overlap limits, saved coverage gaps, the fictional 30-employee seed data, and a 30-employee/25-brand scale example. Seed data is captured with an in-memory stub, so the checks do not contact Supabase. Live Supabase writes and hosted deployment should be verified in the project owner demo environment.

## Submission

Before submitting, include the deployed application URL, GitHub repository URL, LinkedIn profile URL, and your name. Do not place app passwords or Supabase credentials in the repository.
