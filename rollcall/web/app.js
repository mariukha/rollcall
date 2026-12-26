// The same page works with the program on this computer and, as an example, without it.
const demo = document.documentElement.dataset.demo === "yes";
const post = (path, body) => ask("POST", path, body);
const api = await (demo ? import("./demo.js") : Promise.resolve({
  state: () => ask("GET", "/api/state"), work: () => ask("GET", "/api/work"),
  name: (body) => post("/api/name", body), refuse: (body) => post("/api/refuse", body), forget: (person) => post("/api/forget", { person }),
  rename: (recording, title) => post("/api/rename", { recording, title }), remove: (recording) => post("/api/remove", { recording }), again: (recording, language) => post("/api/again", { recording, language }), speaks: (language) => post("/api/speaks", { language }), dismiss: (number) => post("/api/dismiss", { number }),
  sound: async (recording) => `/api/sound?recording=${encodeURIComponent(recording)}`,
}));

async function ask(method, path, body) {
  let response;
  try { response = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body && JSON.stringify(body) }); }
  catch { throw new Error("Rollcall is closed. Start it again on this computer."); }
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

const $ = (id) => document.getElementById(id);
function el(tag, attributes = {}, ...children) {
  const node = ["svg", "path"].includes(tag) ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child != null && child !== false));
  return node;
}
const fill = (node, ...children) => node.replaceChildren(...children.flat().filter((child) => child != null && child !== false));
const button = (text, onclick, kind = null) => el("button", { type: "button", class: kind, onclick }, text);
const icon = (name, d) => el("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", class: name }, el("path", { d }));
const playButton = (label, onclick, kind = "") => el("button", { type: "button", class: `play ${kind}`, "aria-label": label, onclick }, icon("go", "M7 3.500v17l14-8.500z"), icon("stop", "M5 4h5v16H5zM14 4h5v16h-5z"));
const when = (r) => new Date(r.day).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", ...(new Date(r.day).getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) });
const long = (seconds) => (seconds < 60 ? `${Math.round(seconds)} seconds` : seconds < 5400 ? `${Math.round(seconds / 60)} min` : `${Math.floor(seconds / 3600)} h ${Math.round((seconds % 3600) / 60)} min`);
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

const tongue = (code) => { try { return new Intl.DisplayNames("en", { type: "language" }).of(code); } catch { return code; } };
const LANGUAGES = "af ar az be bg bs ca cs cy da de el en es et fa fi fr gl he hi hr hu hy id is it ja kk ko lt lv mk mr ms ne nl no pl pt ro ru sk sl sr sv sw ta th tl tr uk ur vi zh".split(" ");
const languages = (now) => LANGUAGES.map((c) => [tongue(c), c]).sort((a, b) => a[0].localeCompare(b[0])).map(([name, c]) => el("option", { value: c, selected: c === now }, name));
function speaks(list) {
  list.replaceChildren(el("option", { value: "" }, "different languages"), ...languages(data.speaks));
  list.onchange = async () => { try { await api.speaks(list.value); data.speaks = list.value; } catch (error) { say(error.message); } };
  return list;
}

let data = { known: [], colours: {}, recordings: [], work: [] };
let before = null; // what was named before the last answer, to show what the answer changed
let opened = null;
const skipped = new Set();
const find = (id) => data.recordings.find((r) => r.id === id);
const colour = (person) => `c${(data.colours[person] ?? 0) % 8}`;
const isNew = (r, who) => before && r.voices[who].name && before.recordings.find((x) => x.id === r.id)?.voices[who]?.name !== r.voices[who].name;
const mark = (person, fresh = false) => el("span", { class: `mark ${colour(person)}${fresh ? " new" : ""}` }, person);

/* ---- sound: one player for the whole page ---- */
const player = new Audio();
player.preload = "auto";
let playing = null; // { id, until, button }
async function play(id, start, until = null, from = null) {
  if (playing?.from === from && from && !player.paused) return player.pause();
  player.pause();
  const source = await api.sound(id);
  if (playing?.id !== id) {
    player.src = source;
    await new Promise((ready) => { player.addEventListener("loadedmetadata", ready, { once: true }); player.addEventListener("error", ready, { once: true }); player.load(); });
  }
  playing = { id, until, from };
  player.currentTime = start;
  try { await player.play(); } catch (error) { if (error.name !== "AbortError") say("The sound could not be played."); }
}
function follow() {
  if (playing?.until && player.currentTime >= playing.until) { player.pause(); playing.until = null; }
  const on = !player.paused;
  playing?.from?.classList.toggle("playing", on);
  $("player").querySelector(".play")?.classList.toggle("playing", on);
  const r = opened && playing?.id === opened ? find(opened) : null;
  $("player").hidden = !r || playing.until !== null && !on;
  if (!r) return;
  const at = player.currentTime;
  const now = r.lines.findLastIndex((l) => l[0] <= at + 0.05);
  document.querySelectorAll("#lines li:not(.asking)").forEach((li, i) => li.classList.toggle("current", i === now));
  const needle = $("page").querySelector(".now");
  if (needle) { needle.hidden = false; needle.style.left = `${Math.min(100, (100 * at) / r.length)}%`; }
  const clock = $("player").querySelector("span");
  if (clock) clock.textContent = `${Math.floor(at / 60)}:${String(Math.floor(at % 60)).padStart(2, "0")}  ${now >= 0 ? r.voices[r.lines[now][2]].name ?? r.lines[now][2] : ""}`;
}
for (const event of ["timeupdate", "play", "pause", "seeked"]) player.addEventListener(event, follow);
$("player").append(playButton("Play or pause", () => { if (player.paused) player.play(); else player.pause(); }), el("span"));

/* ---- the question: one voice at a time ---- */
function open() {
  return data.recordings.flatMap((r) => Object.entries(r.voices)
    .filter(([who, v]) => !v.name && v.seconds >= 3 && !skipped.has(`${r.id} ${who}`))
    .map(([who, v]) => ({ recording: r, who, ...v })))
    .sort((a, b) => Boolean(b.guess) - Boolean(a.guess) || b.seconds - a.seconds);
}
function question({ recording, who, guess, turn }, next) {
  const line = (turn ? recording.lines.slice(turn[0], turn[1] + 1) : recording.lines.filter((l) => l[2] === who)).reduce((a, b) => (b[1] - b[0] > a[1] - a[0] ? b : a));
  const listen = playButton("Listen to this voice", () => play(recording.id, line[0], Math.min(line[1], line[0] + 15), listen), "main");
  const words = line[3].length > 170 ? `${line[3].slice(0, 160).replace(/\s\S*$/, "")}…` : line[3];
  const parts = [
    guess ? el("h2", {}, "Is this ", mark(guess), "?") : el("h2", {}, "Who is this?"),
    el("div", { class: "heard" }, listen, el("div", {}, el("blockquote", {}, words), opened ? "" : el("p", { class: "soft" }, `${recording.title}, ${when(recording)}`))),
  ];
  if (guess) {
    return [...parts, el("div", { class: "answers" },
      button("Yes", () => save(recording, who, guess, true, next), "main"),
      button("No", async () => { if (await act(() => api.refuse({ recording: recording.id, who, person: guess }))) next({ recording: find(recording.id), who, turn, ...find(recording.id).voices[who] }); }),
      button(turn ? "Cancel" : "Skip", () => { if (!turn) skipped.add(`${recording.id} ${who}`); next(); }, "link"))];
  }
  const input = el("input", { type: "text", required: true, maxlength: 60, autocomplete: "off", placeholder: "Name", "aria-label": "Name" });
  const keep = el("input", { type: "checkbox", checked: true });
  const all = !turn || turn[2] ? null : el("input", { type: "checkbox" });
  const give = (person) => save(recording, who, person, keep.checked, next, all?.checked ? turn.slice(0, 2) : null);
  const here = new Set(Object.values(recording.voices).map((v) => v.name));
  const others = Object.keys(data.colours).filter((p) => (turn ? p !== recording.voices[who].name : !here.has(p))).slice(0, 12);
  return [...parts,
    others.length > 0 && el("div", { class: "people" }, others.map((p) => button(p, () => give(p), `pen ${colour(p)}`))),
    el("form", { onsubmit: (event) => { event.preventDefault(); give(input.value); } },
      input, el("button", { class: "main" }, "Save"), button(turn ? "Cancel" : "Skip", () => { if (!turn) skipped.add(`${recording.id} ${who}`); next(); }, "link"),
      all && el("label", { class: "remember" }, all, el("span", {}, "Only here. The other lines are right.")),
      el("label", { class: "remember" }, keep, el("span", {}, "Know this voice in other recordings. Ask the person first.")))];
}
function drawAsk(same = null) {
  const voice = same ?? open()[0];
  $("ask").hidden = !voice;
  if (voice) fill($("ask"), ...question(voice, (again) => drawAsk(again)).filter(Boolean));
}

/* ---- recordings ---- */
function strip(r) {
  return el("span", { class: "strip", "aria-hidden": "true" }, r.lines.map(([start, end, who]) => {
    const { name } = r.voices[who];
    return el("i", { class: name ? `${colour(name)}${isNew(r, who) ? " new" : ""}` : "nobody", style: `left:${(100 * start) / r.length}%;width:${(100 * (end - start)) / r.length}%` });
  }));
}
function names(r) {
  const seen = new Map(Object.entries(r.voices).filter(([, v]) => v.name).map(([who, v]) => [v.name, isNew(r, who)]));
  const rest = Object.values(r.voices).filter((v) => !v.name).length;
  return el("span", { class: "names" }, [...seen].map(([p, fresh]) => mark(p, fresh)), rest > 0 && el("span", { class: "nameless" }, count(rest, "voice without a name", "voices without a name")));
}
/* ---- finding: every word must be in the line or in the name of who said it ---- */
const plain = (text) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("ł", "l");
function drawFound() {
  const words = plain($("query").value).split(/\s+/).filter(Boolean);
  const on = words.length > 0 && data.recordings.length > 0;
  $("found").hidden = !on;
  for (const id of ["ask", "list", "known", "demoNote"]) $(id).classList.toggle("aside", on);
  if (!on) return;
  const hits = data.recordings.flatMap((r) => r.lines.map(([, , who, text], i) => ({ r, i, text, name: r.voices[who].name }))
    .filter(({ text, name }) => { const all = plain(`${name ?? ""} ${text}`); return words.every((w) => all.includes(w)); }));
  const shown = hits.slice(0, 100);
  fill($("found"), el("h2", {}, hits.length ? count(hits.length, "place") : "Nothing found"),
    el("ul", {}, shown.map(({ r, i, text, name }, n) => el("li", {}, r !== shown[n - 1]?.r && el("h3", {}, `${r.title}, ${when(r)}`),
      el("a", { href: `#${r.id}/${i}` }, name && mark(name), name && " ", ...lit(text, words))))),
    hits.length > shown.length && el("p", { class: "soft" }, `And ${hits.length - shown.length} more. Add a word to narrow it down.`));
}
function lit(text, words) {
  const letters = [...text];
  const flat = letters.map((c) => plain(c));
  const on = new Array(letters.length).fill(false);
  const joined = flat.join("");
  const at = flat.flatMap((c, i) => Array(c.length).fill(i));
  for (const w of words) for (let k = joined.indexOf(w); k >= 0; k = joined.indexOf(w, k + w.length)) for (let i = at[k]; i <= at[k + w.length - 1]; i += 1) on[i] = true;
  const parts = [];
  letters.forEach((c, i) => { if (i && on[i] === on[i - 1]) parts.at(-1)[1] += c; else parts.push([on[i], c]); });
  return parts.map(([yes, part]) => (yes ? el("b", { class: "hit" }, part) : part));
}
$("query").addEventListener("input", drawFound);
$("find").addEventListener("submit", (event) => { event.preventDefault(); $("query").blur(); });

function drawHome() {
  const some = data.recordings.length > 0;
  $("find").hidden = !some;
  $("empty").hidden = some || data.work.length > 0;
  $("list").hidden = !some;
  speaks(document.querySelector("#empty .speaks"));
  fill($("list"), el("h2", {}, "Recordings"), !demo && el("p", { class: "soft" }, el("label", {}, "In new ones people speak ", speaks(el("select")))), el("ul", {}, data.recordings.map((r) => el("li", {},
    el("a", { href: `#${r.id}` }, el("h3", {}, r.title), el("span", { class: "soft" }, `${when(r)}, ${long(r.length)}`), strip(r), names(r))))));
  $("known").hidden = !data.known.length;
  fill($("known"), el("h2", {}, "Voices it knows"), el("ul", {}, data.known.map((p) => el("li", {}, el("button", { type: "button", class: "said", title: `Everything ${p} said`, onclick: () => { $("query").value = p; drawFound(); scrollTo({ top: 0 }); } }, mark(p)), button("Forget this voice", async () => { if (await act(() => api.forget(p))) say(`${p}'s voice is forgotten. Names you wrote yourself stay.`); }, "link")))));
  drawFound();
}

/* ---- one recording ---- */
function drawPage() {
  const r = opened && find(opened);
  $("page").hidden = !r;
  $("home").hidden = Boolean(r);
  if (!r) return;
  let last = null;
  const copy = async () => {
    const text = r.lines.map(([, , who, words], i) => `${r.lines[i - 1]?.[2] === who ? "" : `${i ? "\n" : ""}${r.voices[who].name ?? who}: `}${words}`).join("\n");
    try { await navigator.clipboard.writeText(text); say("Copied, with names."); } catch { say("The browser did not allow copying."); }
  };
  const title = el("h2", {}, r.title);
  const rename = () => {
    const input = el("input", { type: "text", value: r.title, maxlength: 120, required: true, "aria-label": "Title" });
    title.replaceWith(el("form", { onsubmit: (event) => { event.preventDefault(); act(() => api.rename(r.id, input.value)); } }, input, el("button", { class: "main" }, "Save")));
    input.select();
  };
  const line = strip(r);
  line.append(el("i", { class: "now", hidden: true }));
  line.addEventListener("click", (event) => play(r.id, (r.length * (event.clientX - line.getBoundingClientRect().left)) / line.clientWidth));
  fill($("page"), 
    button($("query").value ? "Back to what was found" : "All recordings", () => { location.hash = ""; }, "link back"),
    title, el("p", { class: "soft" }, `${when(r)}, ${long(r.length)}${r.file ? `, ${r.file}` : ""}`), line,
    r.language && !demo && el("p", { class: "soft" }, `In ${tongue(r.language)}. `, button("Wrong language?", (event) => event.currentTarget.replaceWith(choose(r)), "link")),
    el("div", { class: "do" }, button("Play", () => play(r.id, 0), "main"), button("Copy the text", copy), !demo && button("Save as file", () => { location.href = `/api/export?recording=${encodeURIComponent(r.id)}`; })),
    el("section", { id: "asked", hidden: true }),
    el("ol", { id: "lines" }, r.lines.map(([start, , who, words], i) => {
      const { name } = r.voices[who];
      const turn = who !== last;
      last = who;
      return el("li", { class: turn ? "turn" : null },
        turn ? el("button", { type: "button", class: `who${name ? "" : " nameless"}`, title: "Change this name", onclick: () => about(r, i) }, name ? mark(name, isNew(r, who)) : who) : el("span"),
        button(words, () => play(r.id, start), "words"));
    })),
    el("div", { class: "end" }, button("Rename", () => { rename(); scrollTo({ top: 0 }); }, "link"), "\u2003",
      button("Delete from Rollcall", (event) => {
        const sure = event.currentTarget;
        if (sure.dataset.sure) { player.pause(); act(() => api.remove(r.id)).then((done) => { if (done) { location.hash = ""; setTimeout(() => say("Deleted. Your own file is untouched."), 50); } }); return; }
        sure.dataset.sure = "yes";
        sure.textContent = "Tap again to delete the text and the names in it";
      }, "link")),
  );
  follow();
}
function choose(r) {
  const list = el("select", { "aria-label": "Language" }, languages(r.language));
  return el("span", { class: "choose" }, list, button("Listen again", async () => {
    try { await api.again(r.id, list.value); } catch (error) { return say(error.message); }
    location.hash = "";
    setTimeout(() => say("It is being written down again. Names stay."), 50);
    return watch();
  }));
}
// Changing a name happens where it was tapped, inside the recording.
function about(r, first) {
  document.querySelector(".asking")?.remove();
  const who = r.lines[first][2];
  let last = first;
  while (r.lines[last + 1]?.[2] === who) last += 1;
  const whole = r.lines.every((l, i) => l[2] !== who || (i >= first && i <= last));
  const voice = { recording: find(r.id), who, turn: [first, last, whole], guess: r.voices[who].name ? null : r.voices[who].guess };
  const box = el("section", { id: "ask", class: "here" });
  const next = (again) => { if (again) box.replaceChildren(...question(again, next).filter(Boolean)); else box.parentNode?.remove(); };
  box.append(...question(voice, next).filter(Boolean));
  $("lines").children[first].before(el("li", { class: "asking" }, box));
  box.querySelector("input[type=text]")?.focus({ preventScroll: true });
  box.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

/* ---- adding ---- */
const TEXT = /\.(json|srt|vtt|txt)$/i;
const stem = (name) => name.replace(/\.[^.]+$/, "").toLowerCase();
const sending = new Map();
async function add(files) {
  if (demo) return say("This example cannot listen to new files. The program on a computer does.");
  const all = [...files];
  const sounds = all.filter((f) => !TEXT.test(f.name));
  if (!sounds.length) return all.length && say("Add the recording too, not only its text.");
  location.hash = "";
  for (const file of sounds) sending.set(file, 0);
  drawWork();
  for (const file of sounds) {
    const text = all.find((f) => TEXT.test(f.name) && stem(f.name) === stem(file.name));
    try {
      const { upload } = await send(file, (part) => { sending.set(file, part); drawWork(); });
      await post("/api/add", { upload, file: file.name, modified: file.lastModified, transcript: text ? await text.text() : null });
    } catch (error) { say(`${file.name}: ${error.message}`); }
    sending.delete(file);
    watch();
  }
  drawWork();
}
function send(file, progress) {
  return new Promise((done, failed) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/upload");
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (event) => progress(event.loaded / file.size);
    request.onload = () => { const answer = JSON.parse(request.responseText || "{}"); if (request.status === 200) done(answer); else failed(new Error(answer.error)); };
    request.onerror = () => failed(new Error("could not be added. Is Rollcall still open?"));
    request.send(file);
  });
}
const STAGES = { waiting: "Waiting", opening: "Opening", preparing: "Downloading what it needs to understand speech, about 600 MB. Only this once", listening: "Listening and writing down", failed: "" };
function drawWork() {
  const rows = [...[...sending].map(([file, part]) => ({ file: file.name, stage: "opening", part: part * 0.2 })), ...data.work];
  $("work").hidden = !rows.length;
  fill($("work"), el("ul", {}, rows.map((job) => el("li", {}, el("b", {}, job.file), el("p", { class: "soft" }, job.error || STAGES[job.stage]),
    job.stage === "failed" ? button("Close", async () => { await api.dismiss(job.number); data.work = await api.work(); drawWork(); drawHome(); }, "link")
      : el("div", { class: "bar", role: "progressbar", "aria-valuenow": Math.round(100 * job.part), "aria-label": job.file }, el("i", { style: `width:${100 * job.part}%` }))))));
  $("empty").hidden = data.recordings.length > 0 || rows.length > 0;
}
let watching = null;
async function watch() {
  clearTimeout(watching);
  const had = data.work.length;
  try { data.work = await api.work(); } catch (error) { return say(error.message); }
  if (data.work.filter((j) => j.stage !== "failed").length < had || data.work.length < had) {
    data = await api.state();
    before = null;
    if (!opened && !document.activeElement?.closest?.("#ask form")) drawAsk();
    drawHome();
  }
  drawWork();
  if (data.work.some((job) => job.stage !== "failed")) watching = setTimeout(watch, 1000);
}
$("add").addEventListener("click", () => (demo ? add([]) : $("files").click()));
$("first").addEventListener("click", () => $("files").click());
$("files").addEventListener("change", () => { add($("files").files); $("files").value = ""; });
let deep = 0;
addEventListener("dragenter", (event) => { if (event.dataTransfer?.types.includes("Files")) { deep += 1; $("drop").hidden = false; } });
addEventListener("dragleave", () => { deep = Math.max(0, deep - 1); if (!deep) $("drop").hidden = true; });
addEventListener("dragover", (event) => event.preventDefault());
addEventListener("drop", (event) => { event.preventDefault(); deep = 0; $("drop").hidden = true; add(event.dataTransfer.files); });

/* ---- doing things ---- */
let timer;
function say(text) {
  $("said").textContent = text;
  $("said").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { $("said").hidden = true; }, 5000);
}
const places = (state, person) => state.recordings.filter((r) => Object.values(r.voices).some((v) => v.name === person)).length;
async function act(action) {
  const old = data;
  const top = scrollY;
  try { await action(); data = await api.state(); } catch (error) { say(error.message); return null; }
  before = old;
  drawHome();
  drawPage();
  scrollTo({ top });
  return old;
}
async function save(recording, who, person, remember, next, only = null) {
  const name = person.trim().replace(/\s+/g, " ");
  if (!name) return;
  if (playing?.from) player.pause();
  let learned = false;
  const old = await act(async () => { learned = (await api.name({ recording: recording.id, who, person: name, remember, only })).learned; });
  if (!old) return;
  next();
  if (only) return say(`Changed to ${name} here.`);
  const more = places(data, name) - places(old, name) - 1;
  say(more > 0 ? `${name} is also in ${count(more, "other recording")}.` : learned || !remember ? `Saved as ${name}.` : `Saved as ${name}, but this recording was not enough to know the voice elsewhere.`);
}
function route() {
  const [id, spot] = decodeURIComponent(location.hash.slice(1)).split("/");
  opened = find(id) ? id : null;
  before = null;
  $("said").hidden = true;
  if (!opened) { player.pause(); drawAsk(); }
  drawHome();
  drawPage();
  follow();
  scrollTo({ top: 0, behavior: "instant" });
  if (opened && spot && find(id).lines[spot]) {
    play(id, find(id).lines[spot][0]);
    $("lines").children[spot].scrollIntoView({ block: "center", behavior: "instant" });
  }
}
addEventListener("hashchange", route);
$("demoNote").hidden = !demo;
$("again").addEventListener("click", async () => { $("query").value = ""; skipped.clear(); await api.reset(); data = await api.state(); route(); });
try { data = await api.state(); } catch (error) { say(error.message); }
route();
drawWork();
if (data.work.length) watch();
