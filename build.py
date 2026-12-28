#!/usr/bin/env python3
"""Build tenthousand.fm into docs/ from data/feed.xml and data/transcripts/.

  python3 build.py            build the site
  python3 build.py --fetch    refresh data/feed.xml first, then build
  python3 build.py --serve    build, then preview at http://localhost:8000
"""
import functools, html, http.server, json, os, re, shutil, sys, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
SITE = "https://tenthousand.fm"
FEED = "https://anchor.fm/s/da647d0c/podcast/rss"
EMAIL = "tenthousandfm@gmail.com"
SEASONS = {1: "Software", 2: "Philosophy", 3: "Fiction"}
SUBSCRIBE = [
    ("Apple Podcasts", "https://podcasts.apple.com/us/podcast/ten-thousand/id1743798325"),
    ("Spotify", "https://open.spotify.com/show/1es7KOX7fplQjlSuHGYQ2x"),
    ("Overcast", "https://overcast.fm/itunes1743798325"),
    ("Pocket Casts", "https://pca.st/itunes/1743798325"),
    ("Castro", "https://castro.fm/itunes/1743798325"),
    ("RSS", FEED),
]
# Old URLs that no longer have a page of their own.
REDIRECTS = {
    "episodes": "/#episodes",
    "podcast/ten-thousand": "/",
    "contact": "/about#contact",
    **{f"season/{n}": f"/#season-{n}" for n in SEASONS},
}
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
esc = html.escape


class Clean(HTMLParser):
    """Keep only simple formatting and http(s)/mailto links."""
    KEEP = {"p", "ul", "ol", "li", "em", "strong", "br"}

    def __init__(self, source):
        super().__init__()
        self.out, self.links = [], []
        self.feed(source.replace("\u2060", ""))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            ok = href.startswith(("http://", "https://", "mailto:"))
            self.links.append(ok)
            if ok:
                self.out.append(f'<a href="{esc(href)}">')
        elif tag in self.KEEP:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag == "a":
            if self.links and self.links.pop():
                self.out.append("</a>")
        elif tag in self.KEEP and tag != "br":
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        self.out.append(esc(data, quote=False))

    def html(self):
        return re.sub(r"<p>(\s|<br>)*</p>\s*", "", "".join(self.out)).strip()


def slugify(title):
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"[()']", "", title.lower())).strip("-")


def load():
    channel = ET.parse(ROOT / "data/feed.xml").getroot().find("channel")
    episodes = []
    for item in channel.findall("item"):
        title = item.findtext("title").strip()
        slug = slugify(title)
        notes = Clean(item.findtext("description")).html()
        paragraphs = [re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", p))).strip()
                      for p in re.findall(r"<p>(.*?)</p>", notes, re.S)]
        # Skip one-line greetings when choosing the summary.
        summary = next((p for p in paragraphs if len(p) > 90), paragraphs[0])
        h, m, s = map(int, item.findtext(IT + "duration").split(":"))
        transcript = ROOT / f"data/transcripts/{slug}.json"
        episodes.append({
            "title": title, "slug": slug, "notes": notes, "summary": summary,
            "date": parsedate_to_datetime(item.findtext("pubDate")),
            "minutes": max(1, round((h * 3600 + m * 60 + s) / 60)),
            "season": int(item.findtext(IT + "season") or 1),  # the trailer has none
            "audio": item.find("enclosure").get("url"),
            "transcript": json.loads(transcript.read_text("utf8")) if transcript.exists() else [],
        })
    episodes.sort(key=lambda e: e["date"], reverse=True)
    return channel.findtext(IT + "summary").replace(" -- ", " \u2014 "), episodes


def meta(e):
    d = e["date"]
    return f'<p class="meta"><time datetime="{d:%Y-%m-%d}">{d:%B} {d.day}, {d.year}</time> · {e["minutes"]} min</p>'


def player(e):
    return f'<audio controls preload="none" src="{esc(e["audio"])}" aria-label="Play {esc(e["title"])}"></audio>'


def subscribe():
    return '<ul class="subscribe">' + "".join(
        f'<li><a href="{esc(u)}">{esc(n)}</a></li>' for n, u in SUBSCRIBE) + "</ul>"


def page(path, title, description, body, home=False):
    url = SITE + path
    brand = "" if home else '<a class="brand" href="/">Ten Thousand</a>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{url}">
<meta property="og:type" content="website">
<meta property="og:image" content="{SITE}/artwork.jpg">
<link rel="icon" href="/icon.png">
<link rel="alternate" type="application/rss+xml" title="Ten Thousand" href="{FEED}">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=League+Spartan:wght@600;700&amp;family=Roboto:ital,wght@0,400;0,500;1,400&amp;display=swap">
<link rel="stylesheet" href="/style.css">
</head>
<body>
<header class="{'hero' if home else 'bar'}">
<nav>{brand}<a href="/#episodes">Episodes</a><a href="/about">About</a></nav>
"""  + body + f"""
<footer><p>© Ben Scofield</p><p><a href="mailto:{EMAIL}">{EMAIL}</a></p></footer>
</body>
</html>
"""


def home(about, episodes):
    latest = episodes[0]
    echoes = "".join(f'<span style="opacity:{o}">Ten Thousand</span>' for o in (.75, .5, .32, .18, .08))
    body = f"""<div class="wordmark"><p class="tag">a podcast about expertise</p>
<h1>Ten Thousand</h1><div aria-hidden="true">{echoes}</div></div>
</header>
<main>
<section class="intro"><p>{esc(about)}</p>{subscribe()}</section>
<section class="latest"><h2>Latest episode</h2>
<h3><a href="/episode/{latest['slug']}">{esc(latest['title'])}</a></h3>
{meta(latest)}<p>{esc(latest['summary'])}</p>{player(latest)}</section>
<div id="episodes">
"""
    for n in sorted({e["season"] for e in episodes}, reverse=True):
        name = f": {SEASONS[n]}" if n in SEASONS else ""
        rows = "".join(f"""<li><h3><a href="/episode/{e['slug']}">{esc(e['title'])}</a></h3>
{meta(e)}<p>{esc(e['summary'])}</p></li>
""" for e in episodes if e["season"] == n)
        body += f'<section class="season" id="season-{n}"><h2>Season {n}{name}</h2><ol>{rows}</ol></section>\n'
    return page("/", "Ten Thousand: a podcast about expertise", about, body + "</div>\n</main>", home=True)


def transcript(lines):
    if not lines:
        return ""
    # Source lines break mid-sentence; join them until one ends a sentence.
    paragraphs, start, words = [], None, []
    for seconds, text in lines:
        if start is None:
            start = seconds
        words.append(text)
        if re.search(r"[.?!][\"'”’]?$", text):
            paragraphs.append((start, " ".join(words)))
            start, words = None, []
    if words:
        paragraphs.append((start, " ".join(words)))
    rows = "".join(
        f'<p><button type="button" data-t="{t}" aria-label="Play from {t // 60}:{t % 60:02}">'
        f'{t // 60}:{t % 60:02}</button><span>{esc(text)}</span></p>\n' for t, text in paragraphs)
    return f"""<section class="transcript"><h2>Transcript</h2>
<p class="note">Select a time to play from there.</p>
{rows}</section>
<script>
document.querySelector('.transcript').addEventListener('click', e => {{
  const b = e.target.closest('button'); if (!b) return;
  const a = document.querySelector('audio'), t = +b.dataset.t;
  if (a.readyState) a.currentTime = t;
  else a.addEventListener('loadedmetadata', () => a.currentTime = t, {{once: true}});
  a.play();
}});
</script>"""


def episode(e, newer, older):
    links = "".join(f'<a href="/episode/{x["slug"]}"><small>{label}</small>{esc(x["title"])}</a>'
                    for label, x in (("Previous", older), ("Next", newer)) if x)
    body = f"""</header>
<main><article>
<h1>{esc(e['title'])}</h1>{meta(e)}
<div class="player">{player(e)}</div>
<div class="notes">{e['notes']}</div>
{transcript(e['transcript'])}
</article>
<nav class="more" aria-label="More episodes">{links}</nav>
</main>"""
    return page(f"/episode/{e['slug']}", f"{e['title']} | Ten Thousand", e["summary"], body)


def write(path, text):
    target = OUT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, "utf8")


def build():
    about, episodes = load()
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "static", OUT)
    write("index.html", home(about, episodes))
    # Files are named foo.html because GitHub Pages serves them at /foo,
    # which keeps the old site's URLs working exactly.
    for i, e in enumerate(episodes):
        write(f"episode/{e['slug']}.html", episode(
            e, episodes[i - 1] if i else None, episodes[i + 1] if i + 1 < len(episodes) else None))
    write("about.html", page("/about", "About | Ten Thousand", about, f"""</header>
<main><article><h1>About</h1><div class="notes"><p>{esc(about)}</p>
<p>Ten Thousand is hosted by Ben Scofield.</p></div>
<h2>Listen</h2>{subscribe()}
<h2 id="contact">Contact</h2><p>Questions are welcome at <a href="mailto:{EMAIL}">{EMAIL}</a>.</p>
</article></main>"""))
    write("404.html", page("/404", "Page not found | Ten Thousand", "Page not found", """</header>
<main><article><h1>Page not found</h1><p><a href="/#episodes">See all episodes</a></p></article></main>"""))
    for old, new in REDIRECTS.items():
        write(f"{old}.html", f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Ten Thousand</title>'
              f'<link rel="canonical" href="{SITE}{new}"><meta http-equiv="refresh" content="0; url={new}">'
              f'<a href="{new}">This page has moved</a></html>\n')
    urls = ["/", "/about"] + [f"/episode/{e['slug']}" for e in episodes]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"<url><loc>{SITE}{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    write("CNAME", "tenthousand.fm\n")
    write(".nojekyll", "")
    print(f"Built {len(episodes)} episodes into {OUT}")


class Preview(http.server.SimpleHTTPRequestHandler):
    """Serve /foo from foo.html, as GitHub Pages does."""
    def translate_path(self, path):
        p = super().translate_path(path)
        return p + ".html" if not os.path.exists(p) or (os.path.isdir(p) and os.path.exists(p + ".html")) else p


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        with urllib.request.urlopen(FEED, timeout=30) as r:
            data = r.read()
        ET.fromstring(data)  # don't replace a good copy with a broken one
        (ROOT / "data/feed.xml").write_bytes(data)
    build()
    if "--serve" in sys.argv:
        print("Preview: http://localhost:8000")
        http.server.ThreadingHTTPServer(("127.0.0.1", 8000), functools.partial(Preview, directory=str(OUT))).serve_forever()
