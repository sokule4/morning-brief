// node scripts/plan_cli.mjs <day.json> full     -> clip ids of the regular ~30-minute episode
// node scripts/plan_cli.mjs <day.json> report   -> length of every preset and minutes per topic
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

// plan.js is a browser file; load it as a module whatever the Node version.
const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "../docs/plan.js");
const tmp = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "plan-")), "plan.mjs");
fs.copyFileSync(src, tmp);
const { makePlan, topicMinutes, TOPICS, PEOPLE } = await import(pathToFileURL(tmp));

const day = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const topics = TOPICS.map((t) => t.key);
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
if (process.argv[3] === "full") {
  console.log(JSON.stringify(makePlan(day, { minutes: 30, topics, classic: true })));
} else {
  for (const [name, who] of Object.entries(PEOPLE)) {
    if (!day.clips[who.open]) continue;
    const have = topicMinutes(day, new Set(), who), mine = who.topics.filter((t) => who.on.includes(t.key));
    console.log(`${name}: minutes prepared per topic`);
    for (const t of mine) console.log(`  ${t.label}: ${(have[t.key] || 0).toFixed(1)}`);
    for (const p of who.presets) {
      const r = makePlan(day, { minutes: p.minutes, topics: who.on, who });
      console.log(`  > ${p.name} ${p.minutes} min -> ${mmss(r.seconds)}, ${r.items.length} stories` +
        (r.missing.length ? `, not included: ${r.missing.join(", ")}` : ""));
    }
  }
}
