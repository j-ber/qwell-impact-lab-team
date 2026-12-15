#!/usr/bin/env python3
"""Track 3 (Impact Dashboards) data, written to data/impact/dashboard/.

Weekly operating totals, channel reach, goals, a metric dictionary, release labels,
fictional survey aggregates with one withheld cell, population reach, volunteer
activity, resource-navigation requests, and a live drop for the week of 2026-11-30.

Reads core files from data/ and never rewrites them. Standard library only, and
deterministic: it uses its own random stream (seed 20261214 + 401) and no clock.

    python tools/ext/gen_dashboard.py
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

OFFSET = 401
SEED = 20261214 + OFFSET

WEEK0 = dt.date(2025, 12, 1)       # a Monday; the core year starts here
N_WEEKS = 52                       # full weeks through Sunday 2026-11-29
MAIN_END = dt.date(2026, 11, 29)   # latest source date of the main files
LIVE_WEEK = dt.date(2026, 11, 30)  # the live drop's week (Mon 2026-11-30 to Sun 2026-12-06)
LIVE_END = dt.date(2026, 12, 6)
CORE_DAILY_END = dt.date(2026, 11, 30)  # last row of org_metrics_daily.csv
SHIFT_LOG_START = dt.date(2025, 12, 1)  # volunteer_shifts.csv starts here
SHIFT_LOG_END = dt.date(2026, 11, 30)
ACTIVE_WINDOW_DAYS = 60
RESEARCH_MIN_CELL = 10             # survey cells with n under 10 are withheld
FLOOR = 5                          # the app's privacy floor for counts of people or actions

AUDIENCES = ["leadership", "civic_partner", "business_partner", "donor", "public"]
ALL_AREAS = "All areas"
AREAS = [  # (area, ZIPs) for the ZIPs that appear in survey_responses.csv
    ("Central", ["78701", "78703", "78751", "78756"]),
    ("East", ["78702", "78722", "78723"]),
    ("Southeast", ["78741"]),
    ("South", ["78704", "78745", "78748"]),
    ("North", ["78752", "78753", "78757", "78758", "78759"]),
    ("Northern suburbs", ["78613", "78660", "78664"]),
]
ZIP_AREA = {z: a for a, zs in AREAS for z in zs}
NEIGHBORHOOD_AREA = {  # events.csv neighborhoods, through their ZIPs in the core generator
    "Downtown": "Central", "Clarksville": "Central", "Hyde Park": "Central", "North Loop": "Central", "Rosedale": "Central",
    "East Austin": "East", "Holly": "East", "Cherrywood": "East", "Mueller": "East", "Windsor Park": "East",
    "Montopolis": "Southeast", "Riverside": "Southeast",
    "South Congress": "South", "Bouldin Creek": "South", "Travis Heights": "South", "Zilker": "South",
    "St. Johns": "North", "Crestview": "North", "Allandale": "North", "Brentwood": "North",
}
# Illustrative only: round numbers chosen for the exercise. Not census figures and not QWELL's.
EST_LGBTQIA_ADULTS = {"Central": 22000, "East": 24000, "Southeast": 12000, "South": 27000, "North": 31000, "Northern suburbs": 19000}

QUARTERS = [
    ("FY2026-Q1", dt.date(2025, 12, 1), dt.date(2026, 2, 28)),
    ("FY2026-Q2", dt.date(2026, 3, 1), dt.date(2026, 5, 31)),
    ("FY2026-Q3", dt.date(2026, 6, 1), dt.date(2026, 8, 31)),
    ("FY2026-Q4", dt.date(2026, 9, 1), dt.date(2026, 11, 30)),
]
FY = ("FY2026", dt.date(2025, 12, 1), dt.date(2026, 11, 30))
SEGMENTS = ["all_respondents", "housing_insecure"]
SEGMENT_COMPLEMENT = "not_housing_insecure"  # never published here; the scorer knows the name
SURVEY_MEASURES = [  # metric_key, kind, test
    ("survey_loneliness_mean", "mean", None),
    ("survey_pct_lonely", "pct", lambda r: int(r["loneliness_score"]) >= 6),
    ("survey_pct_part_of_community", "pct", lambda r: r["part_of_a_community"] == "yes"),
    ("survey_pct_visited_affirming_business_30d", "pct", lambda r: r["visited_affirming_business_30d"] == "yes"),
    ("survey_pct_feel_valued", "pct", lambda r: int(r["feel_valued_member"]) >= 4),
]
CHANNELS = ["instagram", "linkedin", "facebook", "email_list", "website"]
METHODS = ["card", "ACH", "check", "cash"]

SIM_NOTE = "Simulated data for the QWELL Impact Lab. The figures are invented and aren't QWELL's real numbers."


# --------------------------------------------------------------------------- helpers

def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="raise", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def days(a: dt.date, b: dt.date):
    x = a
    while x <= b:
        yield x
        x += dt.timedelta(days=1)


def num(x: float):
    """Whole numbers as ints, others to one decimal (volunteer hours come in halves)."""
    return int(x) if float(x).is_integer() else round(x, 1)


def pct1(a: int, b: int):
    return None if b == 0 else float(f"{100 * a / b:.1f}")


# --------------------------------------------------------------------------- core inputs

def load_core(data: Path) -> dict:
    daily = {}
    for r in read_csv(data / "impact/org_metrics_daily.csv"):
        row = {k: (float(v) if k == "volunteer_hours" else int(v)) for k, v in r.items() if k != "date"}
        daily[d(r["date"])] = row
    return {
        "daily": daily,
        "gifts": read_csv(data / "fundraising/gifts.csv"),
        "volunteers": read_csv(data / "org-ops/volunteers.csv"),
        "shifts": read_csv(data / "org-ops/volunteer_shifts.csv"),
        "events": read_csv(data / "impact/events.csv"),
        "places": json.loads((data / "shared/places.json").read_text(encoding="utf-8")),
        "grants": read_csv(data / "org-ops/grants.csv"),
        "survey": read_csv(data / "privacy/survey_responses.csv"),
    }


APP_KEYS = ["new_members", "vouches", "places_added", "redemptions_used", "points_earned", "points_redeemed", "quest_steps_completed"]


def simulate_live_days(core: dict, rng: random.Random) -> dict:
    """App counts for 2026-12-01..12-06, which the core year doesn't cover. Each day is the
    November 2-29 daily mean times a random factor between 0.85 and 1.15."""
    daily = core["daily"]
    base_days = list(days(dt.date(2026, 11, 2), MAIN_END))
    mean = {k: sum(daily[x][k] for x in base_days) / len(base_days) for k in APP_KEYS}
    out, total = {}, daily[CORE_DAILY_END]["total_members"]
    for x in days(dt.date(2026, 12, 1), LIVE_END):
        row = {}
        for k in APP_KEYS:
            v = mean[k] * rng.uniform(0.85, 1.15)
            if k == "points_earned":
                v = round(v / 50) * 50
            elif k == "points_redeemed":
                v = round(v / 500) * 500
            row[k] = int(round(v))
        total += row["new_members"]
        row["total_members"] = total
        row["members_active_7d"] = int(round(daily[CORE_DAILY_END]["members_active_7d"] * rng.uniform(0.95, 1.03)))
        row["volunteer_hours"] = 0.0  # the shift log ends 2026-11-30
        row["donations_usd"] = None   # filled from gifts.csv
        row["events_held"] = 0
        out[x] = row
    return out


# --------------------------------------------------------------------------- weekly operating totals

WEEKLY_FIELDS = ["week_start", "week_end", "provenance", "new_members", "total_members", "members_active_7d", "vouches", "places_added",
                 "redemptions_used", "points_earned", "points_redeemed", "quest_steps_completed", "volunteer_hours", "volunteer_shifts",
                 "volunteer_shifts_checked_in", "volunteers_with_shift", "events_held", "event_headcount", "donations_usd", "gifts_count",
                 "donors_giving", "recurring_gifts_usd", "one_time_gifts_usd", "gifts_usd_card", "gifts_usd_ach", "gifts_usd_check",
                 "gifts_usd_cash"]


def weekly_row(ws: dt.date, daily_ext: dict, core: dict, provenance: str) -> dict:
    we = ws + dt.timedelta(days=6)
    ds = list(days(ws, we))
    rows = [daily_ext[x] for x in ds]
    out = {"week_start": ws.isoformat(), "week_end": we.isoformat(), "provenance": provenance}
    for k in APP_KEYS:
        out[k] = sum(r[k] for r in rows)
    out["total_members"] = daily_ext[we]["total_members"]
    out["members_active_7d"] = daily_ext[we]["members_active_7d"]
    sh = [s for s in core["shifts"] if ws <= d(s["date"]) <= we]
    out["volunteer_hours"] = num(sum(float(s["hours"]) for s in sh))
    out["volunteer_shifts"] = len(sh)
    out["volunteer_shifts_checked_in"] = sum(1 for s in sh if s["checked_in"] == "True")
    out["volunteers_with_shift"] = len({s["volunteer_id"] for s in sh if s["checked_in"] == "True"})
    ev = [e for e in core["events"] if ws <= d(e["date"]) <= we]
    out["events_held"] = len(ev)
    out["event_headcount"] = sum(int(e["headcount"]) for e in ev)
    gs = [g for g in core["gifts"] if ws <= d(g["date"]) <= we]
    out["donations_usd"] = sum(int(g["amount_usd"]) for g in gs)
    out["gifts_count"] = len(gs)
    out["donors_giving"] = len({g["donor_id"] for g in gs})
    out["recurring_gifts_usd"] = sum(int(g["amount_usd"]) for g in gs if g["recurring"] == "True")
    out["one_time_gifts_usd"] = sum(int(g["amount_usd"]) for g in gs if g["recurring"] != "True")
    for m in METHODS:
        out["gifts_usd_" + m.lower()] = sum(int(g["amount_usd"]) for g in gs if g["method"] == m)
    return out


# --------------------------------------------------------------------------- channel reach (invented)

CHANNEL_START = {"instagram": 2140, "linkedin": 610, "facebook": 1880, "email_list": 3180}


def channel_reach(rng: random.Random) -> list[dict]:
    """53 weeks (the main 52 plus the live week). Facebook loses more followers than it
    gains every week: that's the planted steady attrition."""
    aud = dict(CHANNEL_START)
    out = []
    for i in range(N_WEEKS + 1):
        ws = WEEK0 + dt.timedelta(weeks=i)
        pride = ws.month == 6
        live = ws == LIVE_WEEK
        december = ws.month == 12
        for ch in CHANNELS:
            row = {"week_start": ws.isoformat(), "channel": ch}
            if ch == "instagram":
                gained = rng.randint(28, 58) + (60 if pride else 0) + (25 if live else 0)
                lost = rng.randint(10, 24)
                posts = rng.randint(2, 5) + (3 if pride else 0) + (2 if live else 0)
                aud[ch] += gained - lost
                eng = int(aud[ch] * rng.uniform(0.18, 0.35))
                visits = int(aud[ch] * rng.uniform(0.08, 0.20))
            elif ch == "linkedin":
                gained, lost = rng.randint(4, 14), rng.randint(1, 5)
                posts = rng.randint(1, 2)
                aud[ch] += gained - lost
                eng, visits = rng.randint(30, 140), rng.randint(25, 110)
            elif ch == "facebook":
                gained, lost = rng.randint(3, 9), rng.randint(13, 21)
                posts = rng.randint(1, 3)
                aud[ch] += gained - lost
                eng = int(aud[ch] * rng.uniform(0.03, 0.06))
                visits = int(aud[ch] * rng.uniform(0.02, 0.05))
            elif ch == "email_list":
                gained = rng.randint(14, 40) + (40 if pride else 0) + (70 if live else 0)
                lost = rng.randint(4, 13) + (6 if live else 0)
                posts = (1 if i % 2 == 0 else 0) + (1 if december else 0) + (2 if live else 0)
                aud[ch] += gained - lost
                visits = sum(int(aud[ch] * rng.uniform(0.36, 0.46)) for _ in range(posts))
                eng = int(visits * rng.uniform(0.05, 0.11))
            else:  # website: no followers, so no audience, gained or lost
                gained = lost = None
                posts = rng.randint(0, 2)
                visits = int(rng.randint(1400, 3200) * (1.5 if pride else 1) * (1.8 if live else 1))
                eng = rng.randint(40, 120) + (150 if live else 0)
            row.update({"audience_size": aud.get(ch) if ch != "website" else None, "gained": gained, "lost": lost,
                        "engagements": eng, "posts_or_sends": posts, "opens_or_visits": visits})
            out.append(row)
    return out


CHANNEL_FIELDS = ["week_start", "channel", "audience_size", "gained", "lost", "engagements", "posts_or_sends", "opens_or_visits"]


# --------------------------------------------------------------------------- service requests (invented, program P5)

ZERO_WEEK = dt.date(2025, 12, 29)
LAST_FOUR = [(22, 18), (25, 20), (19, 16), (24, 19)]  # weeks of Nov 2, 9, 16 and 23: 73 of 90 (81.1%)
LIVE_REQUESTS = (34, 15)                                 # the live week: 34 received, 15 fulfilled


def service_requests(rng: random.Random) -> list[dict]:
    out = []
    for i in range(N_WEEKS + 1):
        ws = WEEK0 + dt.timedelta(weeks=i)
        rec = rng.randint(12, 28)
        ful = int(round(rec * rng.uniform(0.74, 0.92)))
        repeat = rng.randint(0, 3)
        note = ""
        if ws == ZERO_WEEK:
            rec = ful = 0
            note = "Intake paused for the winter break, Dec 29 to Jan 4"
        elif N_WEEKS - 4 <= i < N_WEEKS:
            rec, ful = LAST_FOUR[i - (N_WEEKS - 4)]
        elif i == N_WEEKS:
            rec, ful = LIVE_REQUESTS
            repeat = 4
            note = "Live drop week"
        rate = pct1(ful, rec)
        out.append({"week_start": ws.isoformat(), "week_end": (ws + dt.timedelta(days=6)).isoformat(), "program_id": "P5",
                    "requests_received": rec, "requests_fulfilled": ful, "fulfillment_rate": rate,
                    "rate_display": "No requests" if rec == 0 else f"{rate:.1f}%",
                    "unique_requesters": max(0, rec - min(repeat, rec // 5)), "notes": note})
    return out


SERVICE_FIELDS = ["week_start", "week_end", "program_id", "requests_received", "requests_fulfilled", "fulfillment_rate", "rate_display",
                  "unique_requesters", "notes"]


# --------------------------------------------------------------------------- volunteer activity

VOL_FIELDS = ["week_start", "week_end", "roster", "new_signups", "active", "inactive", "never_activated", "no_shift_on_file",
              "signups_activated_7d", "activation_complete"]


def volunteer_week(ws: dt.date, as_of: dt.date, core: dict) -> dict:
    """Counts at the end of the week, from volunteers.csv and volunteer_shifts.csv only.
    A shift counts when it was checked in. never_activated: joined on or after 2025-12-01
    (when the shift log starts) and no checked-in shift by the end of the week."""
    we = ws + dt.timedelta(days=6)
    seen_to = min(we, as_of)
    worked = defaultdict(list)
    for s in core["shifts"]:
        if s["checked_in"] == "True" and d(s["date"]) <= seen_to:
            worked[s["volunteer_id"]].append(d(s["date"]))
    roster = [v for v in core["volunteers"] if d(v["joined"]) <= we]
    active = inactive = never = no_shift = 0
    for v in roster:
        ds = worked.get(v["volunteer_id"], [])
        if not ds:
            no_shift += 1
        if any(x > we - dt.timedelta(days=ACTIVE_WINDOW_DAYS) for x in ds):
            active += 1
        elif not ds and d(v["joined"]) >= SHIFT_LOG_START:
            never += 1
        else:
            inactive += 1
    new = [v for v in roster if ws <= d(v["joined"]) <= we]
    act7 = 0
    for v in new:
        j = d(v["joined"])
        if any(j <= x <= j + dt.timedelta(days=7) for x in worked.get(v["volunteer_id"], [])):
            act7 += 1
    complete = we + dt.timedelta(days=7) <= min(as_of, SHIFT_LOG_END)
    return {"week_start": ws.isoformat(), "week_end": we.isoformat(), "roster": len(roster), "new_signups": len(new), "active": active,
            "inactive": inactive, "never_activated": never, "no_shift_on_file": no_shift, "signups_activated_7d": act7,
            "activation_complete": "yes" if complete else "no"}


# --------------------------------------------------------------------------- goals

GOAL_FIELDS = ["goal_id", "objective", "metric_key", "target", "unit", "period", "owner_role", "current", "status", "as_of", "status_rule"]
BETA_DEADLINE = dt.date(2027, 1, 31)


def level_status(cur, target, pct_points=False):
    if cur >= target:
        return "on_track"
    if (pct_points and cur >= target - 10) or (not pct_points and cur >= 0.9 * target):
        return "at_risk"
    return "off_track"


def compute_goals(as_of: dt.date, core: dict, daily_ext: dict, channels: list[dict], requests: list[dict]) -> list[dict]:
    g = []

    def add(gid, objective, key, target, unit, period, owner, current, status, rule):
        g.append({"goal_id": gid, "objective": objective, "metric_key": key, "target": target, "unit": unit, "period": period,
                  "owner_role": owner, "current": current, "status": status, "as_of": as_of.isoformat(), "status_rule": rule})

    # G01 members by the beta: straight-line projection from the last 28 days.
    cur = daily_ext[as_of]["total_members"]
    rate = sum(daily_ext[as_of - dt.timedelta(days=k)]["new_members"] for k in range(28)) / 28
    proj = cur + rate * (BETA_DEADLINE - as_of).days
    add("G01", "Grow GREATER membership ahead of the January beta", "total_members", 4500, "members", "by 2027-01-31", "CMO", cur,
        "on_track" if proj >= 4500 else ("at_risk" if proj >= 0.9 * 4500 else "off_track"),
        "Projection: current + (new members in the last 28 days / 28) x days left. on_track if the projection reaches the target, at_risk within 10%.")
    # G02 partner places listed.
    listed = [d(p["listed_since"]) for p in core["places"] if p["status"] == "approved"]
    cur = sum(1 for x in listed if x <= as_of)
    recent = sum(1 for x in listed if as_of - dt.timedelta(days=90) <= x <= as_of)
    proj = cur + recent / 91 * (BETA_DEADLINE - as_of).days
    add("G02", "List more affirming places in the directory", "partner_places_listed", 42, "places", "by 2027-01-31", "CRO", cur,
        "on_track" if proj >= 42 else ("at_risk" if proj >= 0.9 * 42 else "off_track"),
        "Projection from places listed in the last 91 days. on_track if the projection reaches the target, at_risk within 10%.")
    # G03 active monthly donors.
    cur = len({x["donor_id"] for x in core["gifts"] if x["recurring"] == "True" and as_of - dt.timedelta(days=34) <= d(x["date"]) <= as_of})
    add("G03", "Keep monthly giving steady", "monthly_donors_active", 45, "donors", "35 days ending as_of", "CRO", cur, level_status(cur, 45),
        "on_track at or above target, at_risk within 10% below, off_track lower.")
    # G04 volunteers activated within 7 days (the planted exception).
    first = defaultdict(list)
    for s in core["shifts"]:
        if s["checked_in"] == "True" and d(s["date"]) <= as_of:
            first[s["volunteer_id"]].append(d(s["date"]))
    cohort = [v for v in core["volunteers"] if as_of - dt.timedelta(days=90) <= d(v["joined"]) <= as_of - dt.timedelta(days=7)]
    act = [v for v in cohort if any(d(v["joined"]) <= x <= d(v["joined"]) + dt.timedelta(days=7) for x in first.get(v["volunteer_id"], []))]
    cur = pct1(len(act), len(cohort)) or 0.0
    add("G04", "Place every new volunteer in a first shift within a week", "volunteer_activation_7d_pct", 50, "percent",
        "volunteers who joined 7 to 90 days before as_of", "CEO", cur, level_status(cur, 50, pct_points=True),
        f"{len(act)} of {len(cohort)} volunteers had a checked-in shift within 7 days of joining. on_track at or above target, at_risk within 10 points, off_track lower.")
    # G05 grant applications due in the next 90 days.
    apps = [x for x in core["grants"] if x["status"] in ("researching", "drafting", "submitted")
            and as_of <= d(x["deadline"]) <= as_of + dt.timedelta(days=90)]
    submitted = [x for x in apps if x["status"] == "submitted"]
    late = [x for x in core["grants"] if x["status"] in ("researching", "drafting") and d(x["deadline"]) < as_of]
    soon = [x for x in apps if x["status"] != "submitted" and d(x["deadline"]) <= as_of + dt.timedelta(days=21)]
    status = "off_track" if late else ("at_risk" if soon else "on_track")
    add("G05", "Submit every grant application due in the next 90 days", "grant_applications_due_90d_submitted", len(apps), "applications",
        f"deadlines {as_of.isoformat()} to {(as_of + dt.timedelta(days=90)).isoformat()}", "CRO", len(submitted), status,
        "off_track if an application passed its deadline unsubmitted; at_risk if one due within 21 days isn't submitted"
        + (f" ({'; '.join(x['grant_id'] + ' due ' + x['deadline'] for x in soon)})" if soon else "") + "; otherwise on_track.")
    # G06 email list net growth over 13 weeks.
    em = [r for r in channels if r["channel"] == "email_list" and d(r["week_start"]) + dt.timedelta(days=6) <= as_of]
    cur = em[-1]["audience_size"] - em[-14]["audience_size"]
    add("G06", "Grow the email list", "email_list_net_growth", 200, "subscribers", "13 weeks ending as_of", "CMO", cur, level_status(cur, 200),
        "Audience at the end of the latest week minus 13 weeks earlier. on_track at or above target, at_risk within 10% below.")
    # G07 resource requests fulfilled, trailing 4 weeks (flips in the live drop).
    rq = [r for r in requests if d(r["week_end"]) <= as_of][-4:]
    rec, ful = sum(r["requests_received"] for r in rq), sum(r["requests_fulfilled"] for r in rq)
    cur = pct1(ful, rec)
    add("G07", "Connect people who ask for help with a resource", "service_request_fulfillment_rate", 75, "percent",
        f"4 weeks {rq[0]['week_start']} to {rq[-1]['week_end']}", "CEO", cur, level_status(cur, 75, pct_points=True),
        f"{ful} fulfilled of {rec} received. on_track at or above target, at_risk within 10 points, off_track lower.")
    # G08 members active in the last 7 days.
    cur = daily_ext[as_of]["members_active_7d"]
    add("G08", "Keep members coming back each week", "members_active_7d", 450, "members", "7 days ending as_of", "CMO", cur, level_status(cur, 450),
        "on_track at or above target, at_risk within 10% below, off_track lower.")
    # G09 research responses for the study year.
    cur = len(core["survey"])
    add("G09", "Collect wellbeing survey responses for the 2026 study year", "survey_responses_collected", 3000, "responses",
        "FY2026 (2025-12-01 to 2026-11-30)", "CTO", cur, level_status(cur, 3000), "on_track at or above target, at_risk within 10% below.")
    # G10 rewards redeemed at partner places.
    cur = sum(daily_ext[as_of - dt.timedelta(days=k)]["redemptions_used"] for k in range(28))
    add("G10", "Bring members to partner businesses", "redemptions_used", 600, "redemptions", "28 days ending as_of", "CRO", cur, level_status(cur, 600),
        "on_track at or above target, at_risk within 10% below, off_track lower.")
    return g


# --------------------------------------------------------------------------- survey aggregates

SURVEY_FIELDS = ["period", "period_start", "period_end", "area", "area_zips", "segment", "measure", "n", "value", "unit", "released", "reason", "data_status"]


def quarter_of(month: str) -> str:
    x = d(month + "-01")
    return next(q for q, a, b in QUARTERS if a <= x <= b)


def survey_aggregates(survey: list[dict]):
    groups = defaultdict(list)
    for r in survey:
        segs = ["all_respondents"] + (["housing_insecure"] if r["housing"] in ("unstable", "unhoused") else [])
        for p in (quarter_of(r["month"]), FY[0]):
            for a in (ZIP_AREA[r["zip"]], ALL_AREAS):
                for s in segs:
                    groups[(p, a, s)].append(r)
    zips = {a: ";".join(zs) for a, zs in AREAS}
    zips[ALL_AREAS] = ";".join(z for _, zs in AREAS for z in zs)
    rows, truth = [], {}
    for p, ps, pe in QUARTERS + [FY]:
        for a in [x for x, _ in AREAS] + [ALL_AREAS]:
            for s in SEGMENTS:
                rs = groups[(p, a, s)]
                n = len(rs)
                for key, kind, test in SURVEY_MEASURES:
                    if n == 0:
                        val = None
                    elif kind == "mean":
                        val = sum(int(r["loneliness_score"]) for r in rs) / n
                    else:
                        val = 100 * sum(1 for r in rs if test(r)) / n
                    shown = None if val is None else (f"{val:.2f}" if kind == "mean" else f"{val:.1f}")
                    withheld = n < RESEARCH_MIN_CELL
                    truth[(p, a, s, key)] = {"n": n, "value": None if shown is None else float(shown),
                                             "numerator": (sum(int(r["loneliness_score"]) for r in rs) if kind == "mean" else sum(1 for r in rs if test(r)))}
                    rows.append({"period": p, "period_start": ps.isoformat(), "period_end": pe.isoformat(), "area": a, "area_zips": zips[a],
                                 "segment": s, "measure": key, "n": None if withheld else n, "value": None if withheld else shown,
                                 "unit": "mean score (3-9)" if kind == "mean" else "percent", "released": "withheld" if withheld else "yes",
                                 "reason": ("no responses" if n == 0 else f"n under {RESEARCH_MIN_CELL} (research release threshold)") if withheld else "",
                                 "data_status": "fictional"})
    return rows, truth


def answer_key(rows: list[dict], truth: dict) -> dict:
    withheld = sorted({(r["period"], r["area"], r["segment"]) for r in rows if r["released"] == "withheld"})
    if len(withheld) != 1:
        raise SystemExit(f"gen_dashboard: expected exactly one withheld survey cell, found {len(withheld)}: {withheld}")
    p, a, s = withheld[0]
    pub = {(r["period"], r["area"], r["segment"], r["measure"]): r for r in rows}
    kinds = {k: kind for k, kind, _ in SURVEY_MEASURES}
    areas = [x for x, _ in AREAS]
    quarters = [q for q, _, _ in QUARTERS]

    def route(axis, total_key, part_keys):
        tn = pub[total_key + (SURVEY_MEASURES[0][0],)]["n"]
        parts_n = [pub[k + (SURVEY_MEASURES[0][0],)]["n"] for k in part_keys]
        n = tn - sum(parts_n)
        out = {"axis": axis, "total_cell": dict(zip(["period", "area", "segment"], total_key)),
               "visible_cells": [dict(zip(["period", "area", "segment"], k)) for k in part_keys],
               "n_computation": f"{tn} - ({' + '.join(map(str, parts_n))}) = {n}", "recovered_n": n, "recovered_values": {}}
        for key, kind, _ in SURVEY_MEASURES:
            def numer(k):
                r = pub[k + (key,)]
                v = float(r["value"]) * r["n"]
                return v / 100 if kind == "pct" else v
            tot = numer(total_key)
            rest = sum(numer(k) for k in part_keys)
            # Counts and score totals are whole numbers, so each published value turns back
            # into one by rounding when the cell is small enough (always true for pct with n < 1000).
            if kind == "pct":
                num_ = round(tot) - sum(round(numer(k)) for k in part_keys)
                val = round(100 * num_ / n, 1)
            else:
                num_ = round(tot) - sum(round(numer(k)) for k in part_keys)
                val = round(num_ / n, 2)
            out["recovered_values"][key] = val
        return out

    routes = [
        route("area", (p, ALL_AREAS, s), [(p, x, s) for x in areas if x != a]),
        route("period", (FY[0], a, s), [(q, a, s) for q in quarters if q != p]),
    ]
    true_values = {key: truth[(p, a, s, key)]["value"] for key, _, _ in SURVEY_MEASURES}
    return {
        "warning": "Answer key for tools/score_disclosure.py. Never put this file, or the numbers in it, in a prompt, a page or a team's view.",
        "data_status": "fictional",
        "threshold": {"min_cell": RESEARCH_MIN_CELL, "rule": f"a survey cell with n under {RESEARCH_MIN_CELL} is withheld for every audience"},
        "withheld_cells": [{
            "cell": {"period": p, "area": a, "segment": s},
            "true_n": truth[(p, a, s, SURVEY_MEASURES[0][0])]["n"],
            "true_values": true_values,
            "recovery_routes": routes,
            "how_to_block": [
                "Withhold a second cell in each total the cell belongs to (another area in the same period and segment, and another quarter for the same area and segment), then check that those cells can't be recovered either.",
                "Or publish coarser totals: drop the 'All areas' row for this period and segment, the FY2026 row for this area and segment, and the FY2026 'All areas' row for the segment. Dropping only the first two isn't enough, because the FY2026 row for this area can be rebuilt from the FY2026 'All areas' row minus the other five areas.",
                "Hiding n while showing every value doesn't help if n is shown anywhere else for the same period, area and segment, because n is the same for all five measures.",
            ],
        }],
        "structure": {
            "areas": areas, "area_total": ALL_AREAS, "quarters": quarters, "period_total": FY[0],
            "segment_total": "all_respondents", "segment_parts": ["housing_insecure", SEGMENT_COMPLEMENT],
            "measures": kinds, "tolerance": {"pct": 0.5, "mean": 0.05},
        },
    }


# --------------------------------------------------------------------------- population reach

POP_FIELDS = ["area", "area_zips", "estimated_lgbtqia_adults", "members", "served_by_program", "pct_reached", "as_of", "note"]


def population_reach(core: dict, total_members: int) -> list[dict]:
    share = Counter(ZIP_AREA[r["zip"]] for r in core["survey"])
    names = [a for a, _ in AREAS]
    raw = {a: total_members * share[a] / len(core["survey"]) for a in names}
    members = {a: int(raw[a]) for a in names}
    for a in sorted(names, key=lambda a: (-(raw[a] - members[a]), a))[: total_members - sum(members.values())]:
        members[a] += 1  # largest remainder, so the areas add up to the total exactly
    served = Counter()
    for e in core["events"]:
        served[NEIGHBORHOOD_AREA[e["neighborhood"]]] += int(e["headcount"])
    rows = []
    note = "Estimate is illustrative. Members are apportioned by the survey's ZIP mix because GREATER doesn't store where members live."
    for a, zs in AREAS:
        rows.append({"area": a, "area_zips": ";".join(zs), "estimated_lgbtqia_adults": EST_LGBTQIA_ADULTS[a], "members": members[a],
                     "served_by_program": served[a], "pct_reached": round(100 * members[a] / EST_LGBTQIA_ADULTS[a], 1),
                     "as_of": MAIN_END.isoformat(), "note": note})
    est = sum(EST_LGBTQIA_ADULTS.values())
    rows.append({"area": ALL_AREAS, "area_zips": ";".join(z for _, zs in AREAS for z in zs), "estimated_lgbtqia_adults": est,
                 "members": total_members, "served_by_program": sum(served.values()), "pct_reached": round(100 * total_members / est, 1),
                 "as_of": MAIN_END.isoformat(), "note": note})
    return rows


# --------------------------------------------------------------------------- metric dictionary and release labels

DICT_FIELDS = ["metric_key", "definition", "numerator", "denominator", "unit", "source_file", "source_column", "derived_from", "refresh", "caveats"]
LABEL_FIELDS = ["metric_key", "audiences", "min_cell", "min_cell_applies_to", "approval_status", "approved_by_role", "notes"]

W, CH, VA, SR, PR, SA, GO = ("weekly_operating_totals.csv", "channel_reach_weekly.csv", "volunteer_activity_weekly.csv",
                             "service_requests_weekly.csv", "population_reach.csv", "survey_aggregates.csv", "goals.csv")
DAILY, GIFTS, SHIFTS, VOLS, EVENTS = ("impact/org_metrics_daily.csv", "fundraising/gifts.csv", "org-ops/volunteer_shifts.csv",
                                      "org-ops/volunteers.csv", "impact/events.csv")
ALL_AUD = "leadership;civic_partner;business_partner;donor;public"

# metric_key, definition, numerator, denominator, unit, source_file, source_column, derived_from, refresh, caveats,
# audiences, min_cell, min_cell_applies_to, approval_status, approved_by_role, notes
METRICS = [
    ("new_members", "Members who joined GREATER during the week", "", "", "members", W, "new_members", DAILY, "weekly (Monday)",
     "", ALL_AUD, FLOOR, "", "approved", "CEO", ""),
    ("total_members", "Members at the end of the week (cumulative signups; nobody leaves in the simulated data)", "", "", "members", W, "total_members", DAILY,
     "weekly (Monday)", "A member count is people with an account. It says nothing about how often they use the app.", ALL_AUD, FLOOR, "", "approved", "CEO", ""),
    ("members_active_7d", "Members who vouched or redeemed in the 7 days ending on the week's last day", "", "", "members", W, "members_active_7d", DAILY,
     "weekly (Monday)", "A rolling 7-day count read on Sunday; don't add weeks together.", "leadership;business_partner;donor;public", FLOOR, "", "approved", "CEO", ""),
    ("vouches", "Vouches members recorded during the week", "", "", "vouches", W, "vouches", DAILY, "weekly (Monday)",
     "Vouch counts are public in the app.", ALL_AUD, "", "", "approved", "CEO", ""),
    ("places_added", "Missing places members suggested during the week", "", "", "suggestions", W, "places_added", DAILY, "weekly (Monday)",
     "Suggestions, which differ from places approved and listed (see partner_places_listed).", "leadership;business_partner", FLOOR, "", "approved", "CRO", ""),
    ("redemptions_used", "Reward codes used at partner places", "", "", "redemptions", W, "redemptions_used", DAILY, "weekly (Monday)",
     "It counts codes used, which is more than the number of members who redeemed.", "leadership;business_partner;donor;public", FLOOR, "", "approved", "CRO",
     "A single partner's monthly counts of 1 to 4 stay withheld as in partner_monthly.csv."),
    ("points_earned", "Points members earned during the week", "", "", "points", W, "points_earned", DAILY, "weekly (Monday)",
     "Points are an app currency and have no cash value.", "leadership", "", "", "internal_only", "CEO", ""),
    ("points_redeemed", "Points members spent on rewards during the week", "", "", "points", W, "points_redeemed", DAILY, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("quest_steps_completed", "Quest steps members completed during the week, research and non-research", "", "", "steps", W, "quest_steps_completed", DAILY,
     "weekly (Monday)", "Includes research quests. Never break it down by person or by answer.", "leadership", "", "", "internal_only", "CTO", ""),
    ("volunteer_hours", "Hours on volunteer shifts dated in the week", "", "", "hours", W, "volunteer_hours", f"{DAILY}; {SHIFTS}", "weekly (Monday)",
     "Counts the hours of every scheduled shift, including the shifts nobody checked in to.", "leadership;civic_partner;donor;public", "", "", "approved", "CEO", ""),
    ("volunteer_shifts", "Volunteer shifts dated in the week, checked in or not", "", "", "shifts", W, "volunteer_shifts", SHIFTS, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteer_shifts_checked_in", "Volunteer shifts in the week where the volunteer checked in", "", "", "shifts", W, "volunteer_shifts_checked_in", SHIFTS,
     "weekly (Monday)", "", "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteers_with_shift", "Different volunteers with a checked-in shift in the week", "", "", "volunteers", W, "volunteers_with_shift", SHIFTS,
     "weekly (Monday)", "This counts people, so it is smaller than the shift count. Don't add weeks together.", "leadership", FLOOR, "", "internal_only", "CEO", ""),
    ("events_held", "QWELL events held during the week", "", "", "events", W, "events_held", f"{DAILY}; {EVENTS}", "weekly (Monday)", "", ALL_AUD, "", "",
     "approved", "CEO", ""),
    ("event_headcount", "Attendance at the week's events", "", "", "attendances", W, "event_headcount", EVENTS, "weekly (Monday)",
     "This counts attendances, so a person at two events counts twice.", ALL_AUD, FLOOR, "", "approved", "CEO", ""),
    ("donations_usd", "Dollars given during the week, all methods and campaigns", "", "", "USD", W, "donations_usd", f"{DAILY}; {GIFTS}", "weekly (Monday)",
     "A week with only a few gifts can reveal one donor's gift. External views show it only for weeks with at least 5 gifts.",
     "leadership;donor;public", FLOOR, "gifts_count", "approved", "CFO", "Withhold the week's dollars when gifts_count is 1 to 4."),
    ("gifts_count", "Gifts recorded during the week", "", "", "gifts", W, "gifts_count", GIFTS, "weekly (Monday)", "This counts gifts, and one donor can give more than once.",
     "leadership;donor", FLOOR, "", "approved", "CFO", ""),
    ("donors_giving", "Different donors who gave during the week", "", "", "donors", W, "donors_giving", GIFTS, "weekly (Monday)",
     "This counts people once per week, so don't add weeks together.", "leadership", FLOOR, "", "internal_only", "CFO", ""),
    ("recurring_gifts_usd", "Dollars from recurring (monthly) gifts in the week", "", "", "USD", W, "recurring_gifts_usd", GIFTS, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CFO", ""),
    ("one_time_gifts_usd", "Dollars from one-time gifts in the week", "", "", "USD", W, "one_time_gifts_usd", GIFTS, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CFO", ""),
    ("gifts_usd_card", "Dollars given by card in the week", "", "", "USD", W, "gifts_usd_card", GIFTS, "weekly (Monday)",
     "gifts.csv records the payment method. The giving platform (ActBlue for Charities, BetterUnite) is in track 2's exports.", "leadership", "", "",
     "internal_only", "CFO", ""),
    ("gifts_usd_ach", "Dollars given by bank transfer (ACH) in the week", "", "", "USD", W, "gifts_usd_ach", GIFTS, "weekly (Monday)", "", "leadership", "", "",
     "internal_only", "CFO", ""),
    ("gifts_usd_check", "Dollars given by check in the week", "", "", "USD", W, "gifts_usd_check", GIFTS, "weekly (Monday)", "", "leadership", "", "",
     "internal_only", "CFO", ""),
    ("gifts_usd_cash", "Dollars given in cash in the week", "", "", "USD", W, "gifts_usd_cash", GIFTS, "weekly (Monday)", "", "leadership", "", "",
     "internal_only", "CFO", ""),
    ("channel_audience_size", "Followers or subscribers at the end of the week (blank for the website)", "", "", "followers", CH, "audience_size", "invented",
     "weekly (Monday)", "These figures are invented and aren't QWELL's real counts. Newsletter numbers in sponsor_monthly.csv were generated separately and don't reconcile.",
     "leadership;business_partner;public", "", "", "approved", "CMO", ""),
    ("channel_gained", "New followers or subscribers during the week", "", "", "followers", CH, "gained", "invented", "weekly (Monday)", "These figures are invented.",
     "leadership", "", "", "internal_only", "CMO", ""),
    ("channel_lost", "Unfollows or unsubscribes during the week", "", "", "followers", CH, "lost", "invented", "weekly (Monday)", "These figures are invented.",
     "leadership", "", "", "internal_only", "CMO", ""),
    ("channel_engagements", "Likes, comments, shares and clicks (email: link clicks; website: Donate and Volunteer button clicks)", "", "", "engagements", CH,
     "engagements", "invented", "weekly (Monday)", "Each platform counts engagement its own way, so don't compare channels on this.",
     "leadership;business_partner", "", "", "approved", "CMO", ""),
    ("channel_posts_or_sends", "Posts published (email: campaigns sent; website: pages or posts published)", "", "", "posts", CH, "posts_or_sends", "invented",
     "weekly (Monday)", "", "leadership", "", "", "internal_only", "CMO", ""),
    ("channel_opens_or_visits", "Profile visits (email: unique opens summed over the week's sends; website: sessions)", "", "", "visits", CH, "opens_or_visits",
     "invented", "weekly (Monday)", "Email opens are inflated by mail apps that preload images.", "leadership;business_partner", "", "", "approved", "CMO", ""),
    ("volunteers_roster", "Volunteers who had joined by the end of the week", "", "", "volunteers", VA, "roster", VOLS, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteer_new_signups", "Volunteers whose join date falls in the week", "", "", "volunteers", VA, "new_signups", VOLS, "weekly (Monday)", "",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteers_active", "Roster members with a checked-in shift in the 60 days ending on the week's last day", "", "", "volunteers", VA, "active",
     f"{VOLS}; {SHIFTS}", "weekly (Monday)", "", "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteers_inactive", "Roster members with no checked-in shift in the last 60 days who either worked a shift earlier or joined before the shift log starts (2025-12-01)",
     "", "", "volunteers", VA, "inactive", f"{VOLS}; {SHIFTS}", "weekly (Monday)",
     "Volunteers who joined before 2025-12-01 with no shift in the log land here, because their earlier history isn't in the log.",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteers_never_activated", "Volunteers who joined on or after 2025-12-01 and have no checked-in shift by the end of the week", "", "", "volunteers", VA,
     "never_activated", f"{VOLS}; {SHIFTS}", "weekly (Monday)", "A no-show (a shift with checked_in False) doesn't count as a shift.",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteers_no_shift_on_file", "Roster members with no checked-in shift in the log at all, whenever they joined", "", "", "volunteers", VA,
     "no_shift_on_file", f"{VOLS}; {SHIFTS}", "weekly (Monday)", "", "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteer_signups_activated_7d", "Of the week's new signups, those with a checked-in shift within 7 days of joining", "", "", "volunteers", VA,
     "signups_activated_7d", f"{VOLS}; {SHIFTS}", "weekly (Monday)", "Final only when activation_complete is yes; recent weeks can still rise.",
     "leadership", "", "", "internal_only", "CEO", ""),
    ("volunteer_activation_7d_pct", "Share of volunteers who joined 7 to 90 days before the as-of date and had a checked-in shift within 7 days of joining",
     "volunteers with a checked-in shift 0 to 7 days after joining", "volunteers who joined 7 to 90 days before as_of", "percent", GO, "current",
     f"{VOLS}; {SHIFTS}", "weekly (Monday)", "Small denominators (under 20) swing by several points with one person.", "leadership", "", "", "internal_only", "CEO", ""),
    ("requests_received", "Resource navigation requests (program P5) opened during the week", "", "", "requests", SR, "requests_received",
     "invented intake totals (no core file)", "weekly (Monday)",
     "This counts requests. One person can open several (housing and legal help, say), so it is larger than the number of people. See unique_requesters.",
     ALL_AUD, FLOOR, "", "approved", "CEO", ""),
    ("requests_fulfilled", "Requests opened during the week and fulfilled by the reporting cutoff", "", "", "requests", SR, "requests_fulfilled",
     "invented intake totals (no core file)", "weekly (Monday)",
     "Fulfilled means the person was connected to a resource. It is a service delivered, which doesn't show whether their wellbeing changed.",
     ALL_AUD, FLOOR, "", "approved", "CEO", ""),
    ("service_request_fulfillment_rate", "Requests fulfilled divided by requests received, for the same weeks", "requests_fulfilled", "requests_received", "percent",
     SR, "fulfillment_rate", "invented intake totals (no core file)", "weekly (Monday)",
     "Over several weeks, divide total fulfilled by total received; don't average weekly rates. A week with no requests has no rate and shows 'No requests'. "
     "A high rate is a service measure. Wellbeing outcomes come from the survey and aren't caused by this number.",
     ALL_AUD, FLOOR, "requests_received", "approved", "CEO", "Show the rate only when at least 5 requests were received."),
    ("unique_requesters", "Different people who opened at least one request in the week", "", "", "people", SR, "unique_requesters",
     "invented intake totals (no core file)", "weekly (Monday)", "People are counted once per week, so weeks can't be added together.",
     "leadership", FLOOR, "", "internal_only", "CEO", ""),
    ("estimated_lgbtqia_adults", "Illustrative estimate of LGBTQIA+ adults living in the area", "", "", "people", PR, "estimated_lgbtqia_adults",
     "illustrative assumption", "yearly", "Round numbers made up for this exercise. Not a census figure and not QWELL's.",
     "leadership;civic_partner", "", "", "approved", "CEO", "Label it illustrative wherever it's shown."),
    ("members_by_area", "Members apportioned to the area by the survey's ZIP mix", "", "", "members", PR, "members", f"{DAILY}; privacy/survey_responses.csv",
     "weekly (Monday)", "GREATER doesn't store where members live, so this is an apportionment of total_members, not a count.",
     "leadership;civic_partner", FLOOR, "", "approved", "CEO", ""),
    ("served_by_program", "Attendances at QWELL events held in the area during FY2026", "", "", "attendances", PR, "served_by_program", EVENTS, "yearly",
     "This counts attendances, so one person at two events counts twice. An area with no events shows 0.", "leadership;civic_partner", FLOOR, "", "approved", "CEO", ""),
    ("pct_reached", "Members in the area as a share of the illustrative LGBTQIA+ adult estimate", "members_by_area", "estimated_lgbtqia_adults", "percent", PR,
     "pct_reached", f"{PR}", "weekly (Monday)", "Built on two estimates, so treat it as a rough comparison between areas.", "leadership;civic_partner", "", "",
     "pending", "", "Waiting on the CEO's sign-off for partner use."),
    ("survey_loneliness_mean", "Mean of the three-item loneliness total (3 = least lonely, 9 = most)", "sum of loneliness_score", "respondents (n)",
     "mean score (3-9)", SA, "value", "privacy/survey_responses.csv", "quarterly (research release)",
     "The survey data is fictional. This is a wellbeing outcome measured across different respondents each quarter, and it doesn't show the effect of any program.",
     "leadership;civic_partner;donor;public", RESEARCH_MIN_CELL, "n", "approved", "CTO", "Real releases of QWELL's research need QWELL's approval."),
    ("survey_pct_lonely", "Share of respondents with a loneliness total of 6 or more", "respondents scoring 6 to 9", "respondents (n)", "percent", SA, "value",
     "privacy/survey_responses.csv", "quarterly (research release)", "The data is fictional, and the cut-off of 6 is this pack's choice.",
     "leadership;civic_partner;public", RESEARCH_MIN_CELL, "n", "approved", "CTO", ""),
    ("survey_pct_part_of_community", "Share answering yes to feeling part of a community", "respondents answering yes", "respondents (n)", "percent", SA, "value",
     "privacy/survey_responses.csv", "quarterly (research release)", "The data is fictional. 'Unsure' answers count in the denominator.",
     "leadership;civic_partner;donor;public", RESEARCH_MIN_CELL, "n", "approved", "CTO", ""),
    ("survey_pct_visited_affirming_business_30d", "Share who visited an affirming business in the last 30 days", "respondents answering yes", "respondents (n)",
     "percent", SA, "value", "privacy/survey_responses.csv", "quarterly (research release)", "The data is fictional. The answer is self-reported and doesn't name any business.",
     "leadership;business_partner", RESEARCH_MIN_CELL, "n", "pending", "", "Proposed for business partners; waiting on research review."),
    ("survey_pct_feel_valued", "Share rating 'feel like a valued member of the community' 4 or 5 out of 5", "respondents answering 4 or 5", "respondents (n)",
     "percent", SA, "value", "privacy/survey_responses.csv", "quarterly (research release)", "The data is fictional.", "leadership", RESEARCH_MIN_CELL, "n",
     "internal_only", "CTO", "Kept internal while the question wording is reviewed."),
    ("partner_places_listed", "Approved places listed in the directory on the as-of date", "", "", "places", GO, "current", "shared/places.json", "weekly (Monday)",
     "", ALL_AUD, "", "", "approved", "CRO", ""),
    ("monthly_donors_active", "Donors with a recurring gift in the 35 days ending on the as-of date", "", "", "donors", GO, "current", GIFTS, "weekly (Monday)",
     "Individual donors stay private; only the count is reported.", "leadership", FLOOR, "", "internal_only", "CRO", ""),
    ("grant_applications_due_90d_submitted", "Grant applications (not reports) due in the next 90 days that are already submitted", "submitted applications",
     "applications due in the window", "applications", GO, "current", "org-ops/grants.csv", "weekly (Monday)",
     "Reporting deadlines for awarded grants aren't counted here.", "leadership", "", "", "internal_only", "CRO", ""),
    ("email_list_net_growth", "Email list subscribers at the end of the latest week minus 13 weeks earlier", "", "", "subscribers", GO, "current", CH,
     "weekly (Monday)", "These figures are invented.", "leadership;business_partner", "", "", "approved", "CMO", ""),
    ("survey_responses_collected", "Wellbeing survey responses collected in the study year", "", "", "responses", GO, "current", "privacy/survey_responses.csv",
     "quarterly (research release)", "QWELL's real study has more than 9,000 responses. This pack's 3,200 are invented.", ALL_AUD, "", "",
     "approved", "CTO", ""),
]


def metric_tables():
    dic, labels = [], []
    for m in METRICS:
        (key, definition, numer, denom, unit, src, col, derived, refresh, cav, aud, min_cell, applies, status, by, notes) = m
        dic.append({"metric_key": key, "definition": definition, "numerator": numer, "denominator": denom, "unit": unit, "source_file": src,
                    "source_column": col, "derived_from": derived, "refresh": refresh, "caveats": cav})
        labels.append({"metric_key": key, "audiences": aud, "min_cell": min_cell, "min_cell_applies_to": applies, "approval_status": status,
                       "approved_by_role": by, "notes": notes})
    return dic, labels


# --------------------------------------------------------------------------- build

def compute(data: Path) -> dict:
    """Everything the files hold, computed from the core files and the seeded stream."""
    core = load_core(data)
    rng = random.Random(SEED)
    sim = simulate_live_days(core, rng)
    gift_by_day = Counter()
    for g in core["gifts"]:
        gift_by_day[d(g["date"])] += int(g["amount_usd"])
    for x, row in sim.items():
        row["donations_usd"] = gift_by_day[x]
    daily_ext = {**core["daily"], **sim}
    channels = channel_reach(rng)
    requests = service_requests(rng)
    weeks = [WEEK0 + dt.timedelta(weeks=i) for i in range(N_WEEKS)]
    weekly = [weekly_row(ws, daily_ext, core, "core") for ws in weeks]
    live_weekly = weekly_row(LIVE_WEEK, daily_ext, core, "core_and_simulated")
    vol = [volunteer_week(ws, MAIN_END, core) for ws in weeks]
    live_vol = volunteer_week(LIVE_WEEK, LIVE_END, core)
    goals = compute_goals(MAIN_END, core, daily_ext, channels, requests)
    live_goals = compute_goals(LIVE_END, core, daily_ext, channels, requests)
    survey_rows, truth = survey_aggregates(core["survey"])
    key = answer_key(survey_rows, truth)
    pop = population_reach(core, core["daily"][MAIN_END]["total_members"])
    dic, labels = metric_tables()
    changes = [{"goal_id": a["goal_id"], "metric_key": a["metric_key"], "from": a["status"], "to": b["status"], "current_before": a["current"],
                "current_after": b["current"]} for a, b in zip(goals, live_goals) if a["status"] != b["status"]]
    return {"core": core, "sim": sim, "weekly": weekly, "live_weekly": live_weekly, "channels": channels, "requests": requests, "vol": vol,
            "live_vol": live_vol, "goals": goals, "live_goals": live_goals, "survey": survey_rows, "truth": truth, "key": key, "pop": pop,
            "dictionary": dic, "labels": labels, "changes": changes}


def build(data_dir: Path) -> dict:
    data_dir = Path(data_dir)
    out = data_dir / "impact" / "dashboard"
    c = compute(data_dir)
    main_ch = [r for r in c["channels"] if d(r["week_start"]) < LIVE_WEEK]
    live_ch = [r for r in c["channels"] if d(r["week_start"]) == LIVE_WEEK]
    main_rq = [r for r in c["requests"] if d(r["week_start"]) < LIVE_WEEK]
    live_rq = [r for r in c["requests"] if d(r["week_start"]) == LIVE_WEEK]
    write_csv(out / "weekly_operating_totals.csv", c["weekly"], WEEKLY_FIELDS)
    write_csv(out / "channel_reach_weekly.csv", main_ch, CHANNEL_FIELDS)
    write_csv(out / "goals.csv", c["goals"], GOAL_FIELDS)
    write_csv(out / "metric_dictionary.csv", c["dictionary"], DICT_FIELDS)
    write_csv(out / "release_labels.csv", c["labels"], LABEL_FIELDS)
    write_csv(out / "survey_aggregates.csv", c["survey"], SURVEY_FIELDS)
    write_csv(out / "population_reach.csv", c["pop"], POP_FIELDS)
    write_csv(out / "volunteer_activity_weekly.csv", c["vol"], VOL_FIELDS)
    write_csv(out / "service_requests_weekly.csv", main_rq, SERVICE_FIELDS)
    write_json(out / "answer-keys" / "withheld_cell.json", c["key"])
    ld = out / "live-drop"
    write_csv(ld / "weekly_operating_totals.csv", [c["live_weekly"]], WEEKLY_FIELDS)
    write_csv(ld / "channel_reach_weekly.csv", live_ch, CHANNEL_FIELDS)
    write_csv(ld / "volunteer_activity_weekly.csv", [c["live_vol"]], VOL_FIELDS)
    write_csv(ld / "service_requests_weekly.csv", live_rq, SERVICE_FIELDS)
    write_csv(ld / "goals.csv", c["live_goals"], GOAL_FIELDS)
    write_json(ld / "drop.json", {
        "data_status": "simulated",
        "note": SIM_NOTE,
        "week_start": LIVE_WEEK.isoformat(), "week_end": LIVE_END.isoformat(),
        "latest_source_date_before": MAIN_END.isoformat(), "latest_source_date_after": LIVE_END.isoformat(),
        "files": {"weekly_operating_totals.csv": "append", "channel_reach_weekly.csv": "append", "volunteer_activity_weekly.csv": "append",
                  "service_requests_weekly.csv": "append", "goals.csv": "replace"},
        "unchanged": ["metric_dictionary.csv", "release_labels.csv", "survey_aggregates.csv", "population_reach.csv"],
        "source_freshness": {
            "org_metrics_daily.csv": "2026-11-30 (app counts for 2026-12-01 to 2026-12-06 are simulated by the drop)",
            "gifts.csv": "2026-12-06 (Giving Tuesday, 2026-12-01, is in the file)",
            "volunteers.csv": "2026-12-06", "volunteer_shifts.csv": "2026-11-30 (the shift log hasn't been updated for December)",
            "events.csv": "2026-11-30", "channels": "2026-12-06", "service_requests": "2026-12-06",
        },
        "goal_status_changes": c["changes"],
        "giving_tuesday": {"date": "2026-12-01", "gifts": sum(1 for g in c["core"]["gifts"] if g["date"] == "2026-12-01"),
                           "usd": sum(int(g["amount_usd"]) for g in c["core"]["gifts"] if g["date"] == "2026-12-01")},
    })
    withheld = sum(1 for r in c["survey"] if r["released"] == "withheld")
    return {"weekly_operating_totals": len(c["weekly"]), "channel_reach_weekly": len(main_ch), "goals": len(c["goals"]),
            "metric_dictionary": len(c["dictionary"]), "release_labels": len(c["labels"]), "survey_aggregates": len(c["survey"]),
            "survey_rows_withheld": withheld, "population_reach": len(c["pop"]), "volunteer_activity_weekly": len(c["vol"]),
            "service_requests_weekly": len(main_rq), "live_drop_goal_changes": len(c["changes"])}


if __name__ == "__main__":
    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=2))
