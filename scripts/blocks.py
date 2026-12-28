"""Story-block episodes: one script a day, voiced as separate pieces that can be joined
into an episode of any length (by the phone page, and here for the regular feed episode).

Check a script before publishing it (no extra software needed):
    python3 scripts/blocks.py episodes/YYYY-MM-DD.md
"""
import asyncio, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = ROOT / "out"
KEEP_DAYS = 3          # days of pieces kept online for the phone page
BYTES_PER_SEC = 6000   # 48 kbps
WPM = 158              # how fast the voice reads
PARTS = {"open": "open", "headlines": "headlines", "bridge": "bridge", "close": "close",
         "open elijah": "open-elijah", "close elijah": "close-elijah"}
TOPICS = {"israel": "israel", "world": "world", "new york": "newyork", "jewish world": "jewish",
          "tech and ai": "tech", "business": "business", "entertainment": "entertainment",
          "fashion": "fashion", "art": "art", "travel": "travel", "wellness": "wellness",
          "cyber": "cyber"}
# Sections only Elijah's page uses, and tags that let it borrow stories from the main topics.
EXTRA = {"us politics": "uspolitics", "nhl": "nhl", "judaism": "judaism"}
TAGS = {"israeli politics", "us politics", "judaism"}


def body_of(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return text[m.end():] if m else text


def is_blocks(md_path):
    return bool(re.search(r"(?m)^### \[\d+\]", Path(md_path).read_text(encoding="utf-8")))


def script_hash(md_path):
    return hashlib.sha256(Path(md_path).read_bytes()).hexdigest()[:12]


def clean(p):
    p = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", p)
    p = re.sub(r"[*_`>]", "", p)
    return re.sub(r"\s+", " ", p).strip()


def parse_blocks(md_path):
    """-> (clips {id: [paragraphs]}, stories [{topic, rank, title, q, m}], problems [str])"""
    clips, stories, problems = {}, [], []
    topic, target = None, None
    text = body_of(Path(md_path).read_text(encoding="utf-8"))
    text = re.sub(r"(?m)^(#.*|\+\+\+\s*)$", r"\n\1\n", text)  # markers always stand alone
    for para in re.split(r"\n\s*\n", text):
        p = para.strip()
        if not p:
            continue
        if p.startswith("### "):
            m = re.match(r"### \[(\d+)\]\s*(.+)", p)
            if not m or not topic:
                problems.append(f"Story heading must look like '### [3] Title' inside a topic: {p[:60]}")
                target = None
                continue
            title, tags = m.group(2).strip(), []
            t = re.match(r"(.*?)\s*\{(.*)\}$", title)
            if t:
                title, tags = t.group(1), [x.strip().lower() for x in t.group(2).split(",") if x.strip()]
                problems += [f"Unknown tag '{x}' on '{title}'." for x in tags if x not in TAGS]
            sid = f"s{len(stories) + 1:02d}"
            stories.append({"id": sid, "topic": topic, "rank": int(m.group(1)),
                            "title": title, "tags": tags, "q": sid + "q", "m": None})
            target = sid + "q"
        elif p.startswith("## "):
            name = p[3:].strip().lower()
            topic = TOPICS.get(name) or EXTRA.get(name)
            if topic:
                target = "lead-" + topic
            elif name in PARTS:
                target = PARTS[name]
            else:
                target = None
                problems.append(f"Unknown section '{p}'. Use the exact names in SHOW.md.")
        elif p == "+++":
            if not stories or target != stories[-1]["q"]:
                problems.append(f"'+++' in the wrong place (after {target}); one per story, after the quick part.")
                continue
            stories[-1]["m"] = target = stories[-1]["id"] + "m"
        elif target:
            clips.setdefault(target, []).append(clean(p))
        else:
            problems.append(f"Text outside any section: {p[:60]}")
    for s in stories:
        if s["q"] not in clips:
            problems.append(f"Story '{s['title']}' has no quick part.")
        if s["m"] and s["m"] not in clips:
            s["m"] = None
    ranks = [s["rank"] for s in stories]
    for r in sorted({r for r in ranks if ranks.count(r) > 1}):
        problems.append(f"Rank [{r}] is used more than once.")
    for part in PARTS.values():
        if part not in clips:
            problems.append(f"Missing section: ## {part.replace('-', ' ').title()}")
    for t in dict.fromkeys(s["topic"] for s in stories):
        if f"lead-{t}" not in clips:
            problems.append(f"Topic '{t}' has no lead-in sentence before its first story.")
    return clips, stories, problems


def words(paras):
    return sum(len(p.split()) for p in paras or [])


def check(md_path):
    clips, stories, problems = parse_blocks(md_path)
    notes = []
    print("Estimated minutes per topic:")
    total = 0
    for t in TOPICS.values():
        mine = [s for s in stories if s["topic"] == t]
        w = sum(words(clips.get(s["q"])) + words(clips.get(s["m"])) for s in mine)
        total += w
        print(f"  {t}: {w / WPM:.1f} min, {len(mine)} stories")
    print(f"  TOTAL: {total / WPM:.1f} min, {total} words (extras not counted), {len(stories)} stories with extras")
    def size(some):
        return sum(words(clips.get(s["q"])) + words(clips.get(s["m"])) for s in some) / WPM
    print("Elijah's page (extra sections plus tagged stories):")
    for name in ("israeli politics", "us politics", "nhl", "judaism"):
        mine = [s for s in stories if s["topic"] == EXTRA.get(name) or name in s["tags"]]
        extra = [s for s in mine if s["topic"] in EXTRA.values()]
        print(f"  {name}: {size(mine):.1f} min, {len(mine)} stories ({size(extra):.1f} min only for him)")
    for s in stories:
        w = words(clips.get(s["q"]))
        if not 60 <= w <= 150:
            notes.append(f"Quick part of '{s['title']}' is {w} words (aim for 85-125).")
    if total / WPM < 45:
        notes.append("Under 45 minutes in total: the 40-minute preset may run short. Add real stories if there are any.")
    for n in notes:
        print("NOTE:", n)
    for p in problems:
        print("PROBLEM:", p)
    print("OK to publish" if not problems else "Fix the problems before publishing")
    return not problems


# ---------- audio ----------

def join_mp3(files, dest, tail=0.4):
    """Join pieces into one bare 48 kbps MP3 that can be glued to others byte by byte."""
    listfile = dest.with_suffix(".txt")
    listfile.write_text("".join(f"file '{Path(f).resolve()}'\n" for f in files))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
                    "-af", f"apad=pad_dur={tail}", "-ac", "1", "-ar", "24000", "-c:a", "libmp3lame",
                    "-b:a", "48k", "-reservoir", "0", "-write_xing", "0", "-id3v2_version", "0",
                    "-map_metadata", "-1", str(dest)], check=True)
    listfile.unlink()


async def edge_all(todo, budget_min):
    """Voice every paragraph with the usual voice, two at a time, patiently."""
    import build
    gate, started = asyncio.Semaphore(2), time.time()
    failed = set()

    async def one(text, path):
        async with gate:
            for wait in (0, 60, 180):
                if time.time() - started > budget_min * 60:
                    break
                await asyncio.sleep(wait)
                try:
                    if await asyncio.wait_for(build.edge_tts_once(text, path, 4), 300):
                        return
                except asyncio.TimeoutError:
                    print("  voice timed out, retrying")
            failed.add(path)

    await asyncio.gather(*(one(t, p) for t, p in todo))
    return failed


def voice_day(clips, stories, dest):
    """Voice all pieces into dest/. Returns the stories that made it."""
    import build
    work = OUT / "parts"
    work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("*"):
        f.unlink()
    dest.mkdir(parents=True, exist_ok=True)
    pieces = {cid: [(p, work / f"{cid}-{i:02d}.mp3") for i, p in enumerate(ps)] for cid, ps in clips.items()}
    todo = [x for ps in pieces.values() for x in ps]
    piper = os.environ.get("TTS_ENGINE") == "piper"
    if not piper:
        print(f"Voicing {len(todo)} paragraphs")
        failed = asyncio.run(edge_all(todo, float(os.environ.get("TTS_BUDGET_MIN") or 65)))
        ok = {cid for cid, ps in pieces.items() if not any(p in failed for _, p in ps)}
        got = sum(words(clips[c]) for c in ok) / WPM
        # A few missing stories are better than a different voice; a mostly missing day is not.
        if failed:
            print(f"The usual voice failed on {len(failed)} paragraphs; {got:.0f} minutes are fine.")
        piper = bool(failed) and (got < 30 or not {"open", "close"} <= ok)
    if piper:
        print("Using the backup Piper voice for the whole day.")
        for text, path in todo:
            build.piper_tts(text, path)
        ok = set(pieces)
    for cid in ok:
        join_mp3([p for _, p in pieces[cid]], dest / f"{cid}.mp3", 0.25 if cid.startswith("lead-") else 0.45)
    kept = []
    for s in stories:
        if s["q"] in ok:
            kept.append({**s, "m": s["m"] if s["m"] in ok else None})
    return kept


def build_day(md_path, meta, mp3_path, audio=True):
    """Voice the day, update docs/days.json and write the regular ~30-minute episode."""
    date = Path(md_path).stem
    clips, stories, problems = parse_blocks(md_path)
    for p in problems:
        print("PROBLEM:", p)
    stories = [s for s in stories if s["q"] in clips]
    dest = OUT / "blocks" / date
    if audio:
        stories = voice_day(clips, stories, dest)
    sizes = {f.stem: f.stat().st_size for f in sorted(dest.glob("*.mp3"))}
    day = {"date": date, "hash": script_hash(md_path), "title": meta.get("title", f"Morning Brief {date}"),
           "clips": {k: {"sec": round(v / BYTES_PER_SEC, 2)} for k, v in sizes.items()}, "stories": stories}
    day_file = OUT / f"{date}.json"
    day_file.write_text(json.dumps(day, ensure_ascii=False))
    path = DOCS / "days.json"
    days = json.loads(path.read_text())["days"] if path.exists() else []
    days = sorted([d for d in days if d["date"] != date] + [day], key=lambda d: d["date"], reverse=True)[:KEEP_DAYS]
    path.write_text(json.dumps({"days": days}, ensure_ascii=False, indent=1))

    cli = str(ROOT / "scripts" / "plan_cli.mjs")
    plan = json.loads(subprocess.run(["node", cli, str(day_file), "full"], check=True,
                                     capture_output=True, text=True).stdout)
    with open(mp3_path, "wb") as f:
        for cid in plan["clips"]:
            f.write((dest / f"{cid}.mp3").read_bytes())
    subprocess.run(["node", cli, str(day_file), "report"], check=True)


if __name__ == "__main__":
    sys.exit(0 if check(sys.argv[1]) else 1)
