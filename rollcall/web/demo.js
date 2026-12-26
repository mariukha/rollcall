// Stands in for the program in the online demo. The voiceprints were compared beforehand by the real
// recogniser; this file only repeats the decision rules of voices.py on those numbers.
const { recordings, voices, alike, clear } = await (await fetch("demo/voices.json")).json();
const SURE = 0.70; const MAYBE = 0.50; const MARGIN = 0.1; const OWN = 0.35; const ALIEN = 0.65; const ENOUGH = 8;
let given = {};
let prints = {}; // person: numbers of the voices they were learned from
let refused = {};
let people = []; // in the order they were named, which is the order of the colours
let titles = {};
let removed = new Set();
let moved = {}; // recordings with lines given to another voice

const number = (recording, who) => voices.findIndex(([r, w]) => r === recording && w === who);
function score(voice, person) {
  const learned = prints[person];
  const size = Math.sqrt(learned.reduce((sum, a) => sum + learned.reduce((s, b) => s + alike[a][b], 0), 0));
  return learned.reduce((sum, a) => sum + alike[voice][a], 0) / size;
}
function callRoll(r) {
  const shown = {};
  for (const who of Object.keys(r.voices)) {
    if (given[`${r.id} ${who}`]) shown[who] = { name: given[`${r.id} ${who}`], by: "you" };
    else if (!/^speaker \d+$/i.test(who)) shown[who] = { name: who, by: "file" };
  }
  const found = [];
  for (const [who, { seconds }] of Object.entries(r.voices)) {
    if (shown[who] || number(r.id, who) < 0) continue;
    const ranked = Object.keys(prints).filter((p) => !refused[`${r.id} ${who}`]?.includes(p)).map((p) => [score(number(r.id, who), p), p]).sort((a, b) => b[0] - a[0]);
    if (!ranked.length || ranked[0][0] < MAYBE) continue;
    const [[best, person], [second] = [-1]] = ranked;
    found.push([best, who, person, best >= SURE && best - second >= MARGIN && seconds >= ENOUGH]);
  }
  const taken = new Set(Object.values(shown).map((v) => v.name));
  for (const [, who, person, sure] of found.sort((a, b) => b[0] - a[0])) {
    shown[who] = sure && !taken.has(person) ? { name: person, by: "voice" } : { guess: person };
    if (sure) taken.add(person);
  }
  return { ...r, voices: Object.fromEntries(Object.entries(r.voices).map(([who, v]) => [who, { ...v, ...shown[who] }])) };
}

export async function state() {
  const shown = recordings.filter((r) => !removed.has(r.id)).map((r) => ({ ...callRoll(moved[r.id] ?? r), title: titles[r.id] ?? r.title }));
  for (const r of shown) for (const v of Object.values(r.voices)) if (v.name && !people.includes(v.name)) people.push(v.name);
  const used = new Set(shown.flatMap((r) => Object.values(r.voices).map((v) => v.name)));
  return { known: Object.keys(prints).sort(), colours: Object.fromEntries(people.map((p, i) => [p, i]).filter(([p]) => used.has(p) || prints[p])), recordings: shown, work: [] };
}
export const speaks = async () => {};
export const again = async () => {};
export const work = async () => [];
export async function forget(person) { delete prints[person]; }
export async function rename(recording, title) { titles[recording] = title.trim(); }
export async function remove(recording) { removed.add(recording); }
export async function name({ recording, who, person, remember, only }) {
  const clean = person.trim().replace(/\s+/g, " ");
  if (only) {
    const r = structuredClone(moved[recording] ?? recordings.find((x) => x.id === recording));
    const there = Object.keys(r.voices).find((w) => w !== who && given[`${recording} ${w}`] === clean);
    let n = 1;
    while (r.voices[`Speaker ${n}`]) n += 1;
    const to = there ?? `Speaker ${n}`;
    r.voices[to] ??= { seconds: 0 };
    r.lines.forEach((l, i) => { if (i >= only[0] && i <= only[1] && l[2] === who) l[2] = to; });
    if (!r.lines.some((l) => l[2] === who)) delete r.voices[who];
    moved[recording] = r;
    given[`${recording} ${to}`] = clean;
    return { learned: false };
  }
  const n = number(recording, who);
  given[`${recording} ${who}`] = clean;
  const fits = (!prints[clean] || score(n, clean) >= OWN) && Object.keys(prints).every((p) => p === clean || score(n, p) < ALIEN);
  if (!remember || !clear[n] || !fits) return { learned: false };
  (prints[clean] ??= []).push(n);
  return { learned: true };
}
export async function refuse({ recording, who, person }) { (refused[`${recording} ${who}`] ??= []).push(person); }
export async function reset() { given = {}; prints = {}; refused = {}; people = []; titles = {}; removed = new Set(); moved = {}; }
const sounds = {};
export async function sound(recording) {
  sounds[recording] ??= fetch(`demo/${recording}.mp3`).then((r) => r.blob()).then((blob) => URL.createObjectURL(blob));
  return sounds[recording];
}
