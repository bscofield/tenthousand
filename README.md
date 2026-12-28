# tenthousand.fm

Static website for the Ten Thousand podcast. GitHub Pages serves `docs/`.
The RSS feed and audio stay on Anchor (Spotify for Creators).

- `python3 build.py --serve` builds and previews at http://localhost:8000
- `python3 build.py --fetch` pulls the latest feed, then rebuilds (run after publishing or editing an episode)

`docs/` is generated; edit `build.py`, `static/` or `data/` instead.
Transcripts live in `data/transcripts/` as `[seconds, text]` lines and are not in the feed.
`backup/` (MP3s, original feed, artwork, old site HTML) is deliberately not in git; keep a copy elsewhere.
