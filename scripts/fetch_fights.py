#!/usr/bin/env python3
"""Keyless boxing RSS scraper for THE KREM REPORT -> data/fights.json."""

import datetime
import hashlib
import html
import json
import os
import re
import urllib.request
from email.utils import parsedate_to_datetime

import feedparser

DATA_PATH = os.path.join("data", "fights.json")

CHROME_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

RSS_URLS = [
    "https://www.badlefthook.com/rss/index.xml",
    "https://www.boxingnews24.com/feed/",
    "https://www.boxingscene.com/feed",
    "https://www.fightnews.com/feed",
    "https://www.boxinginsider.com/feed/",
    "https://bigfightweekend.com/feed/",
    "https://www.espn.com/espn/rss/boxing/news",
    "https://ringmagazine.com/en/feed",
]

REJECT_TITLE_KEYWORDS = (
    "results",
    "recap",
    "scorecard",
    "highlights",
    "knocked out",
    "stopped",
    "defeats",
    "beats",
    "post-fight",
    "mailbag",
    "died",
    "live blog",
    "prediction",
    "cancelled",
    "round-by-round",
)

ANNOUNCEMENT_KEYWORDS = (
    "official",
    "set for",
    "announced",
    "headed to",
    "signed",
)

SFV_GYMS = (
    "tengoose",
    "ten goose",
    "defiant mma",
    "matador training",
    "wildcard",
    "wild card",
    "westside boxing",
    "churchill boxing",
    "fortune gym",
    "brickhouse boxing",
    "boxing works",
    "city of angels boxing",
    "janjira",
    "kaiju mma",
    "systems training center",
    "eastside boxing",
    "lincoln park boxing",
    "panther martial arts",
)

SFV_KEYWORDS = SFV_GYMS + (
    "van nuys",
    "reseda",
    "burbank",
    "north hollywood",
    "woodland hills",
    "pacoima",
    "canoga park",
    "san fernando valley",
    "818",
    "socal",
    "golden boy",
    "thompson boxing",
    "hollywood fight nights",
    "360 promotions",
    "los angeles",
    "inglewood",
    "kia forum",
    "crypto.com arena",
    "commerce",
    "commerce casino",
    "montebello",
    "quiet cannon",
    "hollywood",
    "pechanga",
    "ontario",
    "carson",
    "dignity health",
    "anaheim",
    "pomona",
    "burbank marriot",
    "burbank marriott",
    "toyota arena",
    "youtube theater",
    "pickwick gardens",
    "boyle heights",
    "butterfly brawl",
    "bash boxing",
    "toro promotions",
    "bare knuckle",
)

COUNTRY_MAP = [
    ("SAUDI ARABIA", r"\b(?:saudi arabia|riyadh|jeddah)\b"),
    ("JAPAN", r"\b(?:japan|tokyo|yokohama|osaka|saitama)\b"),
    ("IRELAND", r"\b(?:ireland|dublin|belfast|cork)\b"),
    ("UK", r"\b(?:uk|united kingdom|england|london|manchester|glasgow|sheffield|cardiff)\b"),
    ("MEXICO", r"\b(?:mexico|guadalajara|monterrey|tijuana|cdmx)\b"),
    ("BRAZIL", r"\b(?:brazil|sao paulo|rio de janeiro)\b"),
    (
        "USA",
        r"\b(?:usa|united states|vegas|las vegas|new york|madison square garden|"
        r"barclays|miami|texas|dallas|houston|san antonio|phoenix|glendale|"
        r"atlantic city|philadelphia|chicago|boston|mgm grand|arlington)\b",
    ),
]

BROADCAST_PATTERNS = [
    ("DAZN PPV", r"\bdazn\s+ppv\b"),
    ("DAZN", r"\bdazn\b"),
    ("Netflix", r"\bnetflix\b"),
    ("Prime Video", r"\bprime\s+video\b"),
    ("ESPN+", r"\bespn\+"),
    ("ESPN", r"\bespn\b"),
    ("Sky Sports", r"\bsky\s+sports\b"),
    ("Paramount+", r"\bparamount\+"),
    ("Triller TV", r"\btriller\s+tv\b"),
]

WEIGHT_CLASSES = [
    "Heavyweight",
    "Cruiserweight",
    "Light Heavyweight",
    "Super Middleweight",
    "Middleweight",
    "Super Welterweight",
    "Junior Middleweight",
    "Welterweight",
    "Super Lightweight",
    "Junior Welterweight",
    "Lightweight",
    "Super Featherweight",
    "Featherweight",
    "Super Bantamweight",
    "Bantamweight",
    "Flyweight",
    "Strawweight",
]

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

PREFIX_STRIP_RE = re.compile(
    r"^(?:(?:wba|wbc|ibf|wbo|ibo|ring|undisputed|interim|unified|former|reigning)?\s*"
    r"(?:champ(?:ion)?|challenger|contender|star|prospect|slugger|phenom)?\s*)+",
    re.IGNORECASE,
)

TRAILING_STOP_RE = re.compile(
    r"\s+(?:official|officially|set|confirmed|announced|finalize[dd]?|signed|booked|"
    r"leads?|heading|heads?|returns?|faces?|for|in|at|on\s+dazn|on\s+netflix|"
    r"on\s+espn\+?|on\s+sky|on\s+prime|on\s+paramount\+|on\s+triller|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b.*$",
    re.IGNORECASE,
)


def strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_feed_bytes(url: str, timeout: int = 18) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": CHROME_USER_AGENT,
            "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_publish_date(entry) -> datetime.date:
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t and len(t) >= 3:
            try:
                return datetime.date(t[0], t[1], t[2])
            except ValueError:
                pass
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, "")
        if raw:
            try:
                return parsedate_to_datetime(raw).date()
            except Exception:
                pass
    return datetime.date.today()


def resolve_year(month_num: int, pub_date: datetime.date, today: datetime.date, explicit_year=None) -> int:
    if explicit_year:
        return explicit_year
    year = pub_date.year
    if pub_date.month >= 10 and month_num <= 8:
        year = pub_date.year + 1
    try:
        candidate = datetime.date(year, month_num, 1)
        if candidate < datetime.date(today.year, today.month, 1) and (today - candidate).days > 180:
            year += 1
    except ValueError:
        pass
    return year


def extract_fight_date(text: str, pub_date: datetime.date, today: datetime.date, has_announcement_cue: bool):
    month_names = "|".join(sorted(MONTHS.keys(), key=len, reverse=True))

    exact_pattern = re.compile(
        rf"\b({month_names})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b",
        re.IGNORECASE,
    )
    candidates = []
    for m in exact_pattern.finditer(text):
        month_num = MONTHS[m.group(1).lower()]
        day_num = int(m.group(2))
        explicit_year = int(m.group(3)) if m.group(3) else None
        year = resolve_year(month_num, pub_date, today, explicit_year)
        try:
            dt = datetime.date(year, month_num, day_num)
        except ValueError:
            continue
        if not explicit_year and dt < today and (today - dt).days > 180:
            try:
                dt = datetime.date(year + 1, month_num, day_num)
            except ValueError:
                continue
        if dt >= today:
            candidates.append((dt, dt.strftime("%b %d, %Y")))

    if candidates:
        return min(candidates, key=lambda pair: pair[0])

    if has_announcement_cue:
        month_only = re.search(
            rf"\b(?:in\s+)?({month_names})\.?(?:\s+(\d{{4}}))?\b",
            text,
            re.IGNORECASE,
        )
        if month_only:
            month_num = MONTHS[month_only.group(1).lower()]
            explicit_year = int(month_only.group(2)) if month_only.group(2) else None
            year = resolve_year(month_num, pub_date, today, explicit_year)
            dt = datetime.date(year, month_num, 1)
            if dt < today:
                dt = today + datetime.timedelta(days=21)
            return dt, "Date TBA"

        year_only = re.search(r"\b(202[6-9]|203\d)\b", text)
        if year_only:
            year = int(year_only.group(1))
            dt = max(today, datetime.date(year, 1, 1))
            return dt, "Date TBA"

        if re.search(r"\btba\b", text, re.IGNORECASE):
            return today + datetime.timedelta(days=21), "Date TBA"

    return None, None


def clean_fighter_name(name: str, is_right: bool) -> str:
    cleaned = name.strip(" -:–—|\"'“”‘’")
    cleaned = PREFIX_STRIP_RE.sub("", cleaned).strip(" -:–—|")
    if is_right:
        cleaned = TRAILING_STOP_RE.sub("", cleaned).strip(" -:–—|,")
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()
    return cleaned


def extract_matchup(title: str):
    parts = re.split(r"\s+(?:vs\.?|versus)\s+", title, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) != 2:
        return None, None
    left_raw = re.sub(r"^[^:]{1,35}:\s*", "", parts[0]).strip()
    fighter_a = clean_fighter_name(left_raw, is_right=False)
    fighter_b = clean_fighter_name(parts[1], is_right=True)
    if not fighter_a or not fighter_b:
        return None, None
    if len(fighter_a) > 45 or len(fighter_b) > 45:
        return None, None
    if fighter_a.lower() == fighter_b.lower():
        return None, None
    return fighter_a, fighter_b


def extract_record_for_fighter(text: str, fighter_name: str) -> str:
    escaped = re.escape(fighter_name)
    m = re.search(
        rf"{escaped}[^.\n]{{0,50}}?\b(\d{{1,2}}-\d{{1,2}}(?:-\d{{1,2}})?(?:\s*,?\s*\d+\s*KOs?)?)\b",
        text,
        re.IGNORECASE,
    )
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    return ""


def extract_broadcast(text: str) -> str:
    found = []
    for label, pat in BROADCAST_PATTERNS:
        if re.search(pat, text, re.IGNORECASE) and label not in found:
            found.append(label)
    return " / ".join(found) if found else "TBA"


def extract_weight_class(text: str) -> str:
    low = text.lower()
    for wc in WEIGHT_CLASSES:
        if wc.lower() in low:
            return wc
    return "Championship / Feature"


def extract_venue(text: str) -> str:
    m = re.search(
        r"\b(?:at|from)\s+([A-Z][A-Za-z0-9'’.\-]*(?:\s+[A-Z][A-Za-z0-9'’.\-]*){0,4}"
        r"\s+(?:Arena|Stadium|Center|Centre|Garden|Hall|Ballroom|Casino|Resort|Club|Pavilion|Theater|Theatre|Gym))\b",
        text,
    )
    return m.group(1).strip() if m else "Confirmed Venue TBA"


def classify_zone_and_country(text: str):
    low = text.lower()
    if any(kw in low for kw in SFV_KEYWORDS):
        return "sfv", "818 / SOCAL"
    for label, pat in COUNTRY_MAP:
        if re.search(pat, text, re.IGNORECASE):
            return "global", label
    return "global", "GLOBAL"


def matchup_hash(fighter_a: str, fighter_b: str) -> str:
    pair = sorted([fighter_a.strip().lower(), fighter_b.strip().lower()])
    return hashlib.sha1(f"{pair[0]}|{pair[1]}".encode("utf-8")).hexdigest()[:12]


def load_existing_fights() -> list:
    if not os.path.exists(DATA_PATH):
        return []
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if isinstance(payload, dict) and isinstance(payload.get("fights"), list):
            return payload["fights"]
    except Exception:
        pass
    return []


def empty_fighter(name: str = "", record: str = "") -> dict:
    return {
        "name": name,
        "nickname": "",
        "record": record,
        "age": "",
        "height": "",
        "reach": "",
        "stance": "",
        "hometown": "",
    }


def main():
    today = datetime.date.today()
    existing_fights = load_existing_fights()

    scraped = []
    any_feed_succeeded = False

    for url in RSS_URLS:
        try:
            raw_xml = fetch_feed_bytes(url)
            parsed = feedparser.parse(raw_xml)
            entries = getattr(parsed, "entries", []) or []
            if entries:
                any_feed_succeeded = True
        except Exception as exc:
            print(f"[WARN] Failed to fetch {url}: {exc}")
            continue

        for entry in entries:
            title = strip_html(getattr(entry, "title", ""))
            summary = strip_html(getattr(entry, "summary", "") or getattr(entry, "description", ""))
            if not title:
                continue

            title_low = title.lower()
            if any(bad in title_low for bad in REJECT_TITLE_KEYWORDS):
                continue

            fighter_a, fighter_b = extract_matchup(title)
            if not fighter_a or not fighter_b:
                continue

            pub_date = parse_publish_date(entry)
            combined_text = f"{title} {summary}"
            combined_low = combined_text.lower()
            has_announcement_cue = any(kw in combined_low for kw in ANNOUNCEMENT_KEYWORDS)

            fight_date, date_display = extract_fight_date(
                combined_text, pub_date, today, has_announcement_cue
            )
            if fight_date is None:
                continue

            zone, country = classify_zone_and_country(combined_text)
            is_title_fight = bool(
                re.search(r"\b(?:title|undisputed|belt|championship|interim|unified)\b", combined_text, re.IGNORECASE)
            )
            priority = 90 if is_title_fight else 70
            fight_iso = fight_date.isoformat()
            fight_id = f"{zone}-{fight_iso}-{matchup_hash(fighter_a, fighter_b)}"

            scraped.append({
                "fight_id": fight_id,
                "zone": zone,
                "country": country,
                "date": fight_iso,
                "date_display": date_display,
                "fight_time": "Check Broadcast Listings (PT / ET / GMT)",
                "venue": extract_venue(combined_text),
                "broadcast": extract_broadcast(combined_text),
                "weight_class": extract_weight_class(combined_text),
                "is_title_fight": is_title_fight,
                "priority": priority,
                "headline": title,
                "summary": summary[:400],
                "fighter_a": empty_fighter(fighter_a, extract_record_for_fighter(combined_text, fighter_a)),
                "fighter_b": empty_fighter(fighter_b, extract_record_for_fighter(combined_text, fighter_b)),
            })

    merged = {}

    for fight in existing_fights:
        f_date = str(fight.get("date", ""))
        if not f_date or f_date < today.isoformat():
            continue
        fa = (fight.get("fighter_a") or {}).get("name", "")
        fb = (fight.get("fighter_b") or {}).get("name", "")
        key = f"{matchup_hash(fa, fb)}|{f_date}" if (fa and fb) else str(fight.get("fight_id", ""))
        merged[key] = fight

    for fight in scraped:
        fa = fight["fighter_a"]["name"]
        fb = fight["fighter_b"]["name"]
        key = f"{matchup_hash(fa, fb)}|{fight['date']}"
        if key in merged:
            prev = merged[key]
            for field in ("fight_time", "venue", "broadcast", "weight_class", "country", "zone", "summary", "date_display"):
                prev_val = prev.get(field)
                if prev_val and prev_val not in ("TBA", "Confirmed Venue TBA", "Check Broadcast Listings (PT / ET / GMT)"):
                    if field == "broadcast" and fight[field] != "TBA":
                        continue
                    fight[field] = prev_val
            for corner in ("fighter_a", "fighter_b"):
                prev_corner = prev.get(corner) or {}
                for stat in ("nickname", "record", "age", "height", "reach", "stance", "hometown"):
                    if prev_corner.get(stat):
                        fight[corner][stat] = prev_corner[stat]
        merged[key] = fight

    final_fights = sorted(merged.values(), key=lambda item: str(item.get("date", "")))

    if not final_fights and existing_fights:
        print("[GUARD] No upcoming fights remaining; preserving existing data/fights.json.")
        return

    if not any_feed_succeeded and existing_fights:
        print("[GUARD] All RSS feeds failed; preserving existing data/fights.json.")
        return

    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    output = {
        "last_updated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fights": final_fights,
    }
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"[OK] Wrote {len(final_fights)} upcoming bouts to {DATA_PATH}.")


if __name__ == "__main__":
    main()
