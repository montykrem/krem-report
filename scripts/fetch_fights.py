import datetime
import hashlib
import json
import os
import re
from email.utils import parsedate_to_datetime
import feedparser

RSS_FEEDS = [
    ("global", "https://www.boxingscene.com/rss.xml"),
    ("global", "https://www.badlefthook.com/rss/index.xml"),
    ("global", "https://www.skysports.com/rss/12040"),
    ("global", "https://www.boxingnews24.com/feed/"),
]

REJECT_KEYWORDS = [
    "results", "recap", "scorecard", "reaction", "highlights", "knocked out",
    "stopped", "defeats", "beats", "post-fight", "weigh-in results", "rumor", "gossip"
]

SFV_KEYWORDS = [
    "van nuys", "reseda", "burbank", "north hollywood", "woodland hills",
    "pacoima", "canoga park", "san fernando valley", "818", "socal"
]

COUNTRY_MAP = {
    "uk": "UK", "london": "UK", "manchester": "UK", "glasgow": "UK",
    "ireland": "IRELAND", "dublin": "IRELAND", "belfast": "IRELAND",
    "saudi": "SAUDI ARABIA", "riyadh": "SAUDI ARABIA",
    "japan": "JAPAN", "tokyo": "JAPAN",
    "brazil": "BRAZIL", "sao paulo": "BRAZIL",
    "mexico": "MEXICO", "guadalajara": "MEXICO", "monterrey": "MEXICO",
    "las vegas": "USA", "new york": "USA", "los angeles": "USA", "usa": "USA"
}

DATA_PATH = os.path.join("data", "fights.json")


def parse_entry_date(entry) -> datetime.date:
    for attr in ("published_parsed", "updated_parsed"):
        t = getattr(entry, attr, None)
        if t:
            return datetime.date(t.tm_year, t.tm_mon, t.tm_mday)
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, "")
        if raw:
            try:
                return parsedate_to_datetime(raw).date()
            except Exception:
                pass
    return datetime.date.today()


def detect_zone_and_country(text: str):
    low = text.lower()
    if any(k in low for k in SFV_KEYWORDS):
        return "sfv", "818 SFV"
    for k, country in COUNTRY_MAP.items():
        if k in low:
            return "global", country
    return "global", "GLOBAL"


def extract_fighters(title: str):
    match = re.split(r"\s+(?:vs\.?|versus|v\.?)\s+", title, maxsplit=1, flags=re.IGNORECASE)
    if len(match) == 2:
        left = re.sub(r"^[^:]+:\s*", "", match[0]).strip()
        right = re.split(r"\s+[-–—|:]\s+", match[1])[0].strip()
        if left and right and len(left) < 40 and len(right) < 40:
            return left, right
    return None, None


def matchup_key(fighter_a: str, fighter_b: str) -> str:
    pair = sorted([fighter_a.strip().lower(), fighter_b.strip().lower()])
    return hashlib.sha1(f"{pair[0]}|{pair[1]}".encode("utf-8")).hexdigest()[:12]


def load_existing() -> dict:
    if not os.path.exists(DATA_PATH):
        return {"last_updated": None, "fights": []}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("fights"), list):
                return data
    except Exception:
        pass
    return {"last_updated": None, "fights": []}


def main():
    today = datetime.date.today()
    existing = load_existing()
    existing_fights = existing.get("fights", [])

    fetched = []
    any_feed_ok = False

    for default_zone, url in RSS_FEEDS:
        try:
            feed = feedparser.parse(url)
            entries = getattr(feed, "entries", []) or []
            if entries:
                any_feed_ok = True
            for entry in entries:
                title = (getattr(entry, "title", "") or "").strip()
                summary = (getattr(entry, "summary", "") or "").strip()
                combined = f"{title} {summary}".lower()

                if any(bad in combined for bad in REJECT_KEYWORDS):
                    continue

                fighter_a, fighter_b = extract_fighters(title)
                if not fighter_a or not fighter_b:
                    continue

                entry_date = parse_entry_date(entry)
                if entry_date < today:
                    continue

                zone, country = detect_zone_and_country(f"{title} {summary}")
                if zone == "global" and default_zone == "sfv":
                    zone = "sfv"

                is_title = any(w in combined for w in ("title", "undisputed", "belt", "championship", "interim"))
                fight_id = f"{zone}-{entry_date.isoformat()}-{matchup_key(fighter_a, fighter_b)}"

                fetched.append({
                    "fight_id": fight_id,
                    "zone": zone,
                    "country": country,
                    "date": entry_date.isoformat(),
                    "fight_time": "Check Broadcast Listings (PT / ET / GMT)",
                    "venue": "Confirmed Venue TBA",
                    "broadcast": "TBA",
                    "weight_class": "Championship / Feature",
                    "is_title_fight": is_title,
                    "priority": 85 if is_title else 65,
                    "headline": title,
                    "fighter_a": {"name": fighter_a, "nickname": "", "record": "", "age": "", "height": "", "reach": "", "stance": "", "hometown": ""},
                    "fighter_b": {"name": fighter_b, "nickname": "", "record": "", "age": "", "height": "", "reach": "", "stance": "", "hometown": ""}
                })
        except Exception:
            continue

    # Merge & deduplicate by matchup + date, keeping existing enriched fields if present
    merged_by_key = {}

    for f in existing_fights:
        f_date = str(f.get("date", ""))
        if f_date and f_date < today.isoformat():
            continue
        fa = (f.get("fighter_a") or {}).get("name", "")
        fb = (f.get("fighter_b") or {}).get("name", "")
        key = f"{matchup_key(fa, fb)}|{f_date}" if (fa and fb) else f.get("fight_id", "")
        merged_by_key[key] = f

    for f in fetched:
        fa = (f.get("fighter_a") or {}).get("name", "")
        fb = (f.get("fighter_b") or {}).get("name", "")
        key = f"{matchup_key(fa, fb)}|{f['date']}"
        if key in merged_by_key:
            prev = merged_by_key[key]
            # Preserve any richer tale-of-the-tape or time/network fields already stored
            for k in ("fight_time", "venue", "broadcast", "weight_class", "country", "zone"):
                if prev.get(k) and prev.get(k) not in ("TBA", "Confirmed Venue TBA", "Check Broadcast Listings (PT / ET / GMT)"):
                    f[k] = prev[k]
            for corner in ("fighter_a", "fighter_b"):
                for stat in ("nickname", "record", "age", "height", "reach", "stance", "hometown"):
                    if (prev.get(corner) or {}).get(stat):
                        f[corner][stat] = prev[corner][stat]
        merged_by_key[key] = f

    final_fights = sorted(merged_by_key.values(), key=lambda x: str(x.get("date", "")))

    # Safety guard: never overwrite non-empty data/fights.json with an empty list
    if not final_fights and existing_fights:
        print("Scraper returned 0 upcoming fights; preserving existing data/fights.json.")
        return

    if not any_feed_ok and existing_fights:
        print("All RSS feeds unreachable; preserving existing data/fights.json.")
        return

    os.makedirs("data", exist_ok=True)
    payload = {
        "last_updated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fights": final_fights
    }
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"Saved {len(final_fights)} upcoming bouts to {DATA_PATH}.")


if __name__ == "__main__":
    main()
