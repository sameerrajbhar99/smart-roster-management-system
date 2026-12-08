# Demo Script (about 4 minutes)

Use the fictional sample data in a separate demo Supabase project. Sign in with the demo password before screen recording. Do not show secrets, personal data, or account settings.

## 0:00–0:30 — Introduce the problem

“This is a monthly roster tool for a team serving multiple brands and processes. It keeps brand operating calendars separate from employee availability and weekly offs. The sample contains 30 employees across five pods and 25 brands, including single-person and shared teams.”

Show the dashboard counts and employee-by-pod / brand summaries.

## 0:30–1:10 — Show rules and assignments

Open **Brands** and show an employee-to-brand/process assignment. Open **Coverage rules** and show that different processes can have different operating days and minimum staff. Mention that managers can edit these records without code changes.

## 1:10–2:10 — Generate a monthly roster

Open **Rosters**, choose a month with sample records, and select **Build roster preview**. Point out staffing, coverage gaps, warnings, and the employee/date schedule. Explain that CP-SAT observes approved leave, required weekly offs, allocation caps, shifts, calendars, and coverage minimums. Keep the preview in view until its result is ready.

## 2:10–3:05 — Demonstrate a change and its impact

In the preview, expand **Make a manager change and validate it**. Select a working row for a multi-person brand, change the work assignment or status, enter a short manager note, and apply the change. Show the refreshed validation results and any coverage gap. If the chosen month/data does not produce a gap, choose a single-resource brand row so removing its only worker demonstrates the gap. Explain that a manager must review and resolve the issue before treating the roster as ready.

## 3:05–3:40 — Save and view stakeholder reports

If the preview is acceptable, save it; confirm replacement if the month already has a draft. Show the saved roster and switch among company, pod, brand, process, or employee views. Point out the coverage/findings table and CSV/Excel download buttons.

## 3:40–4:00 — Close with trade-offs

“The application prepares, validates, and reports rosters, but leaves publishing under manager control. For this assessment demo the app uses a shared password and fictional records; before real operations it needs individual roles, audit history, and transaction-safe saves.”

### Before recording

- Verify the selected demo month has roster inputs and at least one meaningful example to show.
- Test that the manager change produces a validation result and that export downloads open correctly.
- Avoid showing the password, service key, `.env`, or Supabase secrets page.
