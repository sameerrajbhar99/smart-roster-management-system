-- Apply this script in the Supabase SQL Editor.
-- RLS is enabled and no client policies are added yet (client access defaults to deny).
create extension if not exists pgcrypto;

create table if not exists public.pods (
 id uuid primary key default gen_random_uuid(),
 name text not null unique, lead_employee_id uuid, description text,
 created_at timestamptz not null default now()
);
create table if not exists public.employees (
 id uuid primary key default gen_random_uuid(),
 employee_code text not null unique, first_name text not null, last_name text not null,
 email text not null unique,
 pod_id uuid not null references public.pods(id) on delete restrict,
 is_pod_lead boolean not null default false, active boolean not null default true,
 timezone text not null default 'Asia/Kolkata',
 created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
alter table public.pods drop constraint if exists pods_lead_employee_id_fkey;
alter table public.pods add constraint pods_lead_employee_id_fkey
 foreign key (lead_employee_id) references public.employees(id) on delete set null;

create table if not exists public.brands (
 id uuid primary key default gen_random_uuid(), name text not null unique,
 timezone text not null default 'Asia/Kolkata', notes text,
 active boolean not null default true, created_at timestamptz not null default now()
);
create table if not exists public.processes (
 id uuid primary key default gen_random_uuid(), code text not null unique,
 name text not null unique, description text, active boolean not null default true
);
create table if not exists public.employee_assignments (
 id uuid primary key default gen_random_uuid(),
 employee_id uuid not null references public.employees(id) on delete cascade,
 brand_id uuid not null references public.brands(id) on delete cascade,
 process_id uuid not null references public.processes(id) on delete restrict,
 allocation_percent smallint not null default 100 check (allocation_percent between 1 and 100),
 shift_name text not null default 'day', starts_on date not null default current_date,
 ends_on date, active boolean not null default true, created_at timestamptz not null default now(),
 check (ends_on is null or ends_on >= starts_on),
 unique (employee_id, brand_id, process_id, starts_on)
);
create table if not exists public.work_rules (
 id uuid primary key default gen_random_uuid(),
 brand_id uuid not null references public.brands(id) on delete cascade,
 process_id uuid not null references public.processes(id) on delete cascade,
 -- PostgreSQL DOW: Sunday=0 through Saturday=6.
 operating_weekdays smallint[] not null default array[0,1,2,3,4,5,6],
 works_on_public_holidays boolean not null default false,
 min_staff_weekday smallint not null default 1 check (min_staff_weekday >= 0),
 min_staff_saturday smallint not null default 1 check (min_staff_saturday >= 0),
 min_staff_sunday smallint not null default 1 check (min_staff_sunday >= 0),
 effective_from date not null default current_date, effective_to date,
 check (operating_weekdays <@ array[0,1,2,3,4,5,6]::smallint[]),
 check (effective_to is null or effective_to >= effective_from),
 unique (brand_id, process_id, effective_from)
);
create table if not exists public.employee_availability (
 id uuid primary key default gen_random_uuid(),
 employee_id uuid not null references public.employees(id) on delete cascade,
 availability_date date not null,
 availability_type text not null check (
  availability_type in ('available','planned_leave','comp_off','unavailable')),
 approval_status text not null default 'approved' check (
  approval_status in ('pending','approved','rejected')),
 reason text, created_at timestamptz not null default now(),
 unique (employee_id, availability_date, availability_type)
);
create table if not exists public.public_holidays (
 id uuid primary key default gen_random_uuid(), holiday_date date not null,
 name text not null, region text not null default 'India',
 applies_to_all boolean not null default true, created_at timestamptz not null default now(),
 unique (holiday_date, name, region)
);
create table if not exists public.weekly_off_rules (
 id uuid primary key default gen_random_uuid(),
 employee_id uuid not null references public.employees(id) on delete cascade,
 day_of_week smallint not null check (day_of_week between 0 and 6),
 is_preferred boolean not null default false, effective_from date not null default current_date,
 effective_to date, check (effective_to is null or effective_to >= effective_from),
 unique (employee_id, day_of_week, effective_from)
);
create table if not exists public.rosters (
 id uuid primary key default gen_random_uuid(), roster_month date not null,
 status text not null default 'draft' check (status in ('draft','validated','published','archived')),
 generated_at timestamptz, published_at timestamptz, created_by text, notes text,
 created_at timestamptz not null default now(), unique (roster_month)
);
create table if not exists public.roster_assignments (
 id uuid primary key default gen_random_uuid(),
 roster_id uuid not null references public.rosters(id) on delete cascade,
 employee_id uuid not null references public.employees(id) on delete restrict,
 assignment_date date not null,
 brand_id uuid references public.brands(id) on delete restrict,
 process_id uuid references public.processes(id) on delete restrict,
 status text not null check (status in ('working','weekly_off','public_holiday','leave','comp_off','unassigned')),
 shift_name text, notes text, created_at timestamptz not null default now(),
 unique (roster_id, employee_id, assignment_date, brand_id, process_id)
);
create table if not exists public.scheduling_conflicts (
 id uuid primary key default gen_random_uuid(),
 roster_id uuid not null references public.rosters(id) on delete cascade,
 conflict_type text not null,
 severity text not null check (severity in ('info','warning','error')),
 conflict_date date, employee_id uuid references public.employees(id) on delete set null,
 brand_id uuid references public.brands(id) on delete set null,
 process_id uuid references public.processes(id) on delete set null,
 message text not null, resolved boolean not null default false, resolution_notes text,
 created_at timestamptz not null default now()
);

create index if not exists idx_employees_pod_active on public.employees(pod_id, active);
create index if not exists idx_assignments_employee_dates on public.employee_assignments(employee_id, starts_on, ends_on);
create index if not exists idx_assignments_brand_process on public.employee_assignments(brand_id, process_id, active);
create index if not exists idx_work_rules_pair_dates on public.work_rules(brand_id, process_id, effective_from, effective_to);
create index if not exists idx_availability_date_type on public.employee_availability(availability_date, availability_type, approval_status);
create index if not exists idx_availability_employee_date on public.employee_availability(employee_id, availability_date);
create index if not exists idx_holidays_date on public.public_holidays(holiday_date);
create index if not exists idx_weekly_off_employee_dates on public.weekly_off_rules(employee_id, effective_from, effective_to);
create index if not exists idx_roster_assignments_roster_date on public.roster_assignments(roster_id, assignment_date);
create index if not exists idx_roster_assignments_employee_date on public.roster_assignments(employee_id, assignment_date);
create index if not exists idx_roster_assignments_brand_proc_date on public.roster_assignments(brand_id, process_id, assignment_date);
create index if not exists idx_conflicts_roster_status_date on public.scheduling_conflicts(roster_id, resolved, conflict_date);

alter table public.pods enable row level security;
alter table public.employees enable row level security;
alter table public.brands enable row level security;
alter table public.processes enable row level security;
alter table public.employee_assignments enable row level security;
alter table public.work_rules enable row level security;
alter table public.employee_availability enable row level security;
alter table public.public_holidays enable row level security;
alter table public.weekly_off_rules enable row level security;
alter table public.rosters enable row level security;
alter table public.roster_assignments enable row level security;
alter table public.scheduling_conflicts enable row level security;
