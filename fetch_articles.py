import hashlib, html, json, re, sys, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

POSTS = "posts.json"
MAX_AUTO = 15        # most auto articles shown on the site
MAX_PER_SOURCE = 4   # so one site does not take over
MAX_AGE_DAYS = 21    # ignore anything older than this

# (name, feed address, needs_keyword_filter)
FEEDS = [
    ("KDnuggets", "https://www.kdnuggets.com/feed", True),
    ("Towards Data Science", "https://towardsdatascience.com/feed", True),
    ("Analytics Vidhya", "https://www.analyticsvidhya.com/feed", True),
    ("InfoWorld", "https://www.infoworld.com/category/analytics/index.rss", True),
    ("AI News", "https://www.artificialintelligence-news.com/feed/rss/", True),
    # Google News searches: these bring in job market and tool update headlines
    ("Google News", "https://news.google.com/rss/search?q=%22data+analyst%22+hiring+OR+jobs+India&hl=en-IN&gl=IN&ceid=IN:en", False),
    ("Google News", "https://news.google.com/rss/search?q=%22Power+BI%22+OR+%22SQL%22+analytics+update&hl=en-IN&gl=IN&ceid=IN:en", False),
]

KEEP = re.compile(r"data analy|analytics|\bsql\b|power ?bi|tableau|excel|python|pandas|dashboard|business intelligence|visuali[sz]ation|statistic|data science|data scientist|\bai\b|\bllm|agent|copilot|career|hiring|\bjobs?\b|interview|skills", re.I)
SKIP = re.compile(r"sponsored|webinar|podcast", re.I)


def tag_for(title):
    t = title.lower()
    if re.search(r"hiring|\bjobs?\b|career|salary|layoff|interview|recruit|workforce|employ", t):
        return "Job Market"
    if re.search(r"\bai\b|\bllm|agent|gpt|copilot|genai|generative|chatbot|gemini|claude", t):
        return "AI"
    return "Skills"


def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for el in root.iter():
        n = local(el.tag)
        if n not in ("item", "entry"):
            continue
        title = link = date = ""
        for ch in el:
            c = local(ch.tag)
            if c == "title":
                title = clean(ch.text)
            elif c == "link":
                link = (ch.attrib.get("href") or ch.text or "").strip() if n == "entry" else (ch.text or "").strip()
            elif c in ("pubDate", "published", "updated", "date") and not date:
                date = (ch.text or "").strip()
        out.append((title, link, parse_date(date)))
    return out


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_AGE_DAYS)
    found, per_source = [], {}
    for name, url, need_filter in FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; GrindWithRitikBot/1.0)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                items = read_feed(r.read())
        except Exception as e:
            print("FAILED", name, "->", e)
            continue
        kept = 0
        for title, link, d in items:
            if not title or not link.startswith("http") or d is None or d < cutoff or d > now + timedelta(days=1):
                continue
            if SKIP.search(title) or (need_filter and not KEEP.search(title)):
                continue
            src = name
            if name == "Google News" and " - " in title:        # "Headline - Publisher"
                title, src = title.rsplit(" - ", 1)
            found.append({"title": title[:160], "url": link, "date": d.strftime("%Y-%m-%d"), "ts": d.timestamp(), "src": src.strip()})
            kept += 1
        print("OK", name, "->", len(items), "items,", kept, "kept")

    seen, picked = set(), []
    for a in sorted(found, key=lambda a: a["ts"], reverse=True):
        key = re.sub(r"\W+", "", a["title"].lower())
        if key in seen or per_source.get(a["src"], 0) >= MAX_PER_SOURCE:
            continue
        seen.add(key)
        per_source[a["src"]] = per_source.get(a["src"], 0) + 1
        picked.append(a)
        if len(picked) >= MAX_AUTO:
            break
    if not picked:
        sys.exit("No articles found, keeping posts.json as it is")

    data = json.load(open(POSTS, encoding="utf-8"))       # stops here if the file is broken
    keep = [p for p in data["posts"] if not str(p.get("id", "")).startswith("auto-art-")]
    new = [{
        "id": "auto-art-" + hashlib.md5(a["url"].encode()).hexdigest()[:8],
        "type": "article",
        "title": a["title"],
        "desc": "[%s] From %s" % (tag_for(a["title"]), a["src"]),
        "url": a["url"],
        "date": a["date"],
    } for a in picked]
    data["posts"] = new + keep
    with open(POSTS, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("added", len(new), "auto articles; total posts", len(data["posts"]))


if __name__ == "__main__":
    main()
