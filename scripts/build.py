"""Turn an episode script into an MP3 and refresh the podcast feed (served via GitHub Pages).

Usage: python scripts/build.py episodes/2026-10-07.md [episodes/2026-10-07-cyber.md ...]
Each file is one feed item. Its id is the file name without .md ("2026-10-07" for the
Morning Brief, "2026-10-07-cyber" for the Cyber Brief); the first 10 characters are the day.
Scripts made of story blocks (see SHOW.md) are voiced piece by piece by scripts/blocks.py.
Env:   GITHUB_REPOSITORY (owner/repo), TTS_VOICE (optional)
"""
import asyncio, json, os, re, sys, datetime, html, time
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = ROOT / "out"
VOICE = os.environ.get("TTS_VOICE") or "en-US-AvaMultilingualNeural"
RATE = os.environ.get("TTS_RATE") or "+0%"
KEEP = 60  # feed items kept (two a day: Morning Brief + Cyber Brief)
SHOW_TITLE = "Sophie's Morning Brief"
SHOW_DESC = "A daily 30-minute news briefing made just for Sophie: her interests, then the Cyber Watch."


def parse(md_path):
    text = Path(md_path).read_text(encoding="utf-8")
    meta = {}
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"')
        text = text[m.end():]
    chunks = []
    for para in re.split(r"\n\s*\n", text):
        p = para.strip()
        if not p:
            continue
        if p.startswith("#"):
            chunks.append(None)  # pause marker
            continue
        p = re.sub(r"[*_`>]", "", p)
        p = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", p)
        p = re.sub(r"\s+", " ", p)
        chunks.append(p)
    return meta, chunks


PIPER_VOICE = os.environ.get("PIPER_VOICE") or "en_US-lessac-high"
PIPER_DIR = ROOT / "voices"


async def edge_tts_once(text, path, attempts):
    import edge_tts
    for attempt in range(attempts):
        try:
            await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(path))
            if path.stat().st_size > 0:
                return True
        except Exception as e:  # network hiccups / throttling (403s)
            print(f"  edge retry {attempt + 1}: {str(e)[:120]}")
            await asyncio.sleep(min(60, 5 * (attempt + 1)))
    return False


_piper = None


def piper_tts(text, path):
    """Offline neural voice that runs on the GitHub runner itself (backup)."""
    global _piper
    import subprocess, wave
    from piper import PiperVoice
    if _piper is None:
        model = PIPER_DIR / f"{PIPER_VOICE}.onnx"
        if not model.exists():
            subprocess.run([sys.executable, "-m", "piper.download_voices", PIPER_VOICE,
                            "--download-dir", str(PIPER_DIR)], check=True)
        _piper = PiperVoice.load(str(model))
    wav = path.with_suffix(".wav")
    with wave.open(str(wav), "wb") as wf:
        _piper.synthesize_wav(text, wf)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ar", "24000",
                    "-ac", "1", "-b:a", "48k", str(path)], check=True)
    wav.unlink()


def pick_engine(sample, work):
    """Use the Microsoft voice if it answers; otherwise fall back to Piper for the whole episode."""
    if os.environ.get("TTS_ENGINE") == "piper":
        return "piper"
    probe = work / "probe.mp3"
    if asyncio.run(edge_tts_once(sample[:300], probe, 3)):
        return "edge"
    print("Microsoft voice unavailable; using the backup Piper voice.")
    return "piper"


def make_audio(chunks, mp3_path):
    import subprocess
    work = OUT / "parts"
    work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("*"):
        f.unlink()
    silence = work / "pause.mp3"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-t", "1.2", "-b:a", "48k", str(silence)], check=True)
    engine = pick_engine(next(c for c in chunks if c), work)
    print(f"Voice engine: {engine}")
    parts = []
    for i, c in enumerate(chunks):
        if c is None:
            parts.append(silence)
            continue
        p = work / f"{i:04d}.mp3"
        print(f"  voicing part {i + 1}/{len(chunks)}")
        if engine == "edge":
            if not asyncio.run(edge_tts_once(c, p, 6)):
                print("  Microsoft voice dropped mid-episode; switching to Piper for the rest.")
                engine = "piper"
        if engine == "piper":
            piper_tts(c, p)
        parts.append(p)
    listfile = work / "list.txt"
    listfile.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(listfile), "-ac", "1", "-ar", "24000", "-b:a", "48k",
                    str(mp3_path)], check=True)


def duration(mp3_path):
    from mutagen.mp3 import MP3
    return int(MP3(str(mp3_path)).info.length)


def is_cyber(ep_id):
    return ep_id.endswith("-cyber")


def day_of(ep_id):
    return ep_id[:10]


def dated_title(ep):
    """Prefix the title with a short date, e.g. "10.12.26 · Title" or "10.12.26 · Cyber · Title"."""
    short = datetime.date.fromisoformat(day_of(ep["date"])).strftime("%m.%d.%y")
    title = ep["title"]
    if title.startswith(short):
        return title
    return f"{short} · Cyber · {title}" if is_cyber(ep["date"]) else f"{short} · {title}"


def write_feed(episodes, repo):
    owner, name = repo.split("/")
    site = f"https://{owner.lower()}.github.io/{name}/"
    items = []
    for ep in episodes:
        # Cyber Brief at 05:00 UTC, Morning Brief at 05:01, so the Morning Brief lists first
        d = datetime.datetime.fromisoformat(day_of(ep["date"])).replace(
            hour=5, minute=0 if is_cyber(ep["date"]) else 1, tzinfo=datetime.timezone.utc)
        items.append(f"""    <item>
      <title>{html.escape(dated_title(ep))}</title>
      <description>{html.escape(ep['summary'])}</description>
      <pubDate>{format_datetime(d)}</pubDate>
      <guid isPermaLink="false">{ep['date']}</guid>
      <enclosure url="{ep['url']}" length="{ep['bytes']}" type="audio/mpeg"/>
      <itunes:duration>{ep['seconds']}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
    </item>""")
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>{SHOW_TITLE}</title>
    <link>{site}</link>
    <description>{SHOW_DESC}</description>
    <language>en-us</language>
    <itunes:author>Claude</itunes:author>
    <itunes:image href="{site}cover.jpg"/>
    <itunes:explicit>false</itunes:explicit>
    <itunes:block>Yes</itunes:block>
{chr(10).join(items)}
  </channel>
</rss>
"""
    (DOCS / "feed.xml").write_text(feed, encoding="utf-8")


def build_one(md_path, episodes, repo, audio=True):
    ep_id = Path(md_path).stem
    meta, chunks = parse(md_path)
    OUT.mkdir(exist_ok=True)
    mp3 = OUT / f"{ep_id}.mp3"
    import blocks
    if blocks.is_blocks(md_path):
        blocks.build_day(md_path, meta, mp3, audio)
    elif audio:
        make_audio(chunks, mp3)
    default_title = f"Cyber Brief {day_of(ep_id)}" if is_cyber(ep_id) else f"Morning Brief {ep_id}"
    episodes = [e for e in episodes if e["date"] != ep_id]
    episodes.append({
        "date": ep_id,
        "title": meta.get("title", default_title),
        "summary": meta.get("summary", ""),
        "url": f"https://{repo.split('/')[0].lower()}.github.io/{repo.split('/')[1]}/audio/{ep_id}.mp3",
        "bytes": mp3.stat().st_size,
        "seconds": duration(mp3),
    })
    print(f"Built {mp3} ({episodes[-1]['seconds'] // 60} min)")
    return episodes


def sort_key(e):
    # newest day first; within a day the Morning Brief before the Cyber Brief
    return (day_of(e["date"]), 0 if is_cyber(e["date"]) else 1)


def main(md_paths, audio=True):
    repo = os.environ.get("GITHUB_REPOSITORY", "owner/morning-brief")
    episodes = json.loads((DOCS / "episodes.json").read_text())
    for md_path in md_paths:
        episodes = build_one(md_path, episodes, repo, audio)
    episodes.sort(key=sort_key, reverse=True)
    dropped = episodes[KEEP:]
    episodes = episodes[:KEEP]
    (DOCS / "episodes.json").write_text(json.dumps(episodes, indent=2))
    (OUT / "dropped.txt").write_text("\n".join(e["date"] for e in dropped))
    write_feed(episodes, repo)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args, audio="--no-audio" not in sys.argv)
