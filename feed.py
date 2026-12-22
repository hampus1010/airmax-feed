"""Air Max 1000 news from Sneaker News, House of Heat and Complex -> Discord."""
import html, json, os, re, sys, time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote
import requests

SEEN_FILE = "seen.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; airmax-feed/1.0)"}
HOOKS = [h for h in (os.environ.get("DISCORD_WEBHOOK", "").strip(),
                     os.environ.get("DISCORD_WEBHOOK_FRIEND", "").strip()) if h]
ROLE_ID = re.sub(r"\D", "", os.environ.get("DISCORD_ROLE_ID", ""))
MATCH = re.compile(r"(?:air[\s_-]*max|\bam)[\s_-]*1000(?!\d)", re.I)


def google(site):
    q = quote(f'("air max 1000" OR "airmax 1000") site:{site}')
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


# (source, feed url). Google News is the backup, and the only route for House of Heat.
FEEDS = [("Sneaker News", "https://sneakernews.com/feed/"),
         ("Complex", "https://www.complex.com/index.xml"),
         ("Sneaker News", google("sneakernews.com")),
         ("Complex", google("complex.com")),
         ("House of Heat", google("houseofheat.co"))]


def parse(xml, source):
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title = html.unescape(it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        extra = " ".join([it.findtext("description") or ""] + [c.text or "" for c in it.findall("category")])
        if not title or not link or not MATCH.search(f"{title} {link} {extra}"):
            continue
        title = re.sub(rf"\s+-\s+(?:{source}|{source.replace(' ', '')}(?:\.com|\.co)?)$", "", title, flags=re.I)
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).timestamp()
        except Exception:
            when = 0
        key = source + "|" + re.sub(r"\W+", "", title.lower())  # same story from two feeds posts once
        out.append({"key": key, "title": title, "link": link, "source": source, "when": when})
    return out


def post(a):
    body = {"content": (f"<@&{ROLE_ID}> " if ROLE_ID else "") + f"**{a['source']}**: {a['title']}\n{a['link']}",
            "allowed_mentions": {"roles": [ROLE_ID] if ROLE_ID else []}}
    sent = False
    for i, hook in enumerate(HOOKS):
        if i:  # no role ping on the friend's server
            body = {"content": f"**{a['source']}**: {a['title']}\n{a['link']}", "allowed_mentions": {"parse": []}}
        try:
            requests.post(hook, json=body, timeout=15).raise_for_status()
            sent = True
        except Exception as e:
            print(f"discord post failed: {type(e).__name__}")  # never print the webhook URL
    time.sleep(1.5)
    return sent


def main():
    if not HOOKS:
        sys.exit("ERROR: add the DISCORD_WEBHOOK secret")
    found, ok = {}, 0
    for source, url in FEEDS:
        try:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            items = parse(r.content, source)
            ok += 1
            print(f"{source}: {len(items)} matches from {url.split('?')[0]}")
            for a in items:
                found.setdefault(a["key"], a)
        except Exception as e:
            print(f"ERROR {source} {url.split('?')[0]}: {e}")
    if not ok:
        sys.exit("ERROR: every feed failed")
    first = not os.path.exists(SEEN_FILE)
    seen = set() if first else set(json.load(open(SEEN_FILE)))
    new = sorted((a for k, a in found.items() if k not in seen), key=lambda a: a["when"])
    if first and new:  # first run: show only the 5 newest, remember the rest
        seen |= {a["key"] for a in new[:-5]}
        new = new[-5:]
    for a in new:
        if post(a):
            seen.add(a["key"])
    print(f"{len(new)} new")
    if found:
        json.dump(sorted(seen), open(SEEN_FILE, "w"), indent=1)


if __name__ == "__main__":
    main()
