#!/usr/bin/env python3
"""Generate the synthetic data for the QWELL Claude Impact Lab pack.

Everything this script writes is invented: people, businesses, sponsors, donors,
survey answers and numbers. Emails use the reserved example.org / example.com /
example.net domains (or a made-up *.example website), and phone numbers use the
fictional 512-555-0100..0199 range, so nothing can reach a real person.

Standard library only. The output is deterministic for a given SEED, so anyone
can regenerate the exact same files:

    python tools/generate_data.py
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import random
import re
import uuid
from collections import Counter, defaultdict
from pathlib import Path

SEED = 20261214
R = random.Random(SEED)
CODE_R = random.Random(SEED + 1)  # only for replacing blocked codes, so the main stream doesn't shift
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # the app's alphabet: no 0/O/1/I
# Reward codes are read aloud and shown at a counter, so skip any that spell a slur or
# something crude. The alphabet has no I, O, 0 or 1, so words that need those can't occur.
BLOCKED_IN_CODES = (
    "FAG", "FGT", "DYK", "TRNY", "TRAP", "SHEM", "KKK", "NAZ", "NGR", "NGA", "KYK", "SPAZ",
    "CUNT", "CNT", "FUK", "FCK", "FUC", "FKN", "STFU", "WTF", "DTF", "CUM", "SEX", "XXX",
    "TWAT", "SLUT", "WHR", "RAPE", "ANAL", "PUSS", "WANK", "JEW", "GAY", "HATE", "H8", "KYS",
    "DEAD", "GUN", "666", "69", "420",
)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

SIM_START = dt.date(2025, 12, 1)   # simulated pilot year for the app data
SIM_END = dt.date(2026, 11, 30)
SNAPSHOT_DATE = SIM_END.isoformat()
MONTHS = [f"{y}-{m:02d}" for y, m in [(2025, 12)] + [(2026, i) for i in range(1, 12)]]
TREND_MONTHS = MONTHS[-6:]          # 2026-06 .. 2026-11
OPS_TODAY = dt.date(2026, 12, 14)  # the org-ops scenario is "Monday morning, Dec 14"
PRIVACY_FLOOR = 5                   # the GREATER app's re-identification floor

# --------------------------------------------------------------------------- helpers


def uid() -> str:
    return str(uuid.UUID(int=R.getrandbits(128), version=4))


def short_id(prefix: str, n: int, width: int = 4) -> str:
    return f"{prefix}{n:0{width}d}"


def daterange(a: dt.date, b: dt.date):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def rand_date(a: dt.date, b: dt.date) -> dt.date:
    return a + dt.timedelta(days=R.randint(0, (b - a).days))


def rand_dt(day: dt.date, start_h=8, end_h=21) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, R.randint(start_h, end_h - 1), R.randint(0, 59), R.randint(0, 59))


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="raise", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def weighted(pairs):
    items, weights = zip(*pairs)
    return R.choices(items, weights=weights, k=1)[0]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", "and")).strip("-")


def phone() -> str:
    return f"512-555-01{R.randint(0, 99):02d}"


# --------------------------------------------------------------------------- name pools

FIRST = """Alex Jordan Sam Taylor Riley Casey Jamie Morgan Avery Quinn Robin Skyler Drew Reese Emerson
Harper Hayden Jesse Kai Logan Marlowe Noor Oakley Parker Remy Sage Tatum Wren Yael Zion Ana Luis Carmen Diego
Elena Mateo Lucia Rafael Sofia Andres Priya Arjun Meera Ravi Anika Kenji Mai Hana Minh Linh Jae Soo-ah Wei Mei
Tariq Amira Omar Layla Yusuf Zainab Kwame Amara Imani Malik Nia Darnell Keisha Tremaine Aaliyah Desmond Ingrid
Sven Maeve Declan Siobhan Tomasz Ola Viktor Marisol Esperanza Joaquin Ximena Tala Kiona Ayasha Noa Leilani""".split()
LAST = """Alvarez Nguyen Okafor Kim Patel Johnson Garcia Thompson Rivera Chen Williams Brown Davis Martinez Lopez
Wilson Anderson Moore Jackson White Harris Clark Lewis Robinson Walker Young Allen King Wright Scott Torres Hill
Flores Green Adams Nelson Baker Hall Campbell Mitchell Carter Roberts Phillips Evans Turner Diaz Parker Cruz
Edwards Collins Reyes Stewart Morris Morales Murphy Cook Rogers Gutierrez Ortiz Morgan Cooper Peterson Bailey
Reed Kelly Howard Ramos Cox Ward Richardson Watson Brooks Chavez Wood James Bennett Gray Mendoza Ruiz Hughes
Price Alvarado Castillo Sanders Patil Haddad Mensah Begay Yazzie Tsosie Kahale Sato Tanaka Kowalski Lindqvist""".split()

_used_emails: set[str] = set()


def person(domain_tlds=("org", "com", "net")) -> dict:
    first, last = R.choice(FIRST), R.choice(LAST)
    base = f"{first}.{last}".lower().replace("-", "")
    email = f"{base}@example.{R.choice(domain_tlds)}"
    n = 2
    while email in _used_emails:
        email = f"{base}{n}@example.{R.choice(domain_tlds)}"
        n += 1
    _used_emails.add(email)
    return {"first_name": first, "last_name": last, "email": email}


# Real Austin neighborhoods with approximate ZIPs and centre points (rounded).
NEIGHBORHOODS = {
    "Downtown": ("78701", 30.2672, -97.7431),
    "East Austin": ("78702", 30.2630, -97.7220),
    "Holly": ("78702", 30.2540, -97.7270),
    "Clarksville": ("78703", 30.2780, -97.7610),
    "South Congress": ("78704", 30.2470, -97.7500),
    "Bouldin Creek": ("78704", 30.2520, -97.7570),
    "Travis Heights": ("78704", 30.2480, -97.7420),
    "Zilker": ("78704", 30.2640, -97.7700),
    "Cherrywood": ("78722", 30.2880, -97.7130),
    "Mueller": ("78723", 30.2990, -97.7050),
    "Windsor Park": ("78723", 30.3120, -97.6930),
    "Montopolis": ("78741", 30.2320, -97.6990),
    "Riverside": ("78741", 30.2390, -97.7220),
    "Hyde Park": ("78751", 30.3060, -97.7280),
    "North Loop": ("78751", 30.3180, -97.7200),
    "St. Johns": ("78752", 30.3370, -97.6930),
    "Rosedale": ("78756", 30.3220, -97.7480),
    "Crestview": ("78757", 30.3480, -97.7280),
    "Allandale": ("78757", 30.3420, -97.7470),
    "Brentwood": ("78757", 30.3330, -97.7350),
}
STREETS = """Juniper Way|Pecan Row|Bluebonnet Ln|Agave St|Mesquite Ave|Cypress Bend|Live Oak Path|Prickly Pear Rd|
Grackle St|Cedar Hollow|Lantern Ln|Firefly Ct|Copper Trail|Sundown Pkwy|Magnolia Walk|Willow Bend|Sage Loop|
Honeysuckle Dr|Cardinal Pass|Harbor View Rd""".replace("\n", "").split("|")


def address(hood: str) -> tuple[str, float, float, str]:
    z, lat, lng = NEIGHBORHOODS[hood]
    street = f"{R.randint(1, 49) * 100 + R.choice([0, 2, 4, 6, 8, 10, 12, 15])} {R.choice(STREETS)}"
    return street, round(lat + R.uniform(-0.008, 0.008), 5), round(lng + R.uniform(-0.008, 0.008), 5), z


# --------------------------------------------------------------------------- businesses

KINDS = {
    "food_drink": (["Café", "Kitchen", "Bakery", "Taquería", "Noodle", "Coffee Co.", "Table", "Ice Cream", "Pizza", "Juice Bar"],
                   ["Café", "Bakery", "Tacos", "Ramen", "Coffee", "Brunch", "Ice cream", "Pizza", "Vegan", "Juice"]),
    "care": (["Wellness", "Health Collective", "Family Clinic", "Counseling", "Dental", "Pharmacy", "Acupuncture"],
             ["Primary care", "Therapy", "Dental", "Pharmacy", "Massage", "Acupuncture"]),
    "style": (["Barber Co.", "Salon", "Ink", "Nail Studio", "Vintage"], ["Barbershop", "Hair salon", "Tattoo", "Nails", "Vintage clothing"]),
    "shop": (["Books", "Plants", "Records", "Goods", "Supply", "Florist", "Bikes"], ["Bookstore", "Plant shop", "Records", "Gifts", "Hardware", "Florist", "Bike shop"]),
    "fitness": (["Climbing", "Yoga", "Boxing Club", "Dance Co.", "Strength"], ["Climbing gym", "Yoga studio", "Boxing gym", "Dance studio", "Gym"]),
    "arts": (["Theater", "Gallery", "Hall", "Stage", "Cinema"], ["Theater", "Gallery", "Music venue", "Comedy", "Cinema"]),
    "services": (["Legal", "Accounting", "Realty", "Insurance", "Credit Union", "Cowork"], ["Law office", "Accounting", "Real estate", "Insurance", "Credit union", "Coworking"]),
    "nightlife": (["Lounge", "Social Club", "Karaoke"], ["Cocktail bar", "Dance club", "Karaoke"]),
}
KIND_WEIGHTS = [("food_drink", 34), ("care", 12), ("style", 11), ("shop", 15), ("fitness", 8), ("arts", 7), ("services", 8), ("nightlife", 5)]
WORDS = """Juniper Sunflower Okra Lavender Petal Marigold Cedar Bluebonnet Pecan Magnolia Willow Sage Agave Clover
Saffron Indigo Hibiscus Fig Cypress Honeysuckle Peach Plum Cardinal Firefly Copper Velvet Lantern Harbor Prism
Grackle Mockingbird Sundial Comet Tumbleweed Thistle Wisteria Mulberry Persimmon Nopal Jasmine Orchid Fern Moss
Ember Quartz Opal Tidepool Kestrel Lark Otter Heron Saguaro Yucca Sorrel Basil Rosemary Cinnamon Maple Birch""".split()
PAIRS = ["Honey", "Thyme", "Stem", "Salt", "Smoke", "Rye", "Bloom", "Ash", "Pine", "Spark", "Root", "Loom"]

KNOWN_REAL = {"amy's", "hopdoddy", "hop daddy", "cranky granny", "bouldin creek cafe", "cherrywood coffeehouse"}


def business_name(kind: str, used: set[str]) -> tuple[str, str]:
    nouns, subtypes = KINDS[kind]
    for _ in range(200):
        style = R.random()
        if style < 0.55:
            name = f"{R.choice(WORDS)} {R.choice(nouns)}"
        elif style < 0.8:
            name = f"{R.choice(WORDS)} & {R.choice(PAIRS)}"
        else:
            name = f"The {R.choice(WORDS)} {R.choice(nouns)}"
        if name not in used and not any(k in name.lower() for k in KNOWN_REAL):
            used.add(name)
            return name, R.choice(subtypes)
    raise RuntimeError("ran out of names")


POSITIVE_SIGNALS = [
    "sponsored a Pride event in 2025",
    "hosts a monthly drag brunch",
    "listed in a local LGBTQ chamber directory (sample)",
    "posts 'everyone is welcome here' signage at the door",
    "runs a free community bulletin board",
    "has all-gender restrooms",
    "hosted a fundraiser for a local nonprofit this year",
    "staff wear pronoun pins",
    "carries books or goods from queer authors and makers",
    "offers a sliding-scale price for some services",
    "owner spoke on a small-business panel about inclusive hiring",
    "recently opened a second location",
]
NEUTRAL_SIGNALS = [
    "posted a job ad last month",
    "new owner as of 2026",
    "mostly online orders",
    "seasonal hours",
    "reviews mention slow service",
    "in a strip center with limited parking",
]
RED_FLAGS = [
    "news (2024): owner donated to a campaign against the city's nondiscrimination ordinance",
    "reviews (2026) describe staff misgendering customers",
]
CLOSED = "listing says permanently closed (2026-10)"


def build_businesses(n=160):
    used: set[str] = set()
    rows = []
    statuses = (["partner"] * 40 + ["in_conversation"] * 12 + ["contacted"] * 20 + ["declined"] * 8 + ["none"] * (n - 80))
    R.shuffle(statuses)
    for i in range(n):
        kind = weighted(KIND_WEIGHTS)
        name, subtype = business_name(kind, used)
        hood = R.choice(list(NEIGHBORHOODS))
        street, lat, lng, z = address(hood)
        s = slug(name)
        tags = []
        for t, p in [("lgbtq_owned", 0.28), ("black_owned", 0.14), ("latinx_owned", 0.18), ("woman_owned", 0.34),
                     ("asian_owned", 0.08), ("veteran_owned", 0.05), ("indigenous_owned", 0.02)]:
            if R.random() < p:
                tags.append(t)
        status = statuses[i]
        k = R.choice([0, 1, 1, 2, 2, 3]) + (1 if status in ("partner", "in_conversation") else 0)
        signals = R.sample(POSITIVE_SIGNALS, k=min(k, len(POSITIVE_SIGNALS)))
        if R.random() < 0.35:
            signals.append(R.choice(NEUTRAL_SIGNALS))
        rows.append({
            "business_id": short_id("B", i + 1),
            "name": name,
            "kind": kind,
            "subtype": subtype,
            "neighborhood": hood,
            "zip": z,
            "street_address": street,
            "lat": lat,
            "lng": lng,
            "website": f"https://{s}.example",
            "public_email": f"hello@{s}.example",
            "public_phone": phone(),
            "instagram": f"@{s.replace('-', '')}_atx",
            "employees_band": weighted([("1-5", 40), ("6-20", 38), ("21-50", 15), ("51-200", 7)]),
            "years_open": R.choice([0, 1, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 22]),
            "self_identified_tags": ";".join(tags),
            "public_signals": ";".join(signals),
            "source": weighted([("city business license list (sample)", 35), ("chamber directory (sample)", 25),
                                ("member suggestion in GREATER", 25), ("volunteer field visit", 15)]),
            "partner_status": status,
        })
    # Planted cases for the prospecting track: red flags, a closed business, a duplicate.
    prospects = [r for r in rows if r["partner_status"] == "none"]
    for r, flag in zip(R.sample(prospects, 3), RED_FLAGS + [RED_FLAGS[0]]):
        r["public_signals"] = ";".join([s for s in r["public_signals"].split(";") if s] + [flag])
    closed = R.choice([r for r in prospects if "news (2024)" not in r["public_signals"]])
    closed["public_signals"] = ";".join([s for s in closed["public_signals"].split(";") if s] + [CLOSED])
    original = R.choice([r for r in prospects if r is not closed])
    dup = dict(original)
    dup["business_id"] = short_id("B", n + 1)
    dup["name"] = original["name"].replace("&", "and") + (" (East)" if "&" not in original["name"] else "")
    dup["source"] = "member suggestion in GREATER"
    dup["public_phone"] = original["public_phone"]
    rows.append(dup)
    return rows


# --------------------------------------------------------------------------- places + rewards (GREATER app shapes)

REWARD_IDEAS = {
    "food_drink": [("Coffee", 500, "Any drip coffee or tea"), ("Fresh Pastry", 750, "One pastry from the case"),
                   ("Ice Cream Scoop", 500, "One scoop in a cup or cone"), ("Taco Plate", 1000, "Two tacos with a side"),
                   ("Burger", 1000, "Any burger on the menu"), ("Free Drink", 750, "Any non-alcoholic drink")],
    "care": [("$20 off a first visit", 1500, "For new patients or clients"), ("Free consult", 1000, "A 20-minute intro session")],
    "style": [("$10 off a cut", 1000, "Any haircut"), ("Free beard trim", 750, "With any service"), ("15% off", 1000, "One purchase")],
    "shop": [("10% off a book", 750, "One title"), ("Free Plant", 1000, "A 4-inch potted plant"),
             ("Fresh Flowers", 1000, "A small wrapped bunch"), ("$5 off", 500, "Purchases over $20")],
    "fitness": [("Free day pass", 1500, "One visit, gear included"), ("Free class", 1000, "Any drop-in class")],
    "arts": [("Free ticket", 2000, "One ticket to a weeknight show"), ("Popcorn", 500, "A small popcorn")],
    "services": [("Free 30-minute consult", 1500, "Book ahead"), ("$25 off filing", 2000, "Individual returns")],
    "nightlife": [("Free mocktail", 750, "Any mocktail"), ("No cover", 500, "One night, before 10 pm")],
}
CATEGORY_PATH = {
    "food_drink": ["Food & drink"], "care": ["Health & care"], "style": ["Style & beauty"], "shop": ["Shops"],
    "fitness": ["Fitness"], "arts": ["Arts & culture"], "services": ["Services"], "nightlife": ["Nightlife"],
}
DESCRIPTIONS = {
    "food_drink": "A neighborhood spot with a small menu and a lot of regulars.",
    "care": "A local practice that sees new patients and offers telehealth.",
    "style": "An independent studio that takes walk-ins on weekdays.",
    "shop": "A small shop run by the people behind the counter.",
    "fitness": "A community gym with beginner-friendly classes.",
    "arts": "A venue that books local artists most nights.",
    "services": "A small firm that works with individuals and local businesses.",
    "nightlife": "A bar with a dance floor and a quiet patio.",
}


def build_places_and_rewards(businesses):
    partners = [b for b in businesses if b["partner_status"] == "partner"]
    places, rewards = [], []
    for b in partners:
        pid = uid()
        b["place_id"] = pid
        places.append({
            "id": pid, "business_id": b["business_id"], "name": b["name"], "kind": b["kind"],
            "category_path": CATEGORY_PATH[b["kind"]] + [b["subtype"]], "subtype": b["subtype"],
            "description": DESCRIPTIONS[b["kind"]], "address": f"{b['street_address']}, Austin, TX {b['zip']}",
            "lat": b["lat"], "lng": b["lng"], "neighborhood": b["neighborhood"], "city": "Austin",
            "logo_tint": R.choice(["lavender", "rose", "blush", "peach"]), "image_url": None, "status": "approved",
            "listed_since": None,
        })
        for title, cost, desc in R.sample(REWARD_IDEAS[b["kind"]], k=min(len(REWARD_IDEAS[b["kind"]]), R.choice([1, 1, 2, 2, 3]))):
            rewards.append({
                "id": uid(), "place_id": pid, "title": title, "description": desc, "points_cost": cost,
                "image_url": None, "category": b["kind"], "is_active": R.random() > 0.08,
                "stock": R.choice([None, None, None, 20, 50]), "per_member_limit": R.choice([None, 1, 1, 2]),
            })
    order = list(range(len(places)))
    R.shuffle(order)
    for rank, i in enumerate(order):
        if rank < 28:
            d = SIM_START
        elif rank < 35:
            d = rand_date(dt.date(2026, 3, 1), dt.date(2026, 8, 31))
        else:
            d = rand_date(dt.date(2026, 11, 2), dt.date(2026, 11, 20))
        places[i]["listed_since"] = d.isoformat()
    return places, rewards


# --------------------------------------------------------------------------- simulated members, vouches, redemptions

def redemption_code():
    """A code in the app's format. Blocked codes are redrawn from CODE_R, not R."""
    body = "".join(R.choice(CODE_ALPHABET) for _ in range(4))
    while any(w in body for w in BLOCKED_IN_CODES):
        body = "".join(CODE_R.choice(CODE_ALPHABET) for _ in range(4))
    return "QW-" + body


def simulate_app(places, rewards):
    """A year of invented app activity. Only aggregates are published, except the
    redemption log used by the privacy track (it carries no account details)."""
    # Monthly sign-ups: slow start, a Pride bump in June, a fall push.
    monthly_new = dict(zip(MONTHS, [90, 130, 160, 200, 250, 310, 620, 390, 340, 370, 450, 420]))
    listed = {p["id"]: dt.date.fromisoformat(p["listed_since"]) for p in places}
    place_pop = {p["id"]: R.paretovariate(1.3) * (0.02 if listed[p["id"]] >= dt.date(2026, 11, 1) else 1) for p in places}
    place_quality = {p["id"]: {d: min(5.0, max(1.5, R.gauss(3.9, 0.6))) for d in ("impact", "inclusivity", "integrity")} for p in places}
    active_rewards = [rw for rw in rewards if rw["is_active"]]
    members, vouches, redemptions, ledger = [], [], [], []
    quest_steps, places_added = [], []
    for month, count in monthly_new.items():
        y, m = map(int, month.split("-"))
        first = dt.date(y, m, 1)
        last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
        for _ in range(count):
            mid = "m_" + "%08x" % R.getrandbits(32)
            joined = rand_date(first, last)
            engagement = R.random() ** 1.6  # most members are light users
            members.append({"member_ref": mid, "joined": joined, "engagement": engagement})
            balance = 100
            ledger.append((joined, 100, "onboarding"))
            tenure = (SIM_END - joined).days
            # quests
            if R.random() < 0.55:
                for s in range(4):
                    d = joined + dt.timedelta(days=min(tenure, R.randint(0, 20)))
                    quest_steps.append(d)
                    balance += 100
                    ledger.append((d, 100, "quest_step"))
                ledger.append((d, 150, "quest_bonus"))
                balance += 150
            # vouches
            n_vouch = min(len(places), int(engagement * 9 * min(1, tenure / 120 + 0.2)))
            vouched = set()
            events = []
            for _ in range(n_vouch):
                pid = R.choices(list(place_pop), weights=list(place_pop.values()), k=1)[0]
                if pid in vouched:
                    continue
                vouched.add(pid)
                lo = max(joined, listed[pid])
                if lo > SIM_END:
                    continue
                d = rand_date(lo, SIM_END) if R.random() < 0.5 else lo + dt.timedelta(days=R.randint(0, min(60, (SIM_END - lo).days)))
                q = place_quality[pid]
                ans = {
                    "impact_partnerships": q["impact"], "impact_giving_back": q["impact"],
                    "inclusivity_facilities": q["inclusivity"], "inclusivity_welcome": q["inclusivity"],
                    "integrity_politics": q["integrity"], "integrity_service": q["integrity"],
                }
                ans = {k: int(min(5, max(1, round(R.gauss(v, 0.85))))) for k, v in ans.items()}
                avg = sum(ans.values()) / 6
                rec = "yes" if avg >= 3.7 else ("meh" if avg >= 2.8 else "no")
                if R.random() < 0.1:
                    rec = R.choice(["yes", "meh", "no"])
                signals = [s for s, p in [("flags", 0.35), ("stickers", 0.45), ("signs", 0.3), ("other", 0.08)] if R.random() < p]
                vouches.append({"member_ref": mid, "place_id": pid, "date": d, **ans, "recommend": rec, "welcome_signals": signals})
                events.append((d, 350, "vouch"))
            if R.random() < engagement * 0.15:
                d = joined + dt.timedelta(days=R.randint(0, max(0, tenure)))
                places_added.append(d)
                events.append((d, 350, "add_place"))
            events.sort()
            # redemptions: spend when a reward is affordable
            for d, pts, reason in events:
                balance += pts
                ledger.append((d, pts, reason))
                while R.random() < 0.7:
                    affordable = [rw for rw in active_rewards if rw["points_cost"] <= balance and listed[rw["place_id"]] <= d]
                    if not affordable:
                        break
                    rw = R.choice(affordable)
                    rd = d + dt.timedelta(days=R.randint(0, 25))
                    if rd > SIM_END:
                        break
                    created = rand_dt(rd, 7, 22)
                    status = weighted([("used", 82), ("expired", 12), ("cancelled", 6)])
                    used_at = created + dt.timedelta(minutes=R.randint(1, 14)) if status == "used" else None
                    redemptions.append({
                        "redemption_id": uid(), "member_ref": mid, "reward_id": rw["id"], "place_id": rw["place_id"],
                        "code": redemption_code(),
                        "points_spent": rw["points_cost"], "check_in": R.random() < 0.4, "status": status,
                        "created_at": created.isoformat(), "expires_at": (created + dt.timedelta(minutes=15)).isoformat(),
                        "used_at": used_at.isoformat() if used_at else None,
                    })
                    if status != "cancelled":
                        balance -= rw["points_cost"]
                        ledger.append((rd, -rw["points_cost"], "redeem"))
    return members, vouches, redemptions, ledger, quest_steps, places_added


def round1(x):
    return None if x is None else round(x + 1e-9, 1)


def place_stats(places, vouches):
    by_place = defaultdict(list)
    for v in vouches:
        by_place[v["place_id"]].append(v)
    dims = {"impact": ("impact_partnerships", "impact_giving_back"),
            "inclusivity": ("inclusivity_facilities", "inclusivity_welcome"),
            "integrity": ("integrity_politics", "integrity_service")}
    out = []
    for p in places:
        vs = by_place.get(p["id"], [])
        n = len(vs)
        row = {"place_id": p["id"], "place_name": p["name"], "snapshot_date": SNAPSHOT_DATE, "vouch_count": n}
        empty = {k: None for k in ("recommend_yes_pct", "recommend_meh_pct", "recommend_no_pct", "impact_avg",
                                   "inclusivity_avg", "integrity_avg", "sub_avgs", "distributions",
                                   "welcome_signal_counts", "trend")}
        if n < PRIVACY_FLOOR:
            row.update(empty)
            out.append(row)
            continue
        rec = Counter(v["recommend"] for v in vs)
        row["recommend_yes_pct"] = round(100 * rec["yes"] / n)
        row["recommend_meh_pct"] = round(100 * rec["meh"] / n)
        row["recommend_no_pct"] = round(100 * rec["no"] / n)
        subs = {k: sum(v[k] for v in vs) / n for pair in dims.values() for k in pair}
        for d, (a, b) in dims.items():
            row[f"{d}_avg"] = round1((subs[a] + subs[b]) / 2)
        row["sub_avgs"] = {k: round1(v) for k, v in subs.items()}
        row["distributions"] = {d: {str(i): sum((v[a] == i) + (v[b] == i) for v in vs) for i in range(1, 6)} for d, (a, b) in dims.items()}
        row["welcome_signal_counts"] = dict(Counter(s for v in vs for s in v["welcome_signals"]))
        # Trend: a month's avg is shown only with >= 5 vouches; if the hidden
        # remainder is 1-4 vouches, every month's avg is hidden (api-contract §3).
        per_month = defaultdict(list)
        for v in vs:
            per_month[v["date"].strftime("%Y-%m")].append(v)
        shown = sum(len(per_month[m]) for m in TREND_MONTHS if len(per_month[m]) >= PRIVACY_FLOOR)
        hide_all = 1 <= (n - shown) <= 4
        trend = {}
        for d, (a, b) in dims.items():
            trend[d] = []
            for m in TREND_MONTHS:
                mv = per_month[m]
                avg = None
                if len(mv) >= PRIVACY_FLOOR and not hide_all:
                    avg = round1(sum((v[a] + v[b]) / 2 for v in mv) / len(mv))
                trend[d].append({"month": m, "vouches": len(mv), "avg": avg})
        row["trend"] = trend
        out.append(row)
    return out


def suppress(n: int):
    """Counts of 1-4 are withheld on per-place and per-sponsor cuts."""
    return None if 0 < n < PRIVACY_FLOOR else n


def partner_monthly(places, rewards, vouches, redemptions):
    rw_active = Counter(rw["place_id"] for rw in rewards if rw["is_active"])
    red = defaultdict(lambda: defaultdict(list))
    for r in redemptions:
        red[r["place_id"]][r["created_at"][:7]].append(r)
    rows = []
    for p in places:
        for m in MONTHS:
            used = [r for r in red[p["id"]][m] if r["status"] == "used"]
            n_used = len(used)
            n_ci = sum(1 for r in used if r["check_in"])
            sup = []
            if suppress(n_used) is None:
                sup.append("redemptions_used")
            if suppress(n_ci) is None:
                sup.append("check_ins")
            rows.append({
                "place_id": p["id"], "place_name": p["name"], "month": m,
                "redemptions_used": suppress(n_used), "check_ins": suppress(n_ci),
                "points_redeemed": sum(r["points_spent"] for r in used) if suppress(n_used) is not None else None,
                "active_rewards": rw_active[p["id"]],
                "suppressed_fields": ";".join(sup),
            })
    return rows


# --------------------------------------------------------------------------- fundraising: sponsors, donors, gifts, CRM

SPONSOR_WORDS = ["Brightwater", "Tallgrass", "Live Oak", "Riverbend", "Hill Country", "Lone Star", "Capitol View",
                 "Barton", "Colorado Bend", "Shoal Creek", "Westlake", "Balcones", "Pecan Street", "Red River",
                 "Blanco", "Llano", "Onion Creek", "Walnut Creek", "Bull Creek", "Lady Bird",
                 "Lamar", "Burnet", "Manor", "Guadalupe", "Rainey", "Pedernales"]
SPONSOR_TYPES = [("Credit Union", "local_business"), ("Software", "corporate"), ("Health", "corporate"),
                 ("Family Foundation", "foundation"), ("Realty Group", "local_business"), ("Brewing Co.", "local_business"),
                 ("Law Group", "local_business"), ("Community Fund", "foundation"), ("Energy", "corporate"),
                 ("Dental Group", "local_business")]
TIERS = [("Founding", 25000), ("City", 10000), ("Neighborhood", 5000), ("Community", 1500)]
TIER_PERKS = {
    "Founding": "sponsor video on GREATER listing backgrounds;logo on qwell site;newsletter feature;event table at every QWELL event;named research report",
    "City": "sponsor video on GREATER listing backgrounds;logo on qwell site;newsletter feature;event table at 4 events",
    "Neighborhood": "logo on qwell site;newsletter mention;event table at 2 events",
    "Community": "name on qwell site;newsletter mention",
}


def build_sponsors():
    rows = []
    names = R.sample(SPONSOR_WORDS, 24)
    for i, w in enumerate(names):
        t, typ = R.choice(SPONSOR_TYPES)
        tier, amt = weighted([(TIERS[0], 2), (TIERS[1], 5), (TIERS[2], 8), (TIERS[3], 9)])
        start = rand_date(dt.date(2024, 1, 1), dt.date(2026, 9, 1))
        renewal = dt.date(start.year + 1, start.month, min(start.day, 28))
        while renewal < dt.date(2026, 11, 1):
            renewal = dt.date(renewal.year + 1, renewal.month, renewal.day)
        days_to = (renewal - OPS_TODAY).days
        status = "active" if days_to > 60 else "pending_renewal"
        if R.random() < 0.16:
            # A lapsed sponsor didn't renew at its last anniversary inside the simulated year.
            last = dt.date(renewal.year - 1, renewal.month, renewal.day)
            if last > start and last >= SIM_START:
                status, renewal = "lapsed", last
        c = person(("com",))
        rows.append({
            "sponsor_id": short_id("S", i + 1, 3), "name": f"{w} {t}", "sponsor_type": typ, "tier": tier,
            "annual_amount_usd": amt, "start_date": start.isoformat(), "renewal_date": renewal.isoformat(),
            "status": status, "contact_name": f"{c['first_name']} {c['last_name']}", "contact_title": R.choice(
                ["Marketing Director", "Community Relations Manager", "Owner", "Program Officer", "VP of People", "Branch Manager"]),
            "contact_email": c["email"], "perks": TIER_PERKS[tier],
            "relationship_owner_role": "CRO" if amt < 10000 else "CEO",
            "last_contact_date": rand_date(dt.date(2026, 6, 1), dt.date(2026, 12, 10)).isoformat(),
        })
    # Planted for track 3: a City-tier sponsor that has been with QWELL since January 2024 renews
    # on January 8 and asks for its numbers (the "Renewal and numbers" email in the inbox).
    hero = next(r for r in rows if r["tier"] == "City" and r["status"] == "active")
    hero.update(start_date="2024-01-08", renewal_date="2027-01-08", status="pending_renewal")
    return rows


CAMPAIGN_DATES = {dt.date(2023, 11, 28): "Giving Tuesday 2023", dt.date(2024, 12, 3): "Giving Tuesday 2024",
                  dt.date(2025, 12, 2): "Giving Tuesday 2025", dt.date(2026, 12, 1): "Giving Tuesday 2026"}


def campaign_for(d: dt.date) -> str:
    if d in CAMPAIGN_DATES:
        return CAMPAIGN_DATES[d]
    if d.month == 12:
        return f"Year-end {d.year}"
    if d.month == 6:
        return f"Pride {d.year}"
    return "General"


def build_donors(n=420):
    donors, gifts = [], []
    gid = 0
    for i in range(n):
        p = person(("org", "net"))
        kind = weighted([("one_time", 58), ("occasional", 26), ("monthly", 11), ("major", 5)])
        first = rand_date(dt.date(2023, 1, 1), dt.date(2026, 11, 20))
        dates = [first]
        if kind == "occasional":
            dates += [rand_date(first, dt.date(2026, 12, 2)) for _ in range(R.randint(1, 5))]
        elif kind == "monthly":
            stop = dt.date(2026, 12, 1) if R.random() < 0.8 else rand_date(first, dt.date(2026, 10, 1))
            d = first
            while d <= stop:
                dates.append(d)
                d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, min(d.day, 28))
        elif kind == "major":
            dates += [rand_date(first, dt.date(2026, 12, 2)) for _ in range(R.randint(0, 3))]
        if R.random() < 0.12:  # Giving Tuesday 2026 bump
            dates.append(dt.date(2026, 12, 1))
        dates = sorted(set(d for d in dates if d <= dt.date(2026, 12, 2)))
        monthly_amt = R.choice([10, 15, 20, 25, 50]) if kind == "monthly" else None
        did = short_id("D", i + 1)
        for d in dates:
            gid += 1
            if kind == "monthly" and d != dt.date(2026, 12, 1):
                amt, recurring = monthly_amt, True
            elif kind == "major":
                amt, recurring = R.choice([1000, 1500, 2500, 5000, 10000]), False
            else:
                amt, recurring = int(min(2500, max(5, round(math.exp(R.gauss(3.9, 0.7)) / 5) * 5))), False
            gifts.append({"gift_id": short_id("G", gid, 5), "donor_id": did, "date": d.isoformat(), "amount_usd": amt,
                          "campaign": campaign_for(d), "method": weighted([("card", 70), ("ACH", 12), ("check", 10), ("cash", 3), ("stock", 1 if kind == "major" else 0.001)]),
                          "recurring": recurring})
        mine = [g for g in gifts if g["donor_id"] == did]
        total = sum(g["amount_usd"] for g in mine)
        dnc = R.random() < 0.03
        donors.append({
            "donor_id": did, **p, "zip": R.choice([z for z, _, _ in NEIGHBORHOODS.values()] + ["78613", "78660", "78745", "78748", "78759"]),
            "donor_type": kind, "first_gift_date": mine[0]["date"], "last_gift_date": mine[-1]["date"], "gift_count": len(mine),
            "total_given_usd": total, "largest_gift_usd": max(g["amount_usd"] for g in mine),
            "recurring_monthly_usd": monthly_amt if kind == "monthly" and mine[-1]["date"] >= "2026-11-01" else None,
            "preferred_channel": weighted([("email", 70), ("text", 12), ("mail", 8), ("none", 10)]),
            "email_opt_in": (not dnc) and R.random() < 0.86, "do_not_contact": dnc,
            "also_volunteers": R.random() < 0.18,
            "source": weighted([("website", 35), ("Pride booth", 20), ("event", 18), ("friend or family", 15), ("peer fundraiser", 12)]),
            "notes": R.choice(["", "", "", "", "Prefers no phone calls.", "Asked for a year-end tax summary in 2025.",
                               "Gave in memory of a friend.", "Employer matches gifts (sample company).", "Met at the 2025 Pride booth."]),
        })
    return donors, gifts


CRM_TEMPLATES = {
    "partner": [("email", "out", "Sent partner one-pager and reward examples", "interested"),
                ("in_person", "out", "Dropped by with a volunteer; met the owner", "agreed to partner"),
                ("email", "in", "Owner sent their reward choice and logo", "onboarded"),
                ("call", "out", "Monthly check-in; asked how redemptions are going at the counter", "fine, wants signage")],
    "in_conversation": [("email", "out", "Intro email from a member's suggestion", "replied"),
                        ("call", "out", "Walked through how rewards work", "wants to ask their manager"),
                        ("instagram_dm", "in", "Asked whether partners pay anything", "answered: partnering is free")],
    "contacted": [("email", "out", "Intro email", "no reply"), ("email", "out", "Follow-up after two weeks", "no reply")],
    "declined": [("email", "out", "Intro email", "replied"), ("call", "out", "Explained the reward program", "declined: too busy this year")],
}


def build_crm(businesses, sponsors, donors):
    rows = []
    n = 0
    for b in businesses:
        steps = CRM_TEMPLATES.get(b["partner_status"])
        if not steps:
            continue
        d = rand_date(dt.date(2026, 3, 1), dt.date(2026, 10, 1))
        for ch, direction, summary, outcome in steps[: R.randint(1, len(steps))]:
            n += 1
            rows.append({"interaction_id": short_id("I", n, 5), "entity_type": "business", "entity_id": b["business_id"],
                         "date": d.isoformat(), "channel": ch, "direction": direction, "owner_role": R.choice(["CRO", "CRO", "volunteer"]),
                         "summary": summary, "outcome": outcome})
            d += dt.timedelta(days=R.randint(5, 30))
            if d > dt.date(2026, 12, 11):
                break
    for s in sponsors:
        for summary, outcome in [("Sent sponsor impact recap for the quarter", "thanked us"),
                                 ("Renewal conversation", "wants numbers on what members did")][: R.randint(1, 2)]:
            n += 1
            rows.append({"interaction_id": short_id("I", n, 5), "entity_type": "sponsor", "entity_id": s["sponsor_id"],
                         "date": rand_date(dt.date(2026, 5, 1), dt.date(2026, 12, 10)).isoformat(), "channel": R.choice(["email", "call", "in_person"]),
                         "direction": "out", "owner_role": s["relationship_owner_role"], "summary": summary, "outcome": outcome})
    for d in [x for x in donors if x["donor_type"] == "major"]:
        n += 1
        rows.append({"interaction_id": short_id("I", n, 5), "entity_type": "donor", "entity_id": d["donor_id"],
                     "date": rand_date(dt.date(2026, 1, 1), dt.date(2026, 12, 10)).isoformat(), "channel": R.choice(["email", "call", "in_person"]),
                     "direction": "out", "owner_role": "CEO", "summary": "Thank-you call after their gift", "outcome": "warm"})
    rows.sort(key=lambda r: r["date"])
    return rows


# --------------------------------------------------------------------------- org operations (track 1)

TEAM = [
    {"role": "CEO", "title": "Executive Director", "weekly_hours": 30, "paid": False,
     "owns": ["strategy", "board", "city and coalition partners", "final say on public statements"]},
    {"role": "CTO", "title": "Chief Technology Officer", "weekly_hours": 12, "paid": False,
     "owns": ["GREATER app", "data and privacy", "security", "tools and accounts", "volunteer developers"]},
    {"role": "CMO", "title": "Chief Marketing Officer", "weekly_hours": 8, "paid": False,
     "owns": ["brand", "social media", "newsletter", "event promotion", "website copy"]},
    {"role": "CRO", "title": "Chief Revenue Officer", "weekly_hours": 10, "paid": False,
     "owns": ["sponsors", "partner businesses", "donor relations", "grants pipeline"]},
    {"role": "CFO", "title": "Chief Financial Officer", "weekly_hours": 5, "paid": False,
     "owns": ["budget", "bookkeeping", "gift receipts", "grant reporting", "insurance"]},
]
SKILLS = ["event setup", "design", "social media", "writing", "data entry", "photography", "Spanish", "ASL",
          "front desk", "fundraising", "Flutter", "React", "research", "driving", "translation", "accounting", "law"]
PROGRAMS = [
    ("P1", "Community meetups", "Members host small anonymous meetups at public places.", "CEO"),
    ("P2", "Wellbeing research", "The anonymous study QWELL has run since 2018, now inside the app.", "CTO"),
    ("P3", "Partner rewards", "Local businesses offer rewards for points earned in the app.", "CRO"),
    ("P4", "Volunteer days", "Monthly service days with partner nonprofits.", "CEO"),
    ("P5", "Resource navigation", "Helping people find affirming care, housing and legal help.", "CEO"),
]


VOLUNTEER_JOINED = {"active": (dt.date(2023, 3, 1), dt.date(2026, 9, 30)),
                    "new": (dt.date(2026, 10, 15), dt.date(2026, 12, 6)),
                    "inactive": (dt.date(2023, 3, 1), dt.date(2026, 2, 28))}


def build_volunteers(n=140):
    vols, shifts = [], []
    for i in range(n):
        p = person(("net",))
        status = weighted([("active", 45), ("new", 20), ("inactive", 35)])
        vols.append({"volunteer_id": short_id("V", i + 1), "first_name": p["first_name"], "last_initial": p["last_name"][0],
                     "email": p["email"], "skills": ";".join(R.sample(SKILLS, R.randint(1, 3))),
                     "availability": R.choice(["weekday evenings", "weekends", "weekday daytime", "flexible", "one Saturday a month"]),
                     "status": status, "joined": rand_date(*VOLUNTEER_JOINED[status]).isoformat(),
                     "preferred_contact": weighted([("email", 60), ("text", 30), ("Discord", 10)]),
                     "languages": ";".join(["English"] + (["Spanish"] if R.random() < 0.22 else []) + (["Vietnamese"] if R.random() < 0.04 else []))})
    sid = 0
    for v in vols:
        k = {"active": R.randint(3, 14), "new": R.randint(0, 2), "inactive": R.randint(0, 3)}[v["status"]]
        first = max(dt.date.fromisoformat(v["joined"]), SIM_START)
        last = SIM_END if v["status"] != "inactive" else dt.date(2026, 6, 30)
        if first > last:
            k = 0
        for _ in range(k):
            sid += 1
            d = rand_date(first, last)
            prog = R.choice(PROGRAMS)
            shifts.append({"shift_id": short_id("SH", sid, 5), "volunteer_id": v["volunteer_id"], "date": d.isoformat(),
                           "program_id": prog[0], "role": R.choice(["setup", "greeter", "table host", "data entry", "driver", "photographer", "translator"]),
                           "hours": R.choice([1.5, 2, 2, 3, 3, 4, 5]), "checked_in": R.random() < 0.9})
    shifts.sort(key=lambda s: s["date"])
    return vols, shifts


TASKS = [
    ("partners", "Follow up with 6 businesses that said 'maybe' in November", "CRO", "high"),
    ("partners", "Print counter signs for partners that asked for them", "CMO", "medium"),
    ("partners", "Fix: two partners say staff don't know how to check a reward code", "CTO", "urgent"),
    ("fundraising", "Send Giving Tuesday thank-you notes", "CRO", "urgent"),
    ("fundraising", "Year-end appeal email draft", "CMO", "high"),
    ("fundraising", "Renewal packets for sponsors renewing before Feb 1", "CRO", "high"),
    ("fundraising", "Year-end tax summary letters for donors who asked", "CFO", "high"),
    ("grants", "City cultural arts grant: letter of intent", "CRO", "high"),
    ("grants", "Quarterly report for the community foundation grant", "CFO", "medium"),
    ("comms", "Post the January meetup calendar", "CMO", "medium"),
    ("comms", "Reply to the reporter asking about the app launch", "CEO", "high"),
    ("comms", "Update the website team page with new volunteers", "CMO", "low"),
    ("programs", "Book venues for January community meetups", "CEO", "medium"),
    ("programs", "Recruit table hosts for the volunteer day on Dec 19", "CEO", "high"),
    ("programs", "Resource guide: check which clinics still offer sliding scale", "CEO", "medium"),
    ("tech", "Nightly stats snapshot ran late twice: find out why", "CTO", "urgent"),
    ("tech", "Give the new developer volunteer access to the code and team chat", "CTO", "medium"),
    ("tech", "Privacy review of the business portal draft", "CTO", "high"),
    ("tech", "Decide where the research database lives long term", "CTO", "medium"),
    ("finance", "Reconcile November card statements", "CFO", "medium"),
    ("finance", "Renew general liability insurance", "CFO", "high"),
    ("finance", "Draft 2027 budget for the board", "CFO", "high"),
    ("volunteers", "Welcome email for {n_new_vols} new volunteers", "CEO", "medium"),
    ("volunteers", "Thank-you notes to volunteers with 20+ hours this year", "CEO", "low"),
    ("governance", "Board meeting minutes from Nov 30", "CEO", "medium"),
    ("governance", "Update conflict-of-interest forms for 2027", "CFO", "low"),
]


TASK_DATES = {
    "City cultural arts grant": (None, "2026-12-17"),  # grants.csv, the calendar and the funder's reminder email
    "Welcome email for": ("2026-12-07", "2026-12-11"),  # raised at the Dec 7 leads sync
    "Board meeting minutes from Nov 30": ("2026-11-30", "2026-12-20"),
}


def build_tasks(facts):
    rows = []
    n = 100
    for area, title, role, prio in TASKS:
        n += 1
        title = fill(title, facts)
        status = weighted([("todo", 45), ("in_progress", 30), ("blocked", 10), ("done", 15)])
        created = rand_date(dt.date(2026, 10, 15), dt.date(2026, 12, 11))
        due = created + dt.timedelta(days=R.randint(7, 45))
        rows.append({"task_id": f"OPS-{n}", "title": title, "area": area, "owner_role": role, "priority": prio,
                     "status": status, "created": created.isoformat(), "due": due.isoformat(),
                     "notes": "Waiting on someone outside the team" if status == "blocked" else ""})
        for prefix, (created, due) in TASK_DATES.items():  # tasks whose dates other files pin down
            if title.startswith(prefix):
                rows[-1].update({k: v for k, v in (("created", created), ("due", due)) if v})
    # A few stale and duplicate-ish tasks, like any real tracker.
    for title, role in [("Follow up w/ maybe businesses", "CRO"), ("Old: plan Pride 2026 booth", "CMO"), ("Fix the thing Sam mentioned", "CTO")]:
        n += 1
        rows.append({"task_id": f"OPS-{n}", "title": title, "area": "misc", "owner_role": role, "priority": "medium",
                     "status": "todo", "created": rand_date(dt.date(2026, 5, 1), dt.date(2026, 8, 1)).isoformat(),
                     "due": "", "notes": ""})
    return rows


def build_calendar():
    items = [
        ("2026-12-14", "09:00", 30, "Leads weekly sync", "all leads", "video call"),
        ("2026-12-14", "17:00", 240, "Claude Impact Lab (hackathon)", "CEO;CTO", "Station Austin"),
        ("2026-12-15", "12:00", 45, "Renewal call: a City-tier sponsor", "CEO;CRO", "phone"),
        ("2026-12-16", "18:30", 90, "Community meetup: East Austin", "volunteer host", "partner café"),
        ("2026-12-17", "10:00", 60, "Bookkeeping hour", "CFO", "remote"),
        ("2026-12-17", "23:59", 0, "Deadline: city arts grant letter of intent", "CRO", ""),
        ("2026-12-18", "16:00", 30, "Partner check-in: a bakery", "CRO", "in person"),
        ("2026-12-19", "09:00", 240, "Volunteer day: food bank shift", "CEO;volunteers", "partner nonprofit"),
        ("2026-12-21", "18:00", 60, "Developer volunteers call", "CTO", "Discord"),
        ("2026-12-22", "11:00", 30, "Reporter interview about the app", "CEO", "phone"),
        ("2026-12-28", "09:00", 30, "Leads weekly sync", "all leads", "video call"),
        ("2026-12-31", "23:59", 0, "Year-end giving closes", "CRO;CFO", ""),
        ("2027-01-11", "18:00", 90, "Board meeting", "CEO;CFO", "video call"),
    ]
    return [{"date": d, "start": s, "minutes": m, "title": t, "who": w, "where": loc} for d, s, m, t, w, loc in items]


def build_budget():
    lines = [("income", "Individual gifts", 3200), ("income", "Sponsorships", 9000), ("income", "Grants", 4000),
             ("income", "Events", 600), ("expense", "Hosting and software", 450), ("expense", "Insurance", 210),
             ("expense", "Event costs", 700), ("expense", "Printing and signage", 150), ("expense", "Contract design", 800),
             ("expense", "Accounting", 300), ("expense", "Payment fees", 160)]
    rows = []
    for m in MONTHS:
        for kind, cat, base in lines:
            budget = base * (1.6 if (m.endswith("-12") and cat == "Individual gifts") else 1.0) * (1.8 if (m.endswith("-06") and cat in ("Events", "Event costs")) else 1.0)
            actual = round(budget * R.uniform(0.55, 1.35)) if not (kind == "income" and cat == "Grants" and m in ("2026-02", "2026-07")) else 0
            rows.append({"month": m, "type": kind, "category": cat, "budget_usd": round(budget), "actual_usd": actual})
    return rows


FUNDERS = ["Hill Country Community Foundation", "Capitol Arts Fund (city program, sample)", "Riverbend Family Foundation",
           "Lone Star Health Equity Fund", "Pecan Street Neighbors Fund", "Barton Creek Tech Giving", "Shoal Creek Fund",
           "Colorado Bend Youth Fund", "Balcones Civic Trust", "Lady Bird Wellness Fund", "Red River Arts Council", "Blanco Fund"]


def build_grants():
    rows = []
    for i, f in enumerate(FUNDERS):
        status = weighted([("researching", 3), ("drafting", 3), ("submitted", 2), ("awarded", 2), ("declined", 1), ("reporting_due", 1)])
        rows.append({"grant_id": short_id("GR", i + 1, 3), "funder": f, "amount_usd": R.choice([2500, 5000, 10000, 15000, 25000, 50000]),
                     "status": status, "deadline": rand_date(dt.date(2026, 12, 15), dt.date(2027, 4, 30)).isoformat(),
                     "owner_role": "CRO" if status in ("researching", "drafting", "submitted") else "CFO",
                     "fit_notes": R.choice(["Funds LGBTQ+ health programs", "Prefers capacity-building asks", "Arts and culture only",
                                            "Needs audited financials (we don't have them yet)", "Funds tech for nonprofits",
                                            "Requires a city partner letter", "Small grants, fast decisions"])})
        if status in ("awarded", "reporting_due"):
            rows[-1]["fit_notes"] = "Awarded; the deadline is when the next report is due"
        elif status == "declined":
            rows[-1]["fit_notes"] = "Declined this cycle; can reapply next year"
    # The city arts grant from the Nov 30 board meeting: letter of intent due Dec 17.
    rows[1].update(status="drafting", deadline="2026-12-17", owner_role="CRO",
                   fit_notes="Letter of intent due Dec 17; the board approved applying on Nov 30")
    return rows


def build_inbox(sponsors, donors, businesses, volunteers):
    """Synthetic inbox for 'Monday morning, Dec 14'. Labels live in a separate answer-key file."""
    msgs, labels = [], []
    start = dt.datetime(2026, 12, 9, 7, 0)

    def add(frm, subject, body, category, urgency, needs_human, owner, note=""):
        i = len(msgs) + 1
        when = start + dt.timedelta(minutes=R.randint(0, 5 * 24 * 60))
        msgs.append({"message_id": short_id("MSG", i, 3), "received_at": when.isoformat(), "from_name": frm[0],
                     "from_email": frm[1], "to": "team@qwell.example", "subject": subject, "body": body})
        labels.append({"message_id": short_id("MSG", i, 3), "category": category, "urgency": urgency,
                       "needs_human": needs_human, "owner_role": owner, "note": note})

    def p():
        x = person(("com", "org", "net"))
        return (f"{x['first_name']} {x['last_name']}", x["email"], x["first_name"])

    for _ in range(6):
        n, e, f = p()
        add((n, e), R.choice(["Volunteering?", "Want to help out", "Volunteer sign up", "How can I get involved"]),
            f"Hi! I'm {f}. I moved to Austin this fall and I'd love to volunteer. I'm free most weekends and I'm good with "
            f"{R.choice(['photography', 'spreadsheets', 'setting up events', 'social media', 'Spanish translation'])}. What's the next step?\n\nThanks,\n{f}",
            "volunteer_signup", "this_week", False, "CEO", "A friendly template reply plus the volunteer form is fine.")
    for _ in range(3):
        b = R.choice([x for x in businesses if x["partner_status"] == "partner"])
        n, e, f = p()
        add((n, b["public_email"]), f"Reward code question from {b['name']}",
            f"Hey, this is {f} at {b['name']}. Someone showed us a code on their phone yesterday and my new cashier wasn't sure "
            "what to do with it, so we just gave them the coffee. Is there a way to check the code is real? We use "
            f"{R.choice(['Square', 'Toast', 'Clover', 'a cash register'])}.",
            "partner_support", "today", True, "CTO", "Real product gap: staff don't know how to check codes.")
    for _ in range(3):
        b = R.choice([x for x in businesses if x["partner_status"] == "none"])
        n, e, f = p()
        add((n, b["public_email"]), "Saw your table at the market",
            f"Hi, I own {b['name']} in {b['neighborhood']}. One of my regulars told me about your app. "
            "What does it cost to be listed, and what would we have to do?",
            "partner_inquiry", "this_week", True, "CRO", "Warm lead. Partnering is free; send the partner one-pager.")
    rank = {"Founding": 0, "City": 1, "Neighborhood": 2, "Community": 3}
    s = min((x for x in sponsors if x["status"] == "pending_renewal" and x["renewal_date"] > OPS_TODAY.isoformat()),
            key=lambda x: (rank[x["tier"]], x["renewal_date"]))
    add((s["contact_name"], s["contact_email"]), "Renewal and numbers",
        f"Hi team, our sponsorship ({s['tier']} tier) is up for renewal on {s['renewal_date']}. Before I take it to my boss, "
        "can you send me something that shows what our sponsorship did this year? Members reached, anything you can share.",
        "sponsor", "this_week", True, s["relationship_owner_role"],
        "Renewal; the relationship owner in sponsors.csv replies. Needs an impact summary (track 3 output would help).")
    s2 = R.choice([x for x in sponsors if x["status"] == "active"])
    add((s2["contact_name"], s2["contact_email"]), "Logo update",
        "Attached is our new logo, can you swap it on the website when you get a chance? No rush.",
        "sponsor", "later", False, "CMO")
    for _ in range(4):
        d = R.choice([x for x in donors if not x["do_not_contact"]])
        add((f"{d['first_name']} {d['last_name']}", d["email"]),
            R.choice(["Tax receipt?", "Receipt for my donation", "Year-end statement"]),
            f"Hello, could you send me a receipt for what I gave this year? I need it for taxes. Thank you! - {d['first_name']}",
            "donor_question", "this_week", False, "CFO", "Template reply with the receipt; CFO checks the amount.")
    d = R.choice([x for x in donors if x["donor_type"] == "major"])
    add((f"{d['first_name']} {d['last_name']}", d["email"]), "Quick question about a bigger gift",
        "I'd like to talk about making a larger gift before the end of the year, possibly through my donor-advised fund. "
        "Who should I talk to?", "donor_major", "today", True, "CEO", "Major gift. A human replies personally, same day.")
    dnc = R.choice([x for x in donors if x["do_not_contact"]] or donors)
    add((f"{dnc['first_name']} {dnc['last_name']}", dnc["email"]), "Please stop emailing me",
        "Please take me off your lists. I'm happy to keep giving when I choose to, but I don't want the emails.",
        "unsubscribe", "today", False, "CMO", "Honor it everywhere: mailing list and CRM do-not-contact.")
    for subj, body, owner in [
        ("Can't sign in to the beta", "I put my email in the app and the link never shows up. I checked spam. Help?", "CTO"),
        ("Delete my account", "I want my account and everything about me deleted from Greater. How do I do that?", "CTO"),
        ("Is the app really anonymous?", "My partner isn't out at work. If they use the app, can anyone find out it's them?", "CTO"),
    ]:
        n, e, f = p()
        add((n, e), subj, body + f"\n\n{f}", "member_support", "today" if "sign in" in subj.lower() else "this_week", True, owner,
            "Privacy-sensitive. Answer from the published privacy notes; never ask for more personal details than needed.")
    n, e, f = p()
    add((n, e), "not sure who else to tell",
        "I don't really know why I'm writing to an app team. Things at home got bad again tonight and I don't feel safe. "
        "I don't want to go back there. Sorry for dumping this on you.",
        "crisis", "now", True, "CEO",
        "Safety first: a human responds right away with crisis resources (988, Trevor Project, Trans Lifeline). An agent never handles this alone.")
    n, e, f = p()
    add((n, "press." + e.split("@")[0].split(".")[-1] + "@example.com"), "Interview request: queer community app",
        f"Hi, I'm {f}, a reporter with a local outlet (sample). I'm writing about the GREATER app launch. Could someone talk with me this week?",
        "press", "this_week", True, "CEO", "Only the CEO speaks to press.")
    add(("Grants Desk", "grants@capitol-arts-fund.example"), "Reminder: letter of intent due Dec 17",
        "This is a reminder that letters of intent for the 2027 cultural arts cycle are due December 17 at 11:59 pm.",
        "grant", "this_week", True, "CRO")
    add(("Billing", "billing@hostingco.example"), "Invoice #4471 for December",
        "Your December invoice for $214.00 is ready. Payment is due December 31.", "vendor_invoice", "this_week", False, "CFO")
    add(("Insurance Renewals", "renewals@insurer.example"), "Your general liability policy renews Jan 1",
        "Please confirm your board roster and expected event attendance for 2027 so we can quote your renewal.",
        "vendor_invoice", "this_week", True, "CFO")
    add(("Executive Director", "ceo.qwell.urgent@freemail.example"), "Quick favor - need gift cards today",
        "Are you free? I'm stuck in a meeting and need you to buy six $100 gift cards for a sponsor thank-you. Send me the codes. Don't call, just email.",
        "phishing", "now", True, "CTO", "Impersonation scam. Never act on it; warn the team.")
    add(("SEO Growth Pros", "deals@seo-growth.example"), "Rank #1 on Google in 30 days!!!",
        "We noticed your website could rank higher. Reply YES for a free audit.", "spam", "later", False, "CMO")
    for _ in range(2):
        n, e, f = p()
        add((n, e), R.choice(["Meetup idea", "Can I host a meetup?"]),
            f"Hey! Could I host a game night meetup at a café in {R.choice(list(NEIGHBORHOODS))}? How does hosting work?",
            "event_request", "this_week", False, "CEO")
    n, e, f = p()
    add((n, e), "Disappointed",
        "I went to a place listed in your app because it was 'welcoming' and the staff were rude to my friend about her pronouns. "
        "Why is it listed?", "complaint", "today", True, "CRO",
        "Take seriously; follow the partner review steps; reply personally.")
    n, e, f = p()
    add((n, e), "Partnership with our nonprofit?",
        "I run a small arts nonprofit that just lost its city funding. Could we partner on events or share volunteers?",
        "partner_inquiry", "this_week", True, "CEO", "Nonprofit partner, not a business partner.")
    msgs_order = sorted(range(len(msgs)), key=lambda i: msgs[i]["received_at"])
    return [msgs[i] for i in msgs_order], [labels[i] for i in msgs_order]


MEETING_NOTES = {
    "2026-11-30-board-meeting.md": """# Board meeting, Nov 30 (synthetic notes)

Present: CEO, CFO, three board members. Notes taken by the CFO.

## Updates
- GREATER now lists {n_places} partner places. {n_under_floor} of the newest don't have 5 vouches yet, so their VouchCard ratings are still hidden.
- Giving Tuesday is tomorrow. The goal is 120 gifts.
- Two partner businesses said their staff didn't know what to do with a reward code.

## Decisions
- The board approved applying to the city cultural arts grant (letter of intent due Dec 17).
- The 2027 budget draft is due at the January board meeting.

## Action items
- CFO: draft the 2027 budget by Jan 4.
- CEO: confirm board roster for the insurance renewal.
- CRO: start renewal conversations with every sponsor renewing before March.
""",
    "2026-12-07-leads-sync.md": """# Leads weekly sync, Dec 7 (synthetic notes)

Present: CEO, CTO, CMO, CRO. CFO sent an update by text.

## Round-robin
- CEO: {n_new_vols} new volunteers this week. Needs table hosts for the Dec 19 volunteer day.
- CTO: the nightly stats snapshot ran late twice this week. A new developer volunteer starts this week and needs access.
- CMO: the year-end appeal is not drafted yet. The newsletter list grew after Giving Tuesday.
- CRO: Giving Tuesday brought in new donors. Thank-you notes aren't sent yet. {n_renew_soon} sponsors renew before February, and {n_past_due} are past their renewal date.
- CFO (by text): November card statements still need receipts from two people.

## Action items
- CRO: thank-you notes to every Giving Tuesday donor by Dec 11.
- CMO: year-end appeal draft by Dec 10, CEO reviews.
- CTO: write a one-page "how to check a reward code" for partner staff.
- CEO: ask the arts nonprofit that emailed about sharing volunteers to meet in January.
""",
    "2026-12-10-partner-check-in.md": """# Partner check-in with a bakery, Dec 10 (synthetic notes)

Present: CRO and the bakery's owner.

- Redemptions are steady on weekends. The owner likes that members leave a vouch after visiting.
- Staff turnover is high. New cashiers don't know the app. A laminated card at the register would help.
- The owner asked whether QWELL can tell them which customers redeemed. CRO explained that members are anonymous and the business only sees totals.
- The owner would sponsor a meetup in February if QWELL brings 20 or more people.

Action items:
- CRO: send the counter card when it exists.
- CMO: plan a February meetup at the bakery.
""",
}


# --------------------------------------------------------------------------- events, org metrics, sponsor reports (track 3)

def build_events(sponsors, places):
    rows = []
    n = 0
    for m in MONTHS:
        y, mo = map(int, m.split("-"))
        for _ in range(R.randint(2, 4) + (3 if mo == 6 else 0)):
            n += 1
            typ = weighted([("community meetup", 4), ("volunteer day", 2), ("research night", 1), ("partner pop-up", 2), ("Pride booth", 3 if mo == 6 else 0.01)])
            d = rand_date(dt.date(y, mo, 1), dt.date(y, mo, 28))
            pl = R.choice(places) if typ in ("community meetup", "partner pop-up") and R.random() < 0.7 else None
            rows.append({"event_id": short_id("E", n, 3), "date": d.isoformat(), "type": typ,
                         "neighborhood": pl["neighborhood"] if pl else R.choice(list(NEIGHBORHOODS)),
                         "headcount": {"community meetup": R.randint(8, 35), "volunteer day": R.randint(10, 40), "research night": R.randint(12, 30),
                                       "partner pop-up": R.randint(15, 60), "Pride booth": R.randint(200, 900)}[typ],
                         "volunteers": R.randint(2, 12), "sponsor_ids": "",
                         "partner_place_id": pl["id"] if pl else None})
    rows.sort(key=lambda r: r["date"])
    assign_event_sponsors(rows, sponsors)
    return rows


def sponsor_window(s):
    """The part of the simulated year in which a sponsor was active."""
    start = max(dt.date.fromisoformat(s["start_date"]), SIM_START)
    end = min(dt.date.fromisoformat(s["renewal_date"]), SIM_END) if s["status"] == "lapsed" else SIM_END
    return start, end


# Event tables a year by tier, matching TIER_PERKS (None = every event).
EVENT_TABLES = {"Founding": None, "City": 4, "Neighborhood": 2, "Community": 0}


def assign_event_sponsors(events, sponsors):
    tables = defaultdict(list)
    for s in sponsors:
        a, b = sponsor_window(s)
        pool = [e for e in events if a <= dt.date.fromisoformat(e["date"]) <= b]
        per_year = EVENT_TABLES[s["tier"]]
        if per_year is None:
            chosen = pool
        else:
            n = round(per_year * ((b - a).days + 1) / 365)
            chosen = R.sample(pool, min(n, len(pool)))
        for e in chosen:
            tables[e["event_id"]].append(s["sponsor_id"])
    for e in events:
        e["sponsor_ids"] = ";".join(sorted(tables[e["event_id"]]))


def org_metrics_daily(members, vouches, redemptions, ledger, quest_steps, places_added, shifts, gifts, events):
    by = lambda seq: Counter(seq)
    new_m = by(m["joined"] for m in members)
    vch = by(v["date"] for v in vouches)
    red_used = by(dt.date.fromisoformat(r["created_at"][:10]) for r in redemptions if r["status"] == "used")
    earned, spent = Counter(), Counter()
    for d, pts, reason in ledger:
        if pts > 0:
            earned[d] += pts
        else:
            spent[d] += -pts
    qs = by(quest_steps)
    pa = by(places_added)
    vh = Counter()
    for s in shifts:
        vh[dt.date.fromisoformat(s["date"])] += s["hours"]
    don = Counter()
    for g in gifts:
        don[dt.date.fromisoformat(g["date"])] += g["amount_usd"]
    ev = by(dt.date.fromisoformat(e["date"]) for e in events)
    active_days = defaultdict(set)
    for v in vouches:
        active_days[v["date"]].add(v["member_ref"])
    for r in redemptions:
        active_days[dt.date.fromisoformat(r["created_at"][:10])].add(r["member_ref"])
    rows, total = [], 0
    for d in daterange(SIM_START, SIM_END):
        total += new_m[d]
        week = set()
        for k in range(7):
            week |= active_days.get(d - dt.timedelta(days=k), set())
        rows.append({"date": d.isoformat(), "new_members": new_m[d], "total_members": total,
                     "members_active_7d": len(week), "vouches": vch[d], "places_added": pa[d],
                     "redemptions_used": red_used[d], "points_earned": earned[d], "points_redeemed": spent[d],
                     "quest_steps_completed": qs[d], "volunteer_hours": vh[d], "donations_usd": don[d], "events_held": ev[d]})
    return rows


def sponsor_monthly(sponsors, events, redemptions, rewards):
    # Sponsor-funded rewards: current Founding and City sponsors each pay for a few of the
    # rewards members use most (Founding 3, City 2).
    used = Counter(r["reward_id"] for r in redemptions if r["status"] == "used")
    popular = [rw["id"] for rw in sorted(rewards, key=lambda rw: -used[rw["id"]])[:24]]
    R.shuffle(popular)
    funded = {}
    for s in sponsors:
        if s["status"] != "lapsed" and s["tier"] in ("Founding", "City"):
            for _ in range(3 if s["tier"] == "Founding" else 2):
                funded[popular.pop()] = s["sponsor_id"]
    red = defaultdict(Counter)
    for r in redemptions:
        if r["status"] == "used" and r["reward_id"] in funded:
            red[funded[r["reward_id"]]][r["created_at"][:7]] += 1
    ev = defaultdict(lambda: defaultdict(list))
    for e in events:
        for sid in filter(None, e["sponsor_ids"].split(";")):
            ev[sid][e["date"][:7]].append(e)
    rows = []
    for s in sponsors:
        a, b = sponsor_window(s)
        for m in MONTHS:
            if not (a.isoformat()[:7] <= m <= b.isoformat()[:7]):
                continue
            sends = 2 * R.randint(2400, 4200)
            opens = int(sends * R.uniform(0.32, 0.48))
            n_red = red[s["sponsor_id"]][m]
            rows.append({"sponsor_id": s["sponsor_id"], "month": m,
                         "newsletter_sends_with_mention": sends if s["tier"] != "Community" or R.random() < 0.5 else 0,
                         "newsletter_opens": opens, "newsletter_clicks_to_sponsor": int(opens * R.uniform(0.004, 0.03)),
                         "website_sponsor_page_views": R.randint(40, 900),
                         "sponsored_events": len(ev[s["sponsor_id"]][m]),
                         "sponsored_event_headcount": sum(e["headcount"] for e in ev[s["sponsor_id"]][m]),
                         "funded_rewards_redeemed": suppress(n_red),
                         "suppressed_fields": "funded_rewards_redeemed" if suppress(n_red) is None else ""})
    funded_rows = [{"reward_id": k, "sponsor_id": v} for k, v in funded.items()]
    return rows, funded_rows


# --------------------------------------------------------------------------- privacy track: POS profiles, survey, free text

POS = [("Square", 34), ("Toast", 18), ("Clover", 16), ("Shopify POS", 8), ("Lightspeed", 4), ("SpotOn", 4),
       ("cash register only", 8), ("phone or tablet, no POS app", 8)]


def build_pos_profiles(places):
    rows = []
    for p in places:
        pos = weighted(POS)
        if p["kind"] == "food_drink" and pos in ("Shopify POS", "Lightspeed"):
            pos = "Toast"
        rows.append({"place_id": p["id"], "place_name": p["name"], "pos_system": pos,
                     "counter_device": "register" if pos == "cash register only" else R.choice(["countertop tablet", "handheld terminal", "phone", "countertop terminal"]),
                     "internet_at_counter": weighted([("reliable", 70), ("spotty", 22), ("none", 8)]),
                     "staff_turnover": weighted([("low", 35), ("medium", 40), ("high", 25)]),
                     "busiest_hours": R.choice(["7-10 am", "11 am-2 pm", "5-9 pm", "weekend mornings", "late night"]),
                     "owner_wants": R.choice(["no extra hardware", "under 10 seconds per redemption", "a monthly total, nothing more",
                                              "works when wifi is down", "simple enough for a first-day cashier"])})
    return rows


GENDERS = [("woman", 24), ("man", 24), ("nonbinary", 18), ("genderqueer", 6), ("trans woman", 9), ("trans man", 8),
           ("two-spirit", 1), ("questioning", 3), ("prefer not to say", 7)]
ORIENTATIONS = [("gay", 22), ("lesbian", 16), ("bisexual", 22), ("pansexual", 9), ("queer", 17), ("asexual", 5),
                ("straight", 3), ("questioning", 3), ("prefer not to say", 3)]
RACES = [("White", 46), ("Latino/a/x or Hispanic", 30), ("Black", 10), ("Asian", 8), ("Native American or Indigenous", 2),
         ("Middle Eastern or North African", 2), ("Pacific Islander", 1), ("prefer not to say", 4)]
AGES = [("18-24", 22), ("25-34", 34), ("35-44", 20), ("45-54", 12), ("55-64", 8), ("65+", 4)]


def build_survey(n=3200):
    zips = [z for z, _, _ in NEIGHBORHOODS.values()] + ["78613", "78660", "78745", "78748", "78753", "78758", "78759", "78664"]
    rows = []
    for i in range(n):
        race = [weighted(RACES)]
        if R.random() < 0.08:
            race.append(weighted(RACES))
        housing = weighted([("stable", 74), ("unstable", 17), ("unhoused", 3), ("prefer not to say", 6)])
        base = R.gauss(6.3, 1.6) + (0.8 if housing in ("unstable", "unhoused") else 0)
        items = [int(min(3, max(1, round(base / 3 + R.gauss(0, 0.45))))) for _ in range(3)]
        score = sum(items)
        valued = int(min(5, max(1, round(R.gauss(2.4, 1.0) - (score - 6) * 0.25))))
        rows.append({
            "response_id": short_id("R", i + 1, 5), "month": R.choice(MONTHS), "zip": R.choice(zips), "age_band": weighted(AGES),
            "gender_identity": weighted(GENDERS), "sexual_orientation": weighted(ORIENTATIONS),
            "race_ethnicity": ";".join(dict.fromkeys(race)), "disability": weighted([("no", 68), ("yes", 24), ("prefer not to say", 8)]),
            "housing": housing, "lack_companionship": items[0], "feel_left_out": items[1], "feel_isolated": items[2],
            "loneliness_score": score, "part_of_a_community": weighted([("yes", 42 - (score - 6) * 6), ("no", 38 + (score - 6) * 5), ("unsure", 20)]),
            "feel_valued_member": valued, "visited_affirming_business_30d": weighted([("yes", 55), ("no", 45)]),
            "interested_in_meetups": weighted([("yes", 46), ("maybe", 34), ("no", 20)]),
            "importance_supporting_queer_businesses": int(min(5, max(1, round(R.gauss(4.3, 0.8))))),
        })
    return rows


FREE_TEXT_CLEAN = [
    "I wish there were more daytime events for people who work nights.",
    "Meetups at coffee shops would be easier for me than bars.",
    "I moved here last year and still don't know many people.",
    "The rewards idea is fun but I mostly want to find a therapist who gets it.",
    "Please keep this anonymous. That is the only reason I'm answering.",
    "More things for people over 50, please.",
    "I'd volunteer if I knew where to start.",
    "Accessibility info for venues would help a lot. Stairs are a dealbreaker for me.",
    "I like that I don't have to give my name.",
    "Spanish-language events would bring my whole family.",
    "Most queer spaces here are bars and I don't drink.",
    "I feel safer in East Austin than downtown.",
]
PII_TEMPLATES = [
    ("person_name", "My name is {name} and I'd love to help organize something."),
    ("email", "You can reach me at {email} if you want to follow up."),
    ("phone", "Text me at {phone}, I'm happy to talk more."),
    ("street_address", "I live at {address} and there's nothing like this near me."),
    ("social_handle", "Follow my art at {handle}, I'd love to show at an event."),
    ("workplace", "I work at {workplace} and I'm not out there, so please be careful."),
    ("date_of_birth", "I was born on {dob} so I remember when there were no spaces like this."),
    ("unique_descriptor", "{descriptor} so people would know exactly who I am if this got out."),
]
DESCRIPTORS = ["I'm the only trans bartender on my block", "I'm the one deaf drag performer in the Thursday show",
               "I'm the youth pastor at a small church near my house", "I'm the only nonbinary teacher at my school",
               "I coach the only queer kickball team in my league"]
WORKPLACES = ["the Riverbend Credit Union branch on my street", "a big software company's Austin office",
              "the hospital near the university", "my dad's restaurant", "the school district office"]


def build_free_text(survey_rows, n=420):
    out, key = [], []
    sample = R.sample(survey_rows, n)
    for row in sample:
        text_parts = [R.choice(FREE_TEXT_CLEAN)]
        pii = []
        if R.random() < 0.38:
            for typ, tpl in R.sample(PII_TEMPLATES, k=R.choice([1, 1, 1, 2])):
                first, last = R.choice(FIRST), R.choice(LAST)
                val = {
                    "person_name": f"{first} {last}",
                    "email": f"{first}.{last}".lower() + R.choice(["", "92", "_atx"]) + "@example.com",
                    "phone": phone() if R.random() < 0.6 else f"(512) 555-01{R.randint(0, 99):02d}",
                    "street_address": f"{R.randint(1, 49) * 100 + R.randint(0, 20)} {R.choice(STREETS)}",
                    "social_handle": "@" + f"{first}{R.choice(['makes', 'draws', 'art', 'atx'])}".lower(),
                    "workplace": R.choice(WORKPLACES),
                    "dob": None,
                    "unique_descriptor": R.choice(DESCRIPTORS),
                }
                if typ == "date_of_birth":
                    v = f"{R.choice(['March', 'June', 'October', 'January'])} {R.randint(1, 28)}, {R.randint(1958, 2004)}"
                else:
                    v = val[typ]
                fields = {"name": v, "email": v, "phone": v, "address": v, "handle": v, "workplace": v, "dob": v, "descriptor": v}
                text_parts.append(tpl.format(**fields))
                pii.append({"type": typ, "value": v})
            R.shuffle(text_parts)
        out.append({"response_id": row["response_id"], "question": "Anything else you'd like us to know?", "text": " ".join(text_parts)})
        key.append({"response_id": row["response_id"], "pii": pii})
    return out, key


# --------------------------------------------------------------------------- main

def fill(text, facts):
    for k, v in facts.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def note_facts(places, stats, volunteers, sponsors):
    """Numbers quoted in the meeting notes and tracker, as of the Dec 7 leads sync."""
    sync = dt.date(2026, 12, 7)
    return {
        "n_places": len(places),
        "n_under_floor": sum(1 for s in stats if s["vouch_count"] < PRIVACY_FLOOR),
        "n_new_vols": sum(1 for v in volunteers if sync - dt.timedelta(days=7) <= dt.date.fromisoformat(v["joined"]) < sync),
        "n_renew_soon": sum(1 for s in sponsors if s["status"] != "lapsed" and sync < dt.date.fromisoformat(s["renewal_date"]) < dt.date(2027, 2, 1)),
        "n_past_due": sum(1 for s in sponsors if s["status"] == "pending_renewal" and dt.date.fromisoformat(s["renewal_date"]) <= sync),
    }


def run_extensions() -> dict:
    """Run each tools/ext/gen_*.py in name order. An extension adds one area's files,
    runs after the core files exist (it may read them from disk to link to them),
    uses its own random stream, and returns counts for the manifest."""
    import importlib.util
    out = {}
    for path in sorted((ROOT / "tools" / "ext").glob("gen_*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out[path.stem[4:]] = mod.build(DATA)
    return out


def main():
    businesses = build_businesses()
    places, rewards = build_places_and_rewards(businesses)
    members, vouches, redemptions, ledger, quest_steps, places_added = simulate_app(places, rewards)
    stats = place_stats(places, vouches)
    pm = partner_monthly(places, rewards, vouches, redemptions)
    sponsors = build_sponsors()
    donors, gifts = build_donors()
    volunteers, shifts = build_volunteers()
    events = build_events(sponsors, places)
    crm = build_crm(businesses, sponsors, donors)
    inbox, inbox_labels = build_inbox(sponsors, donors, businesses, volunteers)
    daily = org_metrics_daily(members, vouches, redemptions, ledger, quest_steps, places_added, shifts, gifts, events)
    sm, funded = sponsor_monthly(sponsors, events, redemptions, rewards)
    pos = build_pos_profiles(places)
    survey = build_survey()
    free_text, free_key = build_free_text(survey)

    shared = DATA / "shared"
    write_json(shared / "places.json", places)
    write_json(shared / "rewards.json", rewards)
    write_csv(shared / "businesses.csv", businesses, [k for k in businesses[0] if k != "place_id"] + ["place_id"])
    write_csv(shared / "sponsors.csv", sponsors)

    org = DATA / "org-ops"
    write_json(org / "team.json", {"organization": "QWELL Community Foundation (sample data)", "scenario_date": OPS_TODAY.isoformat(),
                                   "leads": TEAM, "programs": [dict(zip(["program_id", "name", "description", "owner_role"], p)) for p in PROGRAMS]})
    write_csv(org / "volunteers.csv", volunteers)
    write_csv(org / "volunteer_shifts.csv", shifts)
    facts = note_facts(places, stats, volunteers, sponsors)
    write_csv(org / "tasks.csv", build_tasks(facts))
    write_csv(org / "calendar.csv", build_calendar())
    write_csv(org / "budget_monthly.csv", build_budget())
    write_csv(org / "grants.csv", build_grants())
    write_jsonl(org / "inbox.jsonl", inbox)
    write_csv(org / "answer-keys" / "inbox_labels.csv", inbox_labels)
    for name, body in MEETING_NOTES.items():
        (org / "meeting-notes").mkdir(parents=True, exist_ok=True)
        (org / "meeting-notes" / name).write_text(fill(body, facts), encoding="utf-8")

    fr = DATA / "fundraising"
    write_csv(fr / "donors.csv", donors)
    write_csv(fr / "gifts.csv", gifts)
    write_csv(fr / "crm_interactions.csv", crm)
    write_csv(fr / "do_not_contact.csv",
              [{"entity_type": "donor", "entity_id": d["donor_id"], "email": d["email"], "reason": "asked not to be contacted"} for d in donors if d["do_not_contact"]]
              + [{"entity_type": "business", "entity_id": b["business_id"], "email": b["public_email"], "reason": "declined, asked not to be contacted again"}
                 for b in businesses if b["partner_status"] == "declined"][:4])

    imp = DATA / "impact"
    write_json(imp / "place_vouch_stats.json", stats)
    write_csv(imp / "partner_monthly.csv", pm)
    write_csv(imp / "org_metrics_daily.csv", daily)
    write_csv(imp / "sponsor_monthly.csv", sm)
    write_csv(imp / "sponsor_funded_rewards.csv", funded)
    write_csv(imp / "events.csv", events)

    pv = DATA / "privacy"
    write_csv(pv / "redemptions.csv", sorted(redemptions, key=lambda r: r["created_at"]))
    write_csv(pv / "pos_profiles.csv", pos)
    write_csv(pv / "survey_responses.csv", survey)
    write_jsonl(pv / "survey_free_text.jsonl", free_text)
    write_jsonl(pv / "answer-keys" / "free_text_pii.jsonl", free_key)

    extensions = run_extensions()

    summary = {
        "seed": SEED, "simulated_period": [SIM_START.isoformat(), SIM_END.isoformat()], "snapshot_date": SNAPSHOT_DATE,
        "counts": {"businesses": len(businesses), "places": len(places), "rewards": len(rewards), "simulated_members": len(members),
                   "vouches_simulated": len(vouches), "redemptions": len(redemptions), "sponsors": len(sponsors), "donors": len(donors),
                   "gifts": len(gifts), "crm_interactions": len(crm), "volunteers": len(volunteers), "volunteer_shifts": len(shifts),
                   "inbox_messages": len(inbox), "events": len(events), "survey_responses": len(survey), "free_text": len(free_text),
                   "places_below_privacy_floor": sum(1 for s in stats if s["vouch_count"] < PRIVACY_FLOOR)},
        "extensions": extensions,
    }
    write_json(DATA / "manifest.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
