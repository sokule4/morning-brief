// Chooses which pieces of the day make up an episode of a given length.
// Used by the phone page (index.html) and by the daily build (scripts/plan_cli.mjs).
//
// Every story has a quick part (q) that stands alone and an optional deeper part (m).
// The picker finds the best mix that lands on the requested length, gives each topic
// about its share of the time, and never drops the top story of a topic it includes.

export const TOPICS = [
  // key, label, usual share of the time (roughly minutes per day)
  ["israel", "Israel", 8],
  ["world", "World", 8],
  ["newyork", "New York", 4],
  ["jewish", "Jewish world", 4],
  ["tech", "Tech and AI", 6],
  ["business", "Business", 4],
  ["entertainment", "Entertainment", 6],
  ["fashion", "Fashion", 4],
  ["art", "Art", 2],
  ["travel", "Travel", 2],
  ["wellness", "Wellness", 2],
  ["cyber", "Cyber", 10],
].map(([key, label, weight]) => ({ key, label, weight }));

export const PRESETS = [
  { id: "bike", name: "Bike ride", minutes: 10 },
  { id: "pepper", name: "Walk with Pepper", minutes: 10 },
  { id: "incline", name: "Incline walk", minutes: 20 },
  { id: "runwalk", name: "Run/walk", minutes: 40 },
];

// Elijah's page: his own topics first, then everything shared with the main show.
// A topic takes stories from its sections and any story carrying its tag, wherever it is.
const ELIJAH_TOPICS = [
  { key: "israelipolitics", label: "Israeli politics", weight: 6, sections: [], tag: "israeli politics", lead: "lead-israel" },
  { key: "uspolitics", label: "US politics", weight: 6, sections: ["uspolitics"], tag: "us politics" },
  { key: "nhl", label: "NHL", weight: 6, sections: ["nhl"] },
  { key: "judaism", label: "Judaism", weight: 4, sections: ["judaism"], tag: "judaism" },
];
export const PEOPLE = {
  sophie: { topics: TOPICS, on: TOPICS.map((t) => t.key), presets: PRESETS, open: "open", close: "close" },
  elijah: {
    topics: [...ELIJAH_TOPICS, ...TOPICS.map((t) => (t.key === "israel" ? { ...t, label: "More from Israel" } : t))],
    on: ELIJAH_TOPICS.map((t) => t.key),
    presets: [
      { id: "quick", name: "Quick listen", minutes: 10 },
      { id: "regular", name: "Regular", minutes: 15 },
      { id: "long", name: "Long", minutes: 20 },
    ],
    open: "open-elijah", close: "close-elijah",
  },
};
const fits = (t, s) => (t.sections || [t.key]).includes(s.topic) || (!!t.tag && (s.tags || []).includes(t.tag));

const UNIT = 2; // seconds per step in the search
const u = (sec) => Math.round(sec / UNIT);
const NO = -1e9;

// Best value for every possible length of one topic.
function topicTable(stories, sec, lead, cap, scale, mustRanks) {
  const layers = [];
  let cur = new Float64Array(cap + 1).fill(NO);
  if (u(lead) <= cap) cur[u(lead)] = 0;
  stories.forEach((s, i) => {
    const next = new Float64Array(cap + 1).fill(NO);
    const pick = new Uint8Array(cap + 1);
    const v = scale / Math.pow(i + 1, 0.7);
    const must = i === 0 || mustRanks.has(s.rank);
    const options = must ? [] : [[0, 0, 0]];
    const q = u(sec(s.q));
    options.push([1, q, v]);
    if (s.m) options.push([2, q + u(sec(s.m)), v * 2.2]);
    for (const [state, size, value] of options)
      for (let x = size; x <= cap; x++) {
        const w = cur[x - size] + value;
        if (cur[x - size] > NO / 2 && w > next[x]) { next[x] = w; pick[x] = state; }
      }
    layers.push({ pick, q, full: q + (s.m ? u(sec(s.m)) : 0) });
    cur = next;
  });
  return { value: cur, layers };
}

function readTopic(table, stories, x) {
  const out = [];
  for (let i = stories.length - 1; i >= 0; i--) {
    const l = table.layers[i], state = l.pick[x];
    if (state) { out.push({ story: stories[i], deep: state === 2 }); x -= state === 2 ? l.full : l.q; }
  }
  return out;
}

// Share the time out by weight; what a small topic can't use goes to the others.
function budgets(topics, total) {
  const b = {};
  let left = total, open = [...topics];
  while (open.length) {
    const sum = open.reduce((a, t) => a + t.weight, 0) || 1;
    const full = open.filter((t) => (left * t.weight) / sum >= t.avail);
    if (!full.length) { open.forEach((t) => (b[t.key] = (left * t.weight) / sum)); break; }
    full.forEach((t) => { b[t.key] = t.avail; left -= t.avail; });
    open = open.filter((t) => !full.includes(t));
  }
  return b;
}

function choose(topics, target, sec, custom) {
  const T = Math.max(1, u(target));
  const cap = T + u(10);
  const want = budgets(topics, target);
  const roomy = target / topics.length >= 60;
  const avg = topics.reduce((a, t) => a + t.weight, 0) / topics.length || 1;
  const all = topics.flatMap((t) => t.stories).sort((a, b) => a.rank - b.rank);
  const mustRanks = new Set(custom || target < 300 ? [] : all.slice(0, 3).map((s) => s.rank));
  let best = new Float64Array(cap + 1).fill(NO);
  best[0] = 0;
  const steps = [];
  for (const t of topics) {
    const size = Math.min(cap, u(t.avail) + t.stories.length * 2 + 2);
    const table = topicTable(t.stories, sec, t.lead ? sec(t.lead) : 0, size,
      Math.sqrt(t.weight / avg), mustRanks);
    const off = (x) => 0.5 * Math.pow((x * UNIT - want[t.key]) / 60, 2);
    const needed = t.stories.some((s) => mustRanks.has(s.rank)) || (custom ? want[t.key] >= 25 : roomy);
    const options = [[0, (needed ? -50 : 0) - off(0)]];
    for (let x = 1; x <= size; x++) if (table.value[x] > NO / 2) options.push([x, table.value[x] - off(x)]);
    const next = new Float64Array(cap + 1).fill(NO), from = new Int32Array(cap + 1);
    for (let x = 0; x <= cap; x++) {
      if (best[x] <= NO / 2) continue;
      for (const [s, v] of options) {
        if (x + s > cap) break;
        if (best[x] + v > next[x + s]) { next[x + s] = best[x] + v; from[x + s] = s; }
      }
    }
    steps.push({ t, table, from });
    best = next;
  }
  let end = 0, top = -Infinity;
  for (let x = 0; x <= cap; x++) {
    if (best[x] <= NO / 2) continue;
    const gap = (x - T) * UNIT;
    const score = best[x] - Math.pow(gap / (gap > 0 ? 6 : 12), 2);
    if (score > top) { top = score; end = x; }
  }
  const picked = [];
  for (let i = steps.length - 1; i >= 0; i--) {
    const { t, table, from } = steps[i], s = from[end];
    if (s) picked.push(...readTopic(table, t.stories, s));
    end -= s;
  }
  return picked;
}

// Put the chosen stories in listening order.
function arrange(day, picked, classic, repeat, who) {
  const byRank = [...picked].sort((a, b) => a.story.rank - b.story.rank);
  const chosen = new Set(picked.map((p) => p.story.topic));
  const clips = [who.open], items = [];
  const add = (p) => {
    items.push({ ...p, clip: p.story.q });
    clips.push(p.story.q);
    if (p.deep) clips.push(p.story.m);
  };
  let rest = byRank;
  if (classic) {
    clips.push("headlines");
  } else if (chosen.size >= 3 && byRank.length > 4) {
    byRank.slice(0, 3).forEach(add);
    rest = byRank.slice(3);
    if (!repeat) clips.push("bridge"); // it says "the biggest stories of the day"
  }
  const order = classic ? who.topics.map((t) => t.key).filter((k) => chosen.has(k))
    : [...new Set(byRank.map((p) => p.story.topic))];
  for (const key of order) {
    const mine = rest.filter((p) => p.story.topic === key);
    if (!mine.length) continue;
    if (chosen.size > 1) clips.push(who.topics.find((t) => t.key === key).lead || "lead-" + key);
    mine.forEach(add);
  }
  clips.push(who.close);
  return { clips: clips.filter((c) => day.clips[c]), items };
}

// opts: { minutes, topics: [keys], weights: {key: n} | null, classic: bool, skip: Set of story ids already heard,
//         who: one of PEOPLE (Sophie if left out) }
export function makePlan(day, opts) {
  const sec = (id) => (day.clips[id] ? day.clips[id].sec : 0);
  const total = (clips) => clips.reduce((a, c) => a + sec(c), 0);
  const goal = opts.minutes * 60;
  const skip = opts.skip || new Set();
  const who = opts.who || PEOPLE.sophie, used = new Set();
  const topics = who.topics.filter((t) => opts.topics.includes(t.key)).map((t) => {
    // a story that fits two chosen topics is played once, under the first
    const stories = day.stories.filter((s) => fits(t, s) && !skip.has(s.id) && !used.has(s.id))
      .map((s) => ({ ...s, topic: t.key })).sort((a, b) => a.rank - b.rank);
    stories.forEach((s) => used.add(s.id));
    const id = t.lead || "lead-" + t.key, lead = day.clips[id] ? id : null;
    const weight = opts.weights ? opts.weights[t.key] ?? t.weight : t.weight;
    const avail = stories.reduce((a, s) => a + sec(s.q) + (s.m ? sec(s.m) : 0), lead ? sec(lead) : 0);
    return { ...t, stories, lead, weight, avail };
  }).filter((t) => t.stories.length && t.weight > 0);
  if (!topics.length) return { clips: [], items: [], seconds: 0, goal, short: true, split: {}, missing: [...opts.topics] };

  let target = goal - sec(who.open) - sec(who.close) - (opts.classic ? sec("headlines") : 0);
  let best = null;
  for (let i = 0; i < 5; i++) {
    const plan = arrange(day, choose(topics, Math.max(20, target), sec, !!opts.weights), opts.classic, skip.size > 0, who);
    plan.seconds = total(plan.clips);
    const miss = goal - plan.seconds;
    if (!best || Math.abs(miss) < Math.abs(goal - best.seconds)) best = plan;
    if (Math.abs(miss) <= 8) break;
    target += miss;
  }
  const split = {};
  for (const p of best.items)
    split[p.story.topic] = (split[p.story.topic] || 0) + sec(p.story.q) + (p.deep ? sec(p.story.m) : 0);
  return { ...best, goal, split, short: best.seconds < goal - 45,
    missing: opts.topics.filter((k) => !split[k]) };
}

export function topicMinutes(day, skip = new Set(), who = PEOPLE.sophie) {
  const out = {};
  for (const s of day.stories) if (!skip.has(s.id))
    for (const t of who.topics) if (fits(t, s))
      out[t.key] = (out[t.key] || 0) + (day.clips[s.q].sec + (s.m ? day.clips[s.m].sec : 0)) / 60;
  return out;
}
