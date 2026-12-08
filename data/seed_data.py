"""Idempotently upsert fictional  data into Supabase.

Apply database/schema.sql first. Run this trusted local script with a service role
key in .env. The key is never used by the Streamlit app.
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from uuid import UUID, uuid5

from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()
NAMESPACE = UUID("8b21da88-d125-4aa0-bdd7-65b191e80100")
START = date(2026, 1, 1)

def ident(label: str) -> str:
    return str(uuid5(NAMESPACE, label))

PODS = [("north", "Northstar Pod"), ("south", "Sundial Pod"),
        ("east", "Cedar Pod"), ("west", "Harbor Pod"),
        ("central", "Juniper Pod")]
PEOPLE = [
 ("E001","Aarav","Mehta"),("E002","Diya","Nair"),("E003","Kabir","Rao"),
 ("E004","Anaya","Iyer"),("E005","Vivaan","Shah"),("E006","Ishita","Kapoor"),
 ("E007","Reyansh","Das"),("E008","Saanvi","Menon"),("E009","Advik","Kulkarni"),
 ("E010","Myra","Bose"),("E011","Arjun","Pillai"),("E012","Aadhya","Joshi"),
 ("E013","Krish","Reddy"),("E014","Kiara","Saxena"),("E015","Rohan","Bhat"),
 ("E016","Navya","Patel"),("E017","Ishaan","Ghosh"),("E018","Tara","Dutta"),
 ("E019","Atharv","Shetty"),("E020","Meera","Chawla"),("E021","Dhruv","Pawar"),
 ("E022","Pari","Sethi"),("E023","Yuvaan","Mishra"),("E024","Riya","Fernandes"),
 ("E025","Samarth","Bajaj"),("E026","Aanya","Krishnan"),("E027","Neil","Chatterjee"),
 ("E028","Sara","Thomas"),("E029","Vihaan","Malhotra"),("E030","Mira","Desai")]
BRANDS = [
 "Mango Kite","River & Root","Copper Finch","Cloudberry Home","Olive Lantern",
 "Paper Harbor","Sunroom Supply","Quiet Current","Little Fern Market","Amber Orchard",
 "Bluejay Pantry","Cedar & Clay","Dawn Parcel","Everwell Goods","Fable Thread",
 "Golden Poppy","Hearthside Lab","Indigo Basket","Juniper Trail","Kindred Field",
 "Lumen Pantry","Marigold Works","Northwind Naturals","Open Meadow Co","Pebble & Pine"]
PROCESSES = [("CS","Customer Support"),("ACC","Abandoned Cart Conversions"),
             ("RET","Retention"),("NDR","Non-Delivery Report"),("OPS","Order Operations")]
# PostgreSQL DOW numbering: Sunday=0 ... Saturday=6.
CALENDARS = [
 ([0,1,2,3,4,5,6],True),([0,1,2,3,4,5,6],False),
 ([1,2,3,4,5,6],False),([1,2,3,4,5],False),([1,2,3,4,5,6],True)]
MULTI = {21:[21,22],22:[23,24],23:[25,26],24:[27,28],25:[29,30]}
HOLIDAYS = [(date(2026,1,26),"Republic Day"),(date(2026,3,4),"Holi"),
 (date(2026,8,15),"Independence Day"),(date(2026,10,2),"Gandhi Jayanti"),
 (date(2026,11,8),"Diwali")]

def get_client() -> Client:
    url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env.")
    return create_client(url, key)

def upsert(client: Client, table: str, rows: list[dict]) -> None:
    if rows:
        client.table(table).upsert(rows, on_conflict="id").execute()

def main() -> None:
    db = get_client()
    preferred_off_by_employee = {
        ident(f"employee-{code}"): (number - 1) % 7
        for number, (code, _first, _last) in enumerate(PEOPLE, 1)
    }
    upsert(db, "pods", [
        {"id":ident(f"pod-{slug}"),"name":name,
         "description":"Fictional sample operations pod"} for slug,name in PODS])
    employees = []
    for number,(code,first,last) in enumerate(PEOPLE,1):
        pod_index = (number-1)//6
        employees.append({
            "id":ident(f"employee-{code}"),"employee_code":code,
            "first_name":first,"last_name":last,"email":f"{code.lower()}@example.test",
            "pod_id":ident(f"pod-{PODS[pod_index][0]}"),
            "is_pod_lead":(number-1)%6==0,"active":True,"timezone":"Asia/Kolkata"})
    upsert(db,"employees",employees)
    upsert(db, "pods", [
        {
            "id": ident(f"pod-{slug}"),
            "name": _name,
            "lead_employee_id": ident(f"employee-{PEOPLE[i*6][0]}")
        }
        for i, (slug, _name) in enumerate(PODS)
    ])
    upsert(db,"brands",[
        {"id":ident(f"brand-{n:02d}"),"name":name,"timezone":"Asia/Kolkata",
         "notes":"Fictional assessment sample brand","active":True}
        for n,name in enumerate(BRANDS,1)])
    upsert(db,"processes",[
        {"id":ident(f"process-{code}"),"code":code,"name":name,"active":True}
        for code,name in PROCESSES])

    assignments, rules = [], []
    for brand_no in range(1,26):
        members = MULTI.get(brand_no,[brand_no])
        process_pair = [0,1+(brand_no-1)%4]
        if brand_no in MULTI:
            pairs = ([(members[0],0),(members[1],0)] if brand_no==25 else
                     [(members[0],process_pair[0]),(members[1],process_pair[1])])
        else:
            pairs = [(members[0],process_pair[0]),(members[0],process_pair[1])]
        for person_no,process_index in pairs:
            code=PROCESSES[process_index][0]
            assignments.append({
                "id":ident(f"assign-{brand_no}-{person_no}-{code}"),
                "employee_id":ident(f"employee-E{person_no:03d}"),
                "brand_id":ident(f"brand-{brand_no:02d}"),
                "process_id":ident(f"process-{code}"),
                "allocation_percent":50 if len(pairs)==2 and len(members)==1 else 100,
                "shift_name":"day","starts_on":str(START),"active":True})
        for pidx in sorted({p for _,p in pairs}):
            weekdays,holiday_open=CALENDARS[(brand_no-1)%len(CALENDARS)]
            assigned_people = [
                person_no for person_no, process_index in pairs if process_index == pidx
            ]
            # Keep the fictional sample internally feasible: a single-person
            # process is closed on its assigned worker's preferred weekly off.
            # For a shared process, close it only when all assigned workers are off.
            operating_weekdays = set(weekdays)
            if len(assigned_people) == 1:
                employee_id = ident(f"employee-E{assigned_people[0]:03d}")
                operating_weekdays.discard(preferred_off_by_employee[employee_id])
            elif brand_no == 25:
                # The shared two-person process has both workers off on distinct days.
                operating_weekdays.difference_update(
                    preferred_off_by_employee[ident(f"employee-E{person_no:03d}")]
                    for person_no in assigned_people
                )
            # Do not demand more staff than this pair has assigned.
            minimum_weekday = (
                2 if brand_no == 25 and PROCESSES[pidx][0] == "CS" else 1
            )
            rules.append({
                "id":ident(f"rule-{brand_no}-{PROCESSES[pidx][0]}"),
                "brand_id":ident(f"brand-{brand_no:02d}"),
                "process_id":ident(f"process-{PROCESSES[pidx][0]}"),
                "operating_weekdays":sorted(operating_weekdays),
                "works_on_public_holidays":holiday_open,
                "min_staff_weekday":minimum_weekday,
                "min_staff_saturday":1 if 6 in operating_weekdays else 0,
                "min_staff_sunday":1 if 0 in operating_weekdays else 0,
                "effective_from":str(START),"effective_to":None})
    upsert(db,"employee_assignments",assignments)
    upsert(db,"work_rules",rules)

    weekly=[]
    for n,(code,_,_) in enumerate(PEOPLE,1):
        dow=preferred_off_by_employee[ident(f"employee-{code}")]
        weekly.append({"id":ident(f"weekly-off-{code}-{dow}"),
            "employee_id":ident(f"employee-{code}"),"day_of_week":dow,
            "is_preferred":True,"effective_from":str(START)})
    upsert(db,"weekly_off_rules",weekly)

    holidays=[{"id":ident(f"holiday-{day.isoformat()}"),
        "holiday_date":day.isoformat(),"name":name,"region":"India","applies_to_all":True}
        for day,name in HOLIDAYS]
    upsert(db,"public_holidays",holidays)

    availability=[]
    for n,(code,_,_) in enumerate(PEOPLE[:12],1):
        kind="planned_leave" if n%2 else "comp_off"
        day=date(2026,2,9)+timedelta(days=n-1)
        availability.append({"id":ident(f"availability-{code}-{day}-{kind}"),
            "employee_id":ident(f"employee-{code}"),"availability_date":day.isoformat(),
            "availability_type":kind,"approval_status":"approved",
            "reason":"Fictional sample planned time away"})
    upsert(db,"employee_availability",availability)
    print(f"Seed complete: 30 employees, 25 brands (20 single-employee), "
          f"{len(assignments)} assignments, {len(rules)} rules, "
          f"{len(weekly)} weekly-off patterns, {len(availability)} availability rows, "
          f"{len(holidays)} holidays.")

if __name__=="__main__":
    main()


