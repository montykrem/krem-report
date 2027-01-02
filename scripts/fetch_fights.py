#!/usr/bin/env python3
"""Keyless boxing RSS scraper for THE KREM REPORT -> data/fights.json."""

import datetime
import hashlib
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime

import feedparser
import pdfplumber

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
    "https://news.google.com/rss/search?q=boxing+%22vs%22+set+for+when:14d&hl=en-US&gl=US&ceid=US:en",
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
    "golden gloves",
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
    ("TNT Sports", r"\btnt\b"),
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


WIKI_API = "https://en.wikipedia.org/w/api.php"
CSAC_PDF = "https://dca.ca.gov/csac/events/events.pdf"
VALLEY = ("burbank", "van nuys", "reseda", "north hollywood", "woodland hills", "pacoima", "canoga park",
          "northridge", "sherman oaks", "encino", "chatsworth", "sylmar", "studio city", "panorama city", "san fernando")
LA_AREA = ("los angeles", "glendale", "pasadena", "commerce", "montebello", "inglewood", "long beach", "carson", "pomona")
_cache = {}


def plain(v):
    """Wikitext value -> plain text."""
    v = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", v, flags=re.S)
    v = re.sub(r"\{\{(?:convert|cvt)\|([\d.]+)\|(?:ft|foot)\|([\d.]+)\|in[^}]*\}\}", r"\1'\2" + '"', v)
    v = re.sub(r"\{\{(?:convert|cvt)\|([\d.]+)\|(in|cm|m)\b[^}]*\}\}", r"\1 \2", v)
    v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"\{\{\s*(?:nowrap|small)\s*\|([^{}]*)\}\}", r"\1", v, flags=re.I)
    v = re.sub(r"\{\{\s*(?:plainlist|flatlist|ubl|unbulleted list|hlist)\s*\|", "\n*", v, flags=re.I)
    v = re.sub(r"<br\s*/?>|\|", "\n*", v)
    v = re.sub(r"\{\{[^{}]*\}\}", "", v).replace("{{", "").replace("}}", "")
    items = [strip_html(i).strip(" ,*") for i in re.split(r"[\n*]+", v)]
    return " / ".join(i for i in items if i)


def parse_boxer(title, wikitext, today):
    if not re.search(r"\{\{\s*infobox boxer", wikitext, re.I):
        return None
    box = dict(reversed(re.findall(r"^[ \t]*\|[ \t]*(\w+)[ \t]*=(.*?)(?=^[ \t]*\|[ \t]*\w+[ \t]*=|^\}\}|\Z)", wikitext, re.M | re.S)))
    f = empty_fighter(re.sub(r"\s*\(.*\)$", "", title))
    for ours, theirs in (("height", "height"), ("reach", "reach"), ("stance", "style"), ("nickname", "nickname"),
                         ("weight", "weight"), ("wins", "wins"), ("losses", "losses"), ("draws", "draws"), ("kos", "KO")):
        f[ours] = plain(box.get(theirs, ""))
    stance = re.match(r"(orthodox|southpaw|switch)", f["stance"], re.I)
    f["stance"] = stance.group(1).title() if stance else ""
    born = re.search(r"birth date[^}]*?\|(\d{4})\|(\d{1,2})\|(\d{1,2})", box.get("birth_date", ""), re.I)
    if born:
        y, m, d = map(int, born.groups())
        f["age"] = str(today.year - y - ((today.month, today.day) < (m, d)))
    f["nickname"] = f["nickname"].split(" / ")[0].strip("\"“”' ")
    if f["wins"]:
        kos = f" ({f['kos']} KOs)" if f["kos"] else ""
        f["record"] = f"{f['wins']}-{f['losses'] or 0}-{f['draws'] or 0}{kos}"
        f["draws"] = f["draws"] or "0"
    return f


def lookup(name, today):
    if name in _cache:
        return _cache[name]
    result = None
    for title in (name, f"{name} (boxer)"):
        query = urllib.parse.urlencode({"action": "parse", "page": title, "prop": "wikitext", "maxlag": 5,
                                        "redirects": 1, "format": "json", "formatversion": 2})
        req = urllib.request.Request(f"{WIKI_API}?{query}", headers={
            "User-Agent": "KremReport/1.0 (https://github.com/montykrem/krem-report)"})
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                page = json.load(resp).get("parse")
            time.sleep(0.2)
        except Exception as exc:
            print(f"[WARN] Wikipedia lookup failed for {title}: {exc}")
            continue
        if page:
            result = parse_boxer(page["title"], page["wikitext"], today)
            if result:
                break
    _cache[name] = result
    return result


def find_boxer(chunk, from_end, today):
    """Only real boxers pass: try 4, 3, then 2 words next to 'vs'."""
    words = re.findall(r"[\w'’.\-]+", chunk)
    for n in (4, 3, 2):
        if len(words) >= n:
            part = words[-n:] if from_end else words[:n]
            if all(w[0].isupper() or w in ("de", "la", "van") for w in part):
                found = lookup(re.sub(r"['’]s$", "", " ".join(part)), today)
                if found:
                    return found
    return None


def scrape_bouts(today, articles):
    bouts, ok = {}, False
    for url in RSS_URLS:
        try:
            entries = feedparser.parse(fetch_feed_bytes(url)).entries
            ok = ok or bool(entries)
        except Exception as exc:
            print(f"[WARN] Failed to fetch {url}: {exc}")
            continue
        for entry in entries:
            title = strip_html(entry.get("title", ""))
            summary = strip_html(entry.get("summary", ""))
            body = " ".join(c.get("value", "") for c in entry.get("content", []))
            articles.append((title, entry.get("link", ""), strip_html(f"{title}. {summary}. {body}")))
            if any(bad in title.lower() for bad in REJECT_TITLE_KEYWORDS):
                continue
            parts = re.split(r"\s+(?:vs?\.?|versus)\s+", title, maxsplit=1)
            if len(parts) != 2:
                continue
            text = f"{title}. {summary}"
            date, shown = extract_fight_date(text, parse_publish_date(entry), today, False)
            if not date:
                continue
            a, b = find_boxer(parts[0], True, today), find_boxer(parts[1], False, today)
            if not a or not b or a["name"] == b["name"]:
                continue
            key = matchup_hash(a["name"], b["name"])
            fight = {
                "fight_id": f"global-{date.isoformat()}-{key}", "zone": "global",
                "country": classify_zone_and_country(text)[1].replace("818 / SOCAL", "USA"),
                "date": date.isoformat(), "date_display": shown, "fight_time": "TBA",
                "venue": extract_venue(text), "broadcast": extract_broadcast(text),
                "weight_class": a["weight"] if a["weight"] == b["weight"] and a["weight"] else "Boxing",
                "is_title_fight": bool(re.search(r"\b(?:title|undisputed|championship)\b", text, re.I)),
                "priority": 70, "headline": f"{a['name']} vs {b['name']}",
                "fighter_a": a, "fighter_b": b,
            }
            old = bouts.get(key)
            if old:  # fill gaps from other articles about the same bout
                for field in ("venue", "broadcast"):
                    if old[field] in ("TBA", "Confirmed Venue TBA"):
                        old[field] = fight[field]
            else:
                bouts[key] = fight
    return list(bouts.values()), ok


def scrape_local(today):
    """Official California commission schedule -> Valley and LA-area boxing shows."""
    events = []
    with pdfplumber.open(io.BytesIO(fetch_feed_bytes(CSAC_PDF, 30))) as pdf:
        rows = [r for page in pdf.pages for table in page.extract_tables() for r in table]
    print(f"[INFO] CSAC table rows read: {len(rows)}")
    for row in rows:
        cells = [" ".join((c or "").split()) for c in row]
        if len(cells) < 7 or not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", cells[1]):
            continue
        number, day, _, venue, promoter, kind, tv = cells[:7]
        where = venue.lower()
        area = next((label for label, towns in (("SAN FERNANDO VALLEY", VALLEY), ("GREATER LA", LA_AREA))
                     if any(f"{t}, ca" in where for t in towns)), None)
        date = datetime.datetime.strptime(day, "%m/%d/%Y").date()
        if not area or "BOXING" not in kind.upper() or date < today:
            continue
        events.append({
            "fight_id": f"sfv-{number}", "kind": "event", "zone": "sfv", "country": area,
            "date": date.isoformat(), "fight_time": "TBA", "venue": venue,
            "broadcast": tv or "TBA", "weight_class": "Local card", "is_title_fight": False,
            "headline": f"{promoter} boxing",
        })
    return events, bool(rows)


ZONES = {"PT": "America/Los_Angeles", "ET": "America/New_York", "GMT": "Etc/UTC",
         "BST": "Europe/London", "UK": "Europe/London", "JST": "Asia/Tokyo"}
TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(?:([ap])\.?m\.?)?\s*\(?(PT|PST|PDT|ET|EST|EDT|GMT|BST|JST|UK)\b", re.I)
# pages that list start times; add or remove freely
SCHEDULE_URLS = [
    "https://www.boxingscene.com/schedule/dazn",
    "https://www.boxingnews24.com/boxing-schedule/",
    "https://fightnights.com/schedules/dazn",
    "https://fightersweekly.com/fight-schedule/boxing/",
    "https://boxingnext.com/fights/",
]


def find_start(text, day):
    """First usable start time in the text, as an aware datetime."""
    for m in TIME_RE.finditer(text):
        hour, minute, half, zone = int(m.group(1)), m.group(2), m.group(3), m.group(4).upper()
        if not (minute or half) or hour > 23:
            continue
        if half and hour <= 12:
            hour = hour % 12 + (12 if half.lower() == "p" else 0)
        zone = {"PST": "PT", "PDT": "PT", "EST": "ET", "EDT": "ET"}.get(zone, zone)
        start = datetime.datetime(day.year, day.month, day.day, hour, int(minute or 0),
                                  tzinfo=ZoneInfo(ZONES[zone]))
        # a US date listed with a UK small-hours time means the next UK morning
        if zone in ("UK", "GMT", "BST") and hour < 6:
            start += datetime.timedelta(days=1)
        return start
    return None


def show_time(start, day, note):
    out = []
    for label in ("PT", "ET", "UK"):
        local = start.astimezone(ZoneInfo(ZONES[label]))
        other = f" ({local:%a})" if local.date() != day else ""
        out.append(f"{local.strftime('%I:%M %p').lstrip('0')} {label}{other}")
    return f"{' / '.join(out)} ({note})"


def format_time(text, day):
    start = find_start(text, day)
    return show_time(start, day, "reported") if start else ""


def allowed(url):
    """Respect each site's robots.txt."""
    parts = urllib.parse.urlsplit(url)
    rules = urllib.robotparser.RobotFileParser()
    try:
        rules.parse(fetch_feed_bytes(f"{parts.scheme}://{parts.netloc}/robots.txt").decode("utf-8", "ignore").splitlines())
    except urllib.error.HTTPError as exc:
        return exc.code == 404
    except Exception as exc:
        print(f"[WARN] robots.txt unreadable for {parts.netloc}: {exc}")
        return False
    return rules.can_fetch("*", url)


def page_lines(raw):
    raw = re.sub(r"(?is)<(script|style|nav|footer)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</?(h[1-6]|p|div|li|tr|br|article|section)\b[^>]*>", "\n", raw)
    return [t for t in (strip_html(x) for x in raw.split("\n")) if t]


def block_for(lines, names):
    """The lines belonging to one bout: from its title to the next matchup."""
    for i, line in enumerate(lines):
        if re.search(r"\bvs?\b\.?", line) and all(n in line.lower() for n in names):
            block = [line]
            for nxt in lines[i + 1:i + 12]:
                if re.search(r"\s(?:vs?\.?)\s", nxt) and not any(n in nxt.lower() for n in names):
                    break
                block.append(nxt)
            if find_start(" ".join(block), datetime.date.today()):
                return "\n".join(block)
    return ""


VENUE_RE = re.compile(
    r"\b((?:[A-Z][\w'’&.\-]*[ ]){0,5}?(?:Arena|Stadium|Dome|Garden|Forum|Center|Centre|Theater|Theatre|Casino|"
    r"Coliseum|Auditorium|Hall|Co-op Live|Pavilion|Resort)(?:[ ](?:at[ ])?[A-Z][\w'’\-]*){0,2})")

# USA Boxing's sanctioned event list: PAL, Golden Gloves, club shows
USAB_URL = ("https://usaboxing.webpoint.us/wp15/Events2/Events-wp.php?FRM=Y&RF=CH"
            "&evtc_CategoryGroup=Sanctioned+Event&Rows=24&CurrPage={}")
SOCAL = VALLEY + LA_AREA + ("oxnard", "ventura", "simi valley", "santa clarita", "palmdale", "lancaster",
                            "anaheim", "riverside", "san bernardino", "ontario", "san diego")
MAJOR = re.compile(r"\bPAL\b|golden gloves|silver gloves|championship|regional|junior olympic", re.I)
DATE_LINE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}).*\(([^()]+),\s*CA\)\s*$", re.I)


def scrape_amateur(today):
    if not allowed(USAB_URL.format(1)):
        print("[SKIP] USA Boxing list skipped: robots.txt blocked, missing or unreadable")
        return []
    events = {}
    for page in range(1, 13):
        try:
            lines = page_lines(fetch_feed_bytes(USAB_URL.format(page)).decode("utf-8", "ignore"))
        except Exception as exc:
            print(f"[WARN] USA Boxing page {page} failed: {exc}")
            continue
        joined = []
        for text in lines:
            if joined and re.match(r"\([^()]+,\s*[A-Z]{2}\)$", text, re.I) and re.match(r"\d{1,2}/\d{1,2}/\d{4}", joined[-1]):
                joined[-1] += " " + text
            else:
                joined.append(text)
        lines = joined
        for i, line in enumerate(lines):
            m = DATE_LINE.match(line)
            if not m or i == 0:
                continue
            city, name = m.group(2).strip().lower(), lines[i - 1]
            date = datetime.datetime.strptime(m.group(1), "%m/%d/%Y").date()
            near = city in VALLEY or city in LA_AREA
            if date < today or not (near or (city in SOCAL and MAJOR.search(name))):
                continue
            host = lines[i + 1] if i + 1 < len(lines) and lines[i + 1].startswith("Hosted by") else ""
            clock = re.search(r"\((\d{1,2}):(\d\d):\d\d ([AP]M)", line)
            key = matchup_hash(name, city)
            events[key] = {
                "fight_id": f"sfv-am-{date.isoformat()}-{key}", "kind": "event", "zone": "sfv",
                "country": "SAN FERNANDO VALLEY" if city in VALLEY else "SOCAL",
                "date": date.isoformat(), "venue": f"{city.title()}, CA",
                "fight_time": f"{clock[1]}:{clock[2]} {clock[3]} PT" if clock and clock[1] != "12" else "TBA",
                "broadcast": "In person", "weight_class": "Amateur", "is_title_fight": False,
                "headline": name, "summary": host,
            }
    print(f"[INFO] USA Boxing local events found: {len(events)}")
    if not events:
        print("[WARN] USA Boxing returned no local events; check the page or robots.txt")
    return list(events.values())


def check_schedules(fights):
    pages = []
    for url in SCHEDULE_URLS:
        if not allowed(url):
            print(f"[SKIP] robots.txt does not allow {url}")
            continue
        try:
            pages.append((url, page_lines(fetch_feed_bytes(url).decode("utf-8", "ignore"))))
        except Exception as exc:
            print(f"[WARN] Schedule page failed {url}: {exc}")
    for fight in fights:
        if fight.get("kind") == "event":
            continue
        names = [fight[c]["name"].replace(" Jr", "").split()[-1].lower() for c in ("fighter_a", "fighter_b")]
        day = datetime.date.fromisoformat(fight["date"])
        found, venues = [], []
        for url, lines in pages:
            block = block_for(lines, names)
            if not block:
                continue
            start = find_start(block, day)
            venues += [v.strip() for v in VENUE_RE.findall(block)[:1]]
            found.append(start.astimezone(ZoneInfo(ZONES["PT"])))
            print(f"[TIME] {fight['headline']}: {found[-1]:%b %d %H:%M} PT from {url}")
            if fight.get("broadcast", "TBA") == "TBA":
                fight["broadcast"] = extract_broadcast(block)
        if venues and fight.get("venue", "").endswith("TBA"):
            fight["venue"] = max(venues, key=venues.count)
        if found:  # most common wins; ties go to the earliest listed source
            best = max(found, key=found.count)
            note = f"{found.count(best)} of {len(found)} sources agree" if len(found) > 1 else "1 source"
            fight["fight_time"] = show_time(best, day, note)


def add_time_and_network(fight, articles):
    """Read every article about this bout, not only the one that announced it."""
    names = [fight[c]["name"].replace(" Jr", "").split()[-1].lower() for c in ("fighter_a", "fighter_b")]
    day = datetime.date.fromisoformat(fight["date"])
    related = [a for a in articles if all(n in a[2].lower() for n in names)]
    related.sort(key=lambda a: not re.search(r"start time|how to watch|ring ?walk", a[0], re.I))
    for title, link, text in related[:5]:
        if link and "news.google.com" not in link:
            try:
                page = fetch_feed_bytes(link).decode("utf-8", "ignore")
                paras = [strip_html(x) for x in re.findall(r"<p[\s>].*?</p>", page, re.S)]
                text += " " + " ".join(x for x in paras if any(n in x.lower() for n in names)
                                       or re.search(r"ring ?walk|main card", x, re.I))
            except Exception as exc:
                print(f"[WARN] Article fetch failed {link}: {exc}")
        if fight.get("broadcast", "TBA") == "TBA":
            fight["broadcast"] = extract_broadcast(text)
        if fight.get("fight_time", "TBA") == "TBA":
            fight["fight_time"] = format_time(text, day) or "TBA"


def apply_overrides(fights):
    """Optional data/overrides.json: {"Surname vs Surname": {"fight_time": "...", "broadcast": "..."}}"""
    try:
        with open(os.path.join("data", "overrides.json"), encoding="utf-8") as src:
            overrides = json.load(src)
    except FileNotFoundError:
        return
    except ValueError as exc:
        print(f"[WARN] overrides.json is not valid JSON: {exc}")
        return
    for key, values in overrides.items():
        names = re.split(r"\s+vs\.?\s+", key.lower())
        for fight in fights:
            if all(n in fight.get("headline", "").lower() for n in names):
                fight.update(values)


def main():
    today = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date()
    previous = load_existing_fights()
    articles = []
    bouts, feeds_ok = scrape_bouts(today, articles)
    try:
        local, local_ok = scrape_local(today)
    except Exception as exc:
        print(f"[WARN] CSAC schedule failed: {exc}")
        local, local_ok = [], False

    try:
        amateur = scrape_amateur(today)
    except Exception as exc:
        print(f"[WARN] USA Boxing list failed: {exc}")
        amateur = []
    # keep every local listing already saved until its date passes; fresh scrapes update them
    earlier = [f for f in previous if f.get("zone") == "sfv" and f.get("date", "") >= today.isoformat()]
    amateur = list({f["fight_id"]: f for f in [*earlier, *amateur]}.values())
    print(f"[INFO] Local listings kept: {len(amateur)}")

    def upcoming(f):
        return f.get("date", "") >= today.isoformat()

    # keep earlier verified bouts that have aged out of the feeds
    merged = {f["fight_id"]: f for f in previous
              if upcoming(f) and f.get("zone") == "global" and not any("{{" in str(v) for c in ("fighter_a", "fighter_b") for v in f[c].values())}
    for f in bouts:  # keep a time or network found on an earlier run
        old = merged.get(f["fight_id"], {})
        for field in ("fight_time", "broadcast", "venue"):
            if f[field] in ("TBA", "Confirmed Venue TBA") and old.get(field):
                f[field] = old[field]
        merged[f["fight_id"]] = f
    for f in merged.values():
        add_time_and_network(f, articles)
    check_schedules(list(merged.values()))
    if not local_ok:
        local = [f for f in previous if upcoming(f) and f.get("kind") == "event" and f.get("weight_class") != "Amateur"]
    if not feeds_ok and not local_ok:
        print("[GUARD] All sources failed; keeping existing file.")
        return
    fights = sorted([*merged.values(), *local, *amateur], key=lambda f: f["date"])
    apply_overrides(fights)
    with open(DATA_PATH, "w", encoding="utf-8") as out:
        json.dump({"last_updated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   "fights": fights}, out, indent=2, ensure_ascii=False)
    print(f"[OK] {len(merged)} verified bouts, {len(local)} local shows.")


if __name__ == "__main__":
    main()