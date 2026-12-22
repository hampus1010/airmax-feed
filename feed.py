"""Air Max news from sneaker sites -> Discord."""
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
MATCH = re.compile(r"air[\s_-]*max", re.I)  # all Air Max news
MAX_AGE = 14 * 86400   # ignore articles older than 14 days
MAX_POSTS = 5          # per run, newest first


def google(site):
    q = quote(f'("air max" OR "airmax") site:{site} when:14d')
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


# (source, feed url). Google News is the backup, and the only route for House of Heat.
FEEDS = [("Sneaker News", "https://sneakernews.com/feed/"),
         ("Complex", "https://www.complex.com/index.xml"),
         ("Sneaker Bar Detroit", "https://sneakerbardetroit.com/feed/"),
         ("Sneaker Files", "https://www.sneakerfiles.com/feed/"),
         ("Nice Kicks", "https://www.nicekicks.com/feed/"),
         ("Sneaker News", google("sneakernews.com")),
         ("Complex", google("complex.com")),
         ("House of Heat", google("houseofheat.co"))]


def picture(it):
    """The article's picture, if the feed has one (Google News feeds don't)."""
    for c in it:
        tag = c.tag.rsplit("}", 1)[-1]
        if c.get("url") and (tag in ("content", "thumbnail") or
                             (tag == "enclosure" and c.get("type", "").startswith("image"))):
            return c.get("url")
    body = "".join(c.text or "" for c in it if c.tag.rsplit("}", 1)[-1] in ("encoded", "description"))
    m = re.search(r"""<img[^>]+src=["'](https?://[^"']+)""", body)
    return html.unescape(m.group(1)) if m else None


def parse(xml, source):
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title = html.unescape(it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        extra = " ".join(c.text or "" for c in it.findall("category"))
        if not title or not link or not MATCH.search(f"{title} {link} {extra}"):
            continue
        title = re.sub(rf"\s+-\s+(?:{source}|{source.replace(' ', '')}(?:\.com|\.co)?)$", "", title, flags=re.I)
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).timestamp()
        except Exception:
            when = 0
        if when and time.time() - when > MAX_AGE:
            continue
        key = source + "|" + re.sub(r"\W+", "", title.lower())  # same story from two feeds posts once
        shown = re.sub(r"\s+[-|]\s+House of Heat\S*$", "", title, flags=re.I)
        out.append({"key": key, "title": shown, "link": link, "source": source, "when": when,
                    "image": picture(it)})
    return out


def post(a):
    # a card with a clickable headline, so the long link is never shown
    card = {"author": {"name": a["source"]}, "title": a["title"][:250], "url": a["link"], "color": 0x57F287}
    if a["image"]:
        card["image"] = {"url": a["image"]}
    if a["when"]:
        card["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(a["when"]))
    body = {"embeds": [card], "allowed_mentions": {"roles": [ROLE_ID] if ROLE_ID else []}}
    if ROLE_ID:
        body["content"] = f"<@&{ROLE_ID}>"
    sent = False
    for i, hook in enumerate(HOOKS):
        if i:  # no role ping on the friend's server
            body = {"embeds": [card], "allowed_mentions": {"parse": []}}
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
            pics = sum(1 for a in items if a["image"])
            print(f"{source}: {len(items)} matches ({pics} with picture) from {url.split('?')[0]}")
            for a in items:
                found.setdefault(a["key"], a)
        except Exception as e:
            print(f"ERROR {source} {url.split('?')[0]}: {e}")
    if not ok:
        sys.exit("ERROR: every feed failed")
    seen = set(json.load(open(SEEN_FILE))) if os.path.exists(SEEN_FILE) else set()
    new = sorted((a for k, a in found.items() if k not in seen), key=lambda a: a["when"])
    seen |= {a["key"] for a in new[:-MAX_POSTS]}  # no floods: older ones are only remembered
    new = new[-MAX_POSTS:]
    for a in new:
        if post(a):
            seen.add(a["key"])
    print(f"{len(new)} new")
    if found:
        json.dump(sorted(seen), open(SEEN_FILE, "w"), indent=1)


if __name__ == "__main__":
    main()
