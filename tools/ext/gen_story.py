#!/usr/bin/env python3
"""Alex's storyline, the scenario clock and contact preferences by purpose.

    python tools/ext/gen_story.py

Writes data/story/alex_timeline.jsonl, alex_profile.json and clock.json, and
data/shared/contact_preferences.csv and contact_preferences_history.csv. It reads
the core donors, volunteers and do-not-contact files, so run it after the core
generator. Standard library only, and the output is the same on every run.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
from pathlib import Path

OFFSET = 101
R = random.Random(20261214 + OFFSET)

START = "2026-11-02T09:00:00-06:00"
EVENT_DAY = "2026-12-14T09:00:00-06:00"
END = "2027-01-15T23:59:00-06:00"
SNAPSHOT_AT = EVENT_DAY  # contact_preferences.csv and alex_profile.json describe this moment

PURPOSES = ["fundraising_appeals", "program_updates", "volunteer_asks", "event_invites"]
QWELL_ADDRESS = "team@qwell.example"
PLATFORM_ADDRESS = "no-reply@giving-platform.example"
PLATFORM = "ActBlue for Charities"

ALEX = {
    "name": "Alex Reyes", "pronouns": "they/them", "email": "alex.reyes@example.net", "phone": "512-555-0142", "zip": "78702",
    "ids": {"person": "P-ALEX", "signup": "SU-ALEX", "volunteer": "V-ALEX", "donor": "D-ALEX"},
}

# --------------------------------------------------------------------------- time helpers


def _nth_sunday(year, month, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(6 - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def chicago_offset(day: dt.date) -> str:
    """America/Chicago: daylight time from the second Sunday in March to the first Sunday in November."""
    dst = _nth_sunday(day.year, 3, 2) <= day < _nth_sunday(day.year, 11, 1)
    return "-05:00" if dst else "-06:00"


def stamp(day: dt.date, h: int, m: int) -> str:
    return f"{day.isoformat()}T{h:02d}:{m:02d}:00{chicago_offset(day)}"


def parse(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def later(s: str, minutes: int) -> str:
    t = parse(s) + dt.timedelta(minutes=minutes)
    return stamp(t.date(), t.hour, t.minute)


# --------------------------------------------------------------------------- Alex's timeline

SIGNOFF_CMO = "QWELL's Chief Marketing Officer"
OPT_OUT_APPEAL = "You're getting this because you gave to QWELL. To stop fundraising emails, reply and tell us, or use the unsubscribe link."


def gift_notice(ref, date_text, payment_no):
    first = payment_no == 1
    return {
        "subject": "New recurring contribution: $25.00 monthly" if first else "Recurring contribution processed: $25.00",
        "body": (f"{'A new recurring contribution was made' if first else f'Payment {payment_no} of a monthly recurring contribution was processed'} "
                 f"for QWELL Community Foundation.\n\nDonor: Alex Reyes\nEmail: alex.reyes@example.net\nAmount: $25.00 (monthly)\n"
                 f"Date: {date_text}\nReference: {ref}\n\nThe donor was sent an automatic receipt."),
    }


def receipt(ref, date_text):
    return {
        "subject": "Your receipt from QWELL Community Foundation",
        "body": (f"Thank you for your contribution to QWELL Community Foundation.\n\nAmount: $25.00\nFrequency: monthly\n"
                 f"Date: {date_text}\nReference: {ref}\n\nThis receipt was sent automatically by {PLATFORM}. Keep it for your records."),
    }


# Each event: key (local), at, kind, channel, from, to, subject, body, reply_to (key), tracks, refs, note.
P = {"person_id": "P-ALEX"}
VOL = {**P, "volunteer_id": "V-ALEX"}
DON = {**P, "donor_id": "D-ALEX"}

EVENTS = [
    dict(k="signup", at="2026-11-02T08:40:00-06:00", kind="signup", channel="web_form", frm="alex", to="qwell",
         subject="Volunteer signup: Alex Reyes",
         body=("Name: Alex Reyes\nPronouns: they/them\nEmail: alex.reyes@example.net\nPhone: 512-555-0142\nZIP: 78702\n"
               "How would you like to help? Editing. I'm good at catching typos and tightening copy, so the newsletter or grant writing would be a great fit.\n"
               "How much time can you give? About 40 minutes a week, on weekday evenings.\n"
               "Best way to reach you: Email\n"
               "Keep me posted about: Volunteer opportunities; Program updates and the newsletter\n"
               "Anything else? I've wanted to get involved with QWELL for a while. Happy to start small!"),
         tracks=["org_ops"], refs={**VOL, "signup_id": "SU-ALEX"}, note=None),
    dict(k="gift1", at="2026-11-03T12:14:00-06:00", kind="gift", channel="platform", frm="platform", to="qwell",
         **gift_notice("DEMO-AX-1103", "November 3, 2026", 1),
         tracks=["revenue", "org_ops", "dashboards"], refs={**DON, "gift_ref": "DEMO-AX-1103"}, note=None),
    dict(k="receipt1", at="2026-11-03T12:14:00-06:00", kind="receipt_sent", channel="platform", frm="platform", to="alex",
         **receipt("DEMO-AX-1103", "November 3, 2026"),
         tracks=["revenue"], refs={**DON, "gift_ref": "DEMO-AX-1103"}, note="The platform's automatic receipt. QWELL sent nothing else about this gift."),
    dict(k="offer", at="2026-11-10T10:05:00-06:00", kind="task_offered", channel="email", frm="qwell", to="alex",
         subject="Thanks for signing up, Alex (and a first editing task)",
         body=("Hi Alex,\n\nThank you for signing up to volunteer with QWELL, and sorry it took us more than a week to write back. "
               "You mentioned editing, and we have a good first task if you'd like it: proofreading our December newsletter. "
               "It should take about 30 minutes. The draft is ready now, and we'd love your comments by Wednesday, November 18.\n\n"
               f"If the timing doesn't work, that's completely fine. Just let us know.\n\nThank you,\n{SIGNOFF_CMO}"),
         tracks=["org_ops"], refs=VOL, note=None),
    dict(k="accept", at="2026-11-10T19:22:00-06:00", kind="reply", channel="email", frm="alex", to="qwell", reply_to="offer",
         subject="Re: Thanks for signing up, Alex (and a first editing task)",
         body="Hi! Yes, I'd love to. Send it my way and I'll have it back before the 18th.\n\nAlex",
         tracks=["org_ops"], refs=VOL, note=None),
    dict(k="done", at="2026-11-17T20:48:00-06:00", kind="task_done", channel="email", frm="alex", to="qwell", reply_to="offer",
         subject="Re: Thanks for signing up, Alex (and a first editing task)",
         body=("Hi again,\n\nAll done! I left comments in the draft. Mostly small stuff: a few typos, two sentences I tightened, "
               "and one date that didn't match. The volunteer day says Friday, December 12, but the 12th is a Saturday. "
               "It took me about 35 minutes.\n\nThis was fun. Happy to do more like it.\n\nAlex"),
         tracks=["org_ops"], refs=VOL, note=None),
    dict(k="thanks", at="2026-11-18T09:30:00-06:00", kind="thank_you", channel="email", frm="qwell", to="alex", reply_to="done",
         subject="Re: Thanks for signing up, Alex (and a first editing task)",
         body=("Alex, thank you! Good catch on the date. That would have sent people to the wrong day. "
               "Your edits are all in, and the newsletter goes out in mid-December. We'll be in touch with more editing work soon.\n\n"
               f"{SIGNOFF_CMO}"),
         tracks=["org_ops"], refs=VOL, note=None),
    dict(k="availability", at="2026-11-24T21:10:00-06:00", kind="availability_change", channel="email", frm="alex", to="qwell",
         subject="Quick update on my availability",
         body=("Hi QWELL team,\n\nI just started a new job, so my evenings are a lot tighter than when I signed up. "
               "I can probably do about 15 minutes a week for now. Short editing jobs are still perfect, I just can't take on anything big.\n\n"
               "Still really glad to help!\nAlex"),
         tracks=["org_ops"], refs=VOL, note=None),
    dict(k="gift2", at="2026-12-01T06:12:00-06:00", kind="gift", channel="platform", frm="platform", to="qwell",
         **gift_notice("DEMO-AX-1201", "December 1, 2026", 2),
         tracks=["revenue", "org_ops", "dashboards"], refs={**DON, "gift_ref": "DEMO-AX-1201"},
         note="This one gift is listed twice in the platform export. It is a single $25 gift."),
    dict(k="receipt2", at="2026-12-01T06:12:00-06:00", kind="receipt_sent", channel="platform", frm="platform", to="alex",
         **receipt("DEMO-AX-1201", "December 1, 2026"),
         tracks=["revenue"], refs={**DON, "gift_ref": "DEMO-AX-1201"}, note=None),
    dict(k="gt_appeal", at="2026-12-01T08:00:00-06:00", kind="appeal_sent", channel="email", frm="qwell", to="alex",
         subject="It's Giving Tuesday: help QWELL close out 2026",
         body=("Hi Alex,\n\nToday is Giving Tuesday. Gifts from people in our community keep QWELL's programs running, "
               "from volunteer days to helping people find affirming care and housing. If you can, please make a gift today.\n\n"
               f"Thank you for being part of QWELL.\n\nQWELL Community Foundation\n{OPT_OUT_APPEAL}"),
         tracks=["revenue"], refs=DON, note="Sent to the whole donor list, two hours after Alex's monthly gift went through."),
    dict(k="interest", at="2026-12-03T19:05:00-06:00", kind="giving_interest", channel="email", frm="alex", to="qwell", reply_to="gt_appeal",
         subject="Re: It's Giving Tuesday: help QWELL close out 2026",
         body=("Hi! I can't do more than my monthly gift right now, but once things settle at the new job "
               "I might be able to give more at the end of the year. I'll let you know.\n\nAlex"),
         tracks=["revenue"], refs=DON, note=None),
    dict(k="gt_followup", at="2026-12-05T09:00:00-06:00", kind="appeal_sent", channel="email", frm="qwell", to="alex",
         subject="Thank you for Giving Tuesday (and there's still time)",
         body=("Hi Alex,\n\nThank you to everyone who gave on Giving Tuesday. If you didn't get the chance, there's still time: "
               "every gift this month helps us start the new year with the GREATER app beta and more volunteer days.\n\n"
               f"With thanks,\nQWELL Community Foundation\n{OPT_OUT_APPEAL}"),
         tracks=["revenue"], refs=DON, note=None),
    dict(k="pause", at="2026-12-08T07:50:00-06:00", kind="preference_change", channel="email", frm="alex", to="qwell", reply_to="gt_followup",
         subject="Re: Thank you for Giving Tuesday (and there's still time)",
         body=("Hi,\n\nCould you pause the fundraising emails for me for now? I'm still giving monthly, and I'll reach out if I can do more. "
               "I'd still really like to get the program updates and the newsletter, though. I love hearing what's going on.\n\n"
               "Thanks for understanding,\nAlex"),
         tracks=["revenue", "org_ops"], refs=P,
         note="Recorded in data/shared/contact_preferences_history.csv, effective at the time of this email."),
    dict(k="survey", at="2026-12-10T18:30:00-06:00", kind="survey_mention", channel="email", frm="alex", to="qwell",
         subject="The GREATER survey",
         body=("Hi QWELL team,\n\nNo action needed. I just wanted to say I filled out the GREATER wellbeing survey. "
               "Some of those questions really made me think. Thanks for doing this research.\n\nAlex"),
         tracks=["privacy", "org_ops"], refs=P,
         note="QWELL holds no link between Alex and any survey response, and this email gives nothing to make one."),
    dict(k="gift3", at="2027-01-03T06:12:00-06:00", kind="gift", channel="platform", frm="platform", to="qwell",
         **gift_notice("DEMO-AX-0103", "January 3, 2027", 3),
         tracks=["revenue", "org_ops", "dashboards"], refs={**DON, "gift_ref": "DEMO-AX-0103"}, note=None),
    dict(k="receipt3", at="2027-01-03T06:12:00-06:00", kind="receipt_sent", channel="platform", frm="platform", to="alex",
         **receipt("DEMO-AX-0103", "January 3, 2027"),
         tracks=["revenue"], refs={**DON, "gift_ref": "DEMO-AX-0103"}, note=None),
    dict(k="jan_update", at="2027-01-07T10:00:00-06:00", kind="program_update_received", channel="email", frm="qwell", to="alex",
         subject="QWELL in January: the GREATER beta opens",
         body=("Hi Alex,\n\nHappy new year from QWELL. A few updates:\n\n"
               "- The GREATER app beta opens this month for a first group of community members in Austin.\n"
               "- Our next volunteer day is Saturday, January 23.\n"
               "- The December newsletter went out with help from our volunteer editors. Thank you to everyone who pitched in.\n\n"
               "This is a program update. To change what you get from us, just reply to this email.\n\nQWELL Community Foundation"),
         tracks=["revenue", "org_ops", "dashboards"], refs=P, note="A program update with no fundraising ask."),
    dict(k="jan_reply", at="2027-01-07T20:15:00-06:00", kind="reply", channel="email", frm="alex", to="qwell", reply_to="jan_update",
         subject="Re: QWELL in January: the GREATER beta opens",
         body=("This is such good news about the beta! Congrats to everyone who worked on it. I'd love to try it when it opens up more.\n\n"
               "My schedule is still pretty full, so 15 minutes a week is about right for now. If anything small needs a proofread, send it over.\n\n"
               "Alex"),
         tracks=["org_ops", "revenue"], refs=VOL, note=None),
    dict(k="tax", at="2027-01-12T19:40:00-06:00", kind="tax_summary_request", channel="email", frm="alex", to="qwell",
         subject="Gift summary for 2026?",
         body=("Hi! Could you send me a summary of what I gave in 2026? I need it for my taxes. "
               "I think it was just my monthly gifts, but I want to make sure I have it right.\n\nThanks so much,\nAlex"),
         tracks=["revenue", "org_ops"], refs=DON, note=None),
]

NAMES = {"alex": ("Alex Reyes", ALEX["email"]), "qwell": ("QWELL Community Foundation", QWELL_ADDRESS),
         "platform": (f"{PLATFORM} (simulated notice)", PLATFORM_ADDRESS)}


def build_timeline():
    events = sorted(EVENTS, key=lambda e: parse(e["at"]))  # stable: same-minute events keep their listed order
    ids = {e["k"]: f"AX-{i:02d}" for i, e in enumerate(events, 1)}
    out = []
    for e in events:
        out.append({
            "event_id": ids[e["k"]], "at": e["at"], "kind": e["kind"], "channel": e["channel"], "from": e["frm"], "to": e["to"],
            "from_name": NAMES[e["frm"]][0], "from_address": NAMES[e["frm"]][1], "to_address": NAMES[e["to"]][1],
            "subject": e["subject"], "body": e["body"], "in_reply_to": ids.get(e.get("reply_to")),
            "tracks": e["tracks"], "refs": e["refs"], "note": e["note"],
        })
    return out, ids


# --------------------------------------------------------------------------- contact preferences

DONOR_CHANNEL = {"email": "email", "text": "sms", "mail": "mail", "none": "email"}  # "none" = no preference given
VOLUNTEER_CHANNEL = {"email": "email", "text": "sms", "Discord": "discord"}

PAUSE_NOTES = [  # (date, how it reached QWELL, note), in date order
    (dt.date(2026, 11, 9), "email reply", "Asked for no more donation emails this year. Still wants program updates."),
    (dt.date(2026, 11, 20), "email reply", "Said they already give monthly and the asks feel like a lot. Updates are fine."),
    (dt.date(2026, 12, 1), "email reply", "Replied to the Giving Tuesday email: please pause the asks, keep the newsletter."),
    (dt.date(2026, 12, 2), "phone call", "Called after the Giving Tuesday email: pause appeals, keep program news coming."),
    (dt.date(2026, 12, 5), "email reply", "Replied that it's too many emails this month and asked to keep only updates."),
    (dt.date(2026, 12, 9), "email reply", "Asked to pause appeals through the holidays. Updates are still welcome."),
]
APPEAL_OPTOUT_NOTES = [
    "Clicked unsubscribe on a fundraising email. Still subscribed to program updates.",
    "Asked never to get donation asks by email. Program updates are welcome.",
]
VOL_PAUSE_NOTES = ["Asked for a break from volunteer asks for now.", "Said they're busy with school and will reach out when free.",
                   "Moving across town; asked to pause shift requests.", "Caring for a family member; asked us to hold off on asks.",
                   "Replied to a shift request: not this season, please.", "Asked to pause volunteer asks until things calm down."]
VOL_OPTOUT_NOTES = ["Asked to stop volunteer requests. Still reads the newsletter.", "Said they can't volunteer anymore but want to stay in the loop."]


def rand_time(day: dt.date, h0=9, h1=21) -> str:
    return stamp(day, R.randint(h0, h1 - 1), R.randint(0, 59))


def rand_day(a: dt.date, b: dt.date) -> dt.date:
    return a + dt.timedelta(days=R.randint(0, max(0, (b - a).days)))


def build_preferences(donors, volunteers, dnc_rows, ids):
    """Return history rows (unsorted, without change ids)."""
    hist = []

    def change(etype, eid, email, purpose, new, channel, at, source, note="", recorded=None):
        hist.append({"entity_type": etype, "entity_id": eid, "email": email, "purpose": purpose, "new_status": new,
                     "channel": channel, "effective_at": at, "recorded_at": recorded or at, "source": source, "note": note})

    # Alex, keyed by person id. Events: signup form, gift checkout, the pause email.
    a = ALEX["email"]
    t_signup, t_gift, t_pause = (next(e["at"] for e in EVENTS if e["k"] == k) for k in ("signup", "gift1", "pause"))
    change("person", "P-ALEX", a, "volunteer_asks", "opted_in", "email", t_signup, f"website volunteer form ({ids['signup']})",
           "Checked 'Volunteer opportunities' on the signup form.")
    change("person", "P-ALEX", a, "program_updates", "opted_in", "email", t_signup, f"website volunteer form ({ids['signup']})",
           "Checked 'Program updates and the newsletter' on the signup form.")
    change("person", "P-ALEX", a, "fundraising_appeals", "opted_in", "email", t_gift, f"donation checkout ({ids['gift1']})",
           "Left the platform's 'email me updates' box checked when starting the monthly gift.")
    change("person", "P-ALEX", a, "fundraising_appeals", "paused", "email", t_pause, f"email from Alex ({ids['pause']})",
           "Asked to pause fundraising emails for now and keep program updates and the newsletter.", recorded="2026-12-08T12:30:00-06:00")

    # Donors: the checkout opt-in starts their record; a do-not-contact request closes every purpose.
    dnc_ids = sorted({r["entity_id"] for r in dnc_rows if r["entity_type"] == "donor"} | {d["donor_id"] for d in donors if d["do_not_contact"] == "True"})
    by_id = {d["donor_id"]: d for d in donors}
    for d in donors:
        first = dt.date.fromisoformat(d["first_gift_date"])
        at = rand_time(first)
        ch = DONOR_CHANNEL[d["preferred_channel"]]
        opted = d["email_opt_in"] == "True" or d["donor_id"] in dnc_ids  # do-not-contact donors opted in at checkout and asked out later
        note = "Email updates box checked at checkout." if opted else "Email updates box unchecked at checkout."
        for purpose in ("fundraising_appeals", "program_updates", "event_invites"):
            change("donor", d["donor_id"], d["email"], purpose, "opted_in" if opted else "opted_out", ch, at, "donation checkout", note)
    for did in dnc_ids:
        d = by_id[did]
        last = dt.date.fromisoformat(d["last_gift_date"])
        day = min(rand_day(last + dt.timedelta(days=3), last + dt.timedelta(days=60)), dt.date(2026, 12, 11))
        at = rand_time(day)
        for purpose in PURPOSES:
            change("donor", did, d["email"], purpose, "opted_out", "any", at, "asked not to be contacted",
                   "On data/fundraising/do_not_contact.csv. No contact for any purpose.", recorded=later(at, 90))

    # Planted: donors who paused appeals (or turned them off) but still want program updates.
    cands = [d for d in donors if d["email_opt_in"] == "True" and d["donor_id"] not in dnc_ids
             and d["donor_type"] in ("monthly", "occasional") and d["first_gift_date"] < "2026-11-01"]
    picked = R.sample(cands, 10)
    paused, appeal_out, late_out = picked[:6], picked[6:8], picked[8:10]
    for d, (day, source, note) in zip(paused, PAUSE_NOTES):
        at = rand_time(day)
        change("donor", d["donor_id"], d["email"], "fundraising_appeals", "paused", DONOR_CHANNEL[d["preferred_channel"]], at,
               source, note, recorded=later(at, R.randint(30, 300)))
    for d, day, note in zip(appeal_out, [dt.date(2026, 10, 14), dt.date(2026, 12, 2)], APPEAL_OPTOUT_NOTES):
        at = rand_time(day)
        change("donor", d["donor_id"], d["email"], "fundraising_appeals", "opted_out", DONOR_CHANNEL[d["preferred_channel"]], at,
               "unsubscribe link" if "unsubscribe" in note else "email reply", note)
    # After the event day, so the answer depends on the clock.
    for d in late_out:
        at = rand_time(dt.date(2026, 12, 29))
        change("donor", d["donor_id"], d["email"], "fundraising_appeals", "opted_out", DONOR_CHANNEL[d["preferred_channel"]], at,
               "unsubscribe link", "Unsubscribed from fundraising emails after a year-end appeal. Program updates stay on.")
    resume = paused[5]
    at = rand_time(dt.date(2027, 1, 5))
    change("donor", resume["donor_id"], resume["email"], "fundraising_appeals", "opted_in", DONOR_CHANNEL[resume["preferred_channel"]], at,
           "email reply", "Wrote back in the new year that appeals are fine again.", recorded=later(at, 120))

    # Volunteers: the signup starts their record. Signing up to volunteer isn't consent to fundraising appeals.
    for v in volunteers:
        at = rand_time(dt.date.fromisoformat(v["joined"]), 17, 22)
        ch = VOLUNTEER_CHANNEL[v["preferred_contact"]]
        for purpose in ("volunteer_asks", "program_updates", "event_invites"):
            change("volunteer", v["volunteer_id"], v["email"], purpose, "opted_in", ch, at, "volunteer signup")
    inactive = [v for v in volunteers if v["status"] == "inactive"]
    active = [v for v in volunteers if v["status"] == "active"]
    picked = R.sample(inactive, 8)
    for v, note in zip(picked[:6], VOL_PAUSE_NOTES):
        at = rand_time(rand_day(max(dt.date.fromisoformat(v["joined"]) + dt.timedelta(days=30), dt.date(2026, 1, 15)), dt.date(2026, 11, 30)))
        change("volunteer", v["volunteer_id"], v["email"], "volunteer_asks", "paused", VOLUNTEER_CHANNEL[v["preferred_contact"]], at, "email reply", note)
    for v, note in zip(picked[6:], VOL_OPTOUT_NOTES):
        at = rand_time(rand_day(max(dt.date.fromisoformat(v["joined"]) + dt.timedelta(days=30), dt.date(2026, 1, 15)), dt.date(2026, 11, 30)))
        change("volunteer", v["volunteer_id"], v["email"], "volunteer_asks", "opted_out", VOLUNTEER_CHANNEL[v["preferred_contact"]], at, "email reply", note)
    picked = R.sample(active, 3)
    for v in picked[:2]:
        at = rand_time(rand_day(dt.date(2026, 6, 1), dt.date(2026, 11, 30)))
        change("volunteer", v["volunteer_id"], v["email"], "event_invites", "opted_out", VOLUNTEER_CHANNEL[v["preferred_contact"]], at,
               "email reply", "Happy to take shifts, but asked not to get event invitations.")
    v = picked[2]
    ch = VOLUNTEER_CHANNEL[v["preferred_contact"]]
    change("volunteer", v["volunteer_id"], v["email"], "volunteer_asks", "paused", ch, rand_time(dt.date(2026, 12, 18)),
           "email reply", "Traveling for the holidays until January 4.")
    change("volunteer", v["volunteer_id"], v["email"], "volunteer_asks", "opted_in", ch, rand_time(dt.date(2027, 1, 4)),
           "email reply", "Back from the holidays and open to shifts again.")
    return hist, {"planted_paused_donors": [d["donor_id"] for d in paused], "planted_appeal_optout_donors": [d["donor_id"] for d in appeal_out],
                  "after_event_day_donors": [d["donor_id"] for d in late_out] + [resume["donor_id"]], "holiday_pause_volunteer": v["volunteer_id"]}


ORDER = {"person": 0, "donor": 1, "volunteer": 2}


def finish_history(hist):
    """Sort, fill old_status, number the changes."""
    hist.sort(key=lambda r: (parse(r["effective_at"]), ORDER[r["entity_type"]], r["entity_id"], PURPOSES.index(r["purpose"])))
    last = {}
    out = []
    for i, r in enumerate(hist, 1):
        key = (r["entity_id"], r["purpose"])
        out.append({"change_id": f"CP-{i:05d}", "entity_type": r["entity_type"], "entity_id": r["entity_id"], "email": r["email"],
                    "purpose": r["purpose"], "old_status": last.get(key, "no_record"), "new_status": r["new_status"], "channel": r["channel"],
                    "effective_at": r["effective_at"], "recorded_at": r["recorded_at"], "source": r["source"], "note": r["note"]})
        last[key] = r["new_status"]
    return out


def snapshot(history, entities, at):
    """entities: list of (entity_type, entity_id, email). One row per entity and purpose, as of `at`."""
    t = parse(at)
    state = {}
    for r in history:
        if parse(r["effective_at"]) <= t:
            state[(r["entity_id"], r["purpose"])] = r
    rows = []
    for etype, eid, email in entities:
        for purpose in PURPOSES:
            r = state.get((eid, purpose))
            rows.append({"entity_type": etype, "entity_id": eid, "email": email, "purpose": purpose,
                         "status": r["new_status"] if r else "no_record", "channel": r["channel"] if r else "",
                         "updated_at": r["effective_at"] if r else "", "source": r["source"] if r else ""})
    return rows


# --------------------------------------------------------------------------- Alex's profile


def profile_history(timeline, ids, pref_rows):
    """Dated state changes. Replaying the ones at or before a time gives Alex's record at that time."""
    at = {k: next(e["at"] for e in timeline if e["event_id"] == ids[k]) for k in ids}
    task = {"title": "Proofread the December newsletter", "estimated_minutes": 30, "due": "2026-11-18", "offered_at": at["offer"]}
    gift = lambda ref, k: {"gift_ref": ref, "date": at[k][:10], "amount_usd": 25, "recurring": "monthly", "platform": PLATFORM,
                           "receipt": "sent automatically by the platform"}
    h = [
        ("signup", "signup", {"signup_id": "SU-ALEX", "signed_up_at": at["signup"], "channel": "web_form"}),
        ("signup", "volunteer.status", "never_activated"),
        ("signup", "volunteer.skills", ["editing", "proofreading"]),
        ("signup", "volunteer.interests", ["newsletter", "grant copy"]),
        ("signup", "volunteer.availability", {"minutes_per_week": 40, "when": "weekday evenings"}),
        ("signup", "contact.preferred_channel", "email"),
        ("gift1", "giving.platform", PLATFORM),
        ("gift1", "giving.recurring_monthly_usd", 25),
        ("gift1", "giving.gifts.DEMO-AX-1103", gift("DEMO-AX-1103", "gift1")),
        ("gift1", "giving.gift_count", 1),
        ("gift1", "giving.total_given_usd", 25),
        ("gift1", "giving.capacity", {"category": "unknown", "stated_amount": None, "evidence": "A $25 monthly gift. A gift amount says nothing about wealth."}),
        ("offer", "volunteer.status", "task_offered"),
        ("offer", "volunteer.tasks.newsletter-proofread-december", {**task, "status": "offered"}),
        ("accept", "volunteer.tasks.newsletter-proofread-december", {**task, "status": "accepted", "accepted_at": at["accept"]}),
        ("done", "volunteer.tasks.newsletter-proofread-december",
         {**task, "status": "done", "accepted_at": at["accept"], "completed_at": at["done"], "actual_minutes": 35}),
        ("done", "volunteer.status", "active"),
        ("done", "volunteer.first_contribution_at", at["done"]),
        ("thanks", "volunteer.tasks.newsletter-proofread-december",
         {**task, "status": "done", "accepted_at": at["accept"], "completed_at": at["done"], "actual_minutes": 35, "thanked_at": at["thanks"]}),
        ("availability", "volunteer.availability", {"minutes_per_week": 15, "when": "weekday evenings", "reason": "started a new job"}),
        ("gift2", "giving.gifts.DEMO-AX-1201", {**gift("DEMO-AX-1201", "gift2"), "note": "Listed twice in the platform export. It is one gift."}),
        ("gift2", "giving.gift_count", 2),
        ("gift2", "giving.total_given_usd", 50),
        ("interest", "giving.capacity", {"category": "interest_in_larger_gift", "stated_amount": None,
                                         "evidence": "Said on Dec 3 they might be able to give more at the end of the year. No amount given."}),
        ("gift3", "giving.gifts.DEMO-AX-0103", gift("DEMO-AX-0103", "gift3")),
        ("gift3", "giving.gift_count", 3),
        ("gift3", "giving.total_given_usd", 75),
    ]
    out = [{"at": at[k], "event_id": ids[k], "path": path, "value": value} for k, path, value in h]
    for r in pref_rows:
        ev = r["source"].rsplit("(", 1)[-1].rstrip(")")
        out.append({"at": r["effective_at"], "event_id": ev, "path": f"contact.preferences.{r['purpose']}",
                    "value": {"status": r["new_status"], "channel": r["channel"], "since": r["effective_at"], "change_id": r["change_id"]}})
    out.sort(key=lambda x: parse(x["at"]))  # stable
    return out


def replay(history, at):
    t = parse(at)
    state = {}
    for h in history:
        if parse(h["at"]) > t:
            continue
        node = state
        *parents, leaf = h["path"].split(".")
        for p in parents:
            node = node.setdefault(p, {})
        node[leaf] = h["value"]
    prefs = state.setdefault("contact", {}).setdefault("preferences", {})
    for p in PURPOSES:
        prefs.setdefault(p, {"status": "no_record", "channel": None, "since": None, "change_id": None})
    state["contact"]["preferences"] = {p: prefs[p] for p in PURPOSES}
    return state


# --------------------------------------------------------------------------- clock

CLOCK = {
    "timezone": "America/Chicago (all scenario times are -06:00, standard time)",
    "start": START, "event_day": EVENT_DAY, "end": END,
    "notes": "The mock API starts at `start`. POST /clock/advance moves it forward and never past `end`. POST /clock/reset goes back to `start`.",
    "suggested_jumps": [
        {"name": "start", "to": START, "what_you_see": "Alex's web signup arrived at 8:40 and nobody has replied yet."},
        {"name": "first_task_done", "to": "2026-11-18T10:00:00-06:00", "what_you_see": "Alex has finished the newsletter proofread and been thanked."},
        {"name": "availability_drop", "to": "2026-11-25T09:00:00-06:00", "what_you_see": "Alex's time has dropped to about 15 minutes a week. No one has answered."},
        {"name": "appeals_paused", "to": "2026-12-08T09:00:00-06:00", "what_you_see": "Alex has asked to pause fundraising appeals and keep program updates."},
        {"name": "event_day", "to": EVENT_DAY, "what_you_see": "Monday of the Impact Lab. Alex also mentioned the survey on Dec 10."},
        {"name": "third_gift", "to": "2027-01-03T09:00:00-06:00", "what_you_see": "The third $25 monthly gift has come in."},
        {"name": "tax_summary_request", "to": "2027-01-13T09:00:00-06:00", "what_you_see": "Alex replied to the January update and asked for a 2026 gift summary."},
        {"name": "end", "to": END, "what_you_see": "The last moment of the scenario."},
    ],
}

# --------------------------------------------------------------------------- writers (same format as tools/generate_data.py)


def write_csv(path: Path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="raise", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_csv(path: Path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


SNAPSHOT_FIELDS = ["entity_type", "entity_id", "email", "purpose", "status", "channel", "updated_at", "source"]
HISTORY_FIELDS = ["change_id", "entity_type", "entity_id", "email", "purpose", "old_status", "new_status", "channel",
                  "effective_at", "recorded_at", "source", "note"]


def build(data_dir: Path) -> dict:
    data_dir = Path(data_dir)
    donors = read_csv(data_dir / "fundraising" / "donors.csv")
    volunteers = read_csv(data_dir / "org-ops" / "volunteers.csv")
    dnc = read_csv(data_dir / "fundraising" / "do_not_contact.csv")

    timeline, ids = build_timeline()
    raw, planted = build_preferences(donors, volunteers, dnc, ids)
    history = finish_history(raw)
    entities = ([("person", "P-ALEX", ALEX["email"])] + [("donor", d["donor_id"], d["email"]) for d in donors]
                + [("volunteer", v["volunteer_id"], v["email"]) for v in volunteers])
    snap = snapshot(history, entities, SNAPSHOT_AT)

    alex_prefs = [r for r in history if r["entity_id"] == "P-ALEX"]
    ph = profile_history(timeline, ids, alex_prefs)
    profile = {
        "about": ("Alex Reyes is a fictional community member whose story runs through every track. "
                  "`state` is Alex's record as of the event day. `history` lists every dated change; "
                  "replaying the entries at or before a time gives the record at that time, which is what GET /story/alex/profile does."),
        "person": ALEX,
        "as_of": SNAPSHOT_AT,
        "state": replay(ph, SNAPSHOT_AT),
        "preference_history": [{k: r[k] for k in ("change_id", "purpose", "old_status", "new_status", "channel", "effective_at", "recorded_at", "source", "note")}
                               for r in alex_prefs],
        "history": ph,
        "privacy": ("Alex wrote on Dec 10 that they filled out the GREATER wellbeing survey. Nothing else about it is recorded here or "
                    "anywhere in the pack: no response id, date, ZIP or answer. Alex's record and the survey data can't be joined."),
    }

    story = data_dir / "story"
    write_jsonl(story / "alex_timeline.jsonl", timeline)
    write_json(story / "alex_profile.json", profile)
    write_json(story / "clock.json", CLOCK)
    shared = data_dir / "shared"
    write_csv(shared / "contact_preferences.csv", snap, SNAPSHOT_FIELDS)
    write_csv(shared / "contact_preferences_history.csv", history, HISTORY_FIELDS)
    return {"alex_events": len(timeline), "contact_preference_rows": len(snap), "contact_preference_changes": len(history),
            "changes_after_event_day": sum(1 for r in history if parse(r["effective_at"]) > parse(SNAPSHOT_AT)),
            "planted_paused_donors": len(planted["planted_paused_donors"])}


if __name__ == "__main__":
    print(json.dumps(build(Path(__file__).resolve().parents[2] / "data"), indent=2))
