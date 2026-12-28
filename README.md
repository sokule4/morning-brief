# Morning Brief

A daily news podcast, fully automated, that fits any length and any mix of topics.

1. Every morning a Claude scheduled task researches the news and writes ONE script,
   `episodes/YYYY-MM-DD.md`, made of separate stories (rules in `SHOW.md`, word list in
   `glossary.json`). Each story has a quick part and usually a deeper part.
2. The push triggers `.github/workflows/publish.yml`. It voices every piece (free Microsoft
   neural voice via edge-tts), joins them into the regular ~30-minute episode for the
   podcast feed, stores the audio as a GitHub release and publishes the site. Publishing is
   retried up to three times.
3. GitHub Pages serves the phone page, `https://<user>.github.io/<repo>/`, and the podcast
   feed, `https://<user>.github.io/<repo>/feed.xml`.

- `docs/index.html`: the phone page. It joins the pieces on the phone.
  Elijah's version is the same page with `?for=elijah`; his topics are in `docs/plan.js`.
- `docs/plan.js`: picks which pieces fit a length; also holds the topics and presets.
- `scripts/blocks.py`: reads, checks and voices a script. `scripts/build.py`: feed.
- Pieces stay online for 3 days, regular episodes for the last 60.

Change the voice: Settings → Secrets and variables → Actions → Variables →
`TTS_VOICE` (e.g. `en-US-JennyNeural`, `en-US-AriaNeural`, `en-GB-SoniaNeural`).
Re-run a day: Actions → Publish episode → Run workflow → date.
