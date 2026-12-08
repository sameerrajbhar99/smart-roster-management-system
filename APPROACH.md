# Approach Note — Smart Roster Management System

The application models employees, pods, brands, and processes as related Supabase records. Dated employee assignments carry allocation, shift, and effective dates; separate tables hold work calendars, staffing minimums, availability, weekly offs, holidays, roster rows, and conflicts. This keeps client operating rules separate from each employee's own schedule.

Monthly planning uses OR-Tools CP-SAT. Required coverage, approved time off, required weekly offs, operating calendars, compatible shifts, and the 100% daily allocation limit are hard constraints. Preferred weekly offs and balanced workload are optimization preferences. When coverage cannot be met, the system identifies the affected brand/process/date and keeps the roster in draft for manager review.

Streamlit provides the manager interface and talks to Supabase from the server. A shared password gates the assessment demo, while the service-role key stays in server secrets. This is a controlled-demo setup, not production identity or role-based access. Managers review generated schedules, may change an employee/date row and revalidate the plan, then confirm saving. Saved schedules can be viewed by company, pod, brand, process, or employee and exported to CSV/Excel. Publishing remains outside the application.

Key trade-offs: re-generation is transparent and reviewable, but roster replacement spans multiple database requests rather than one transaction. Regional holidays are shown as warnings because employees do not yet have a region attribute. The next steps for operational use are individual sign-in and roles, atomic writes with audit history, and a reviewed publishing workflow.
