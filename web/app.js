// Страница: чат, лицо, облачко. Разбор и тексты промптов — в critic/ (через worker.js и bridge.py).

import { $, address, button, el, link, trash, you } from "./dom.js?v=__VERSION__";
import * as settings from "./settings.js?v=__VERSION__";
import * as sheets from "./sheets.js?v=__VERSION__";
import * as store from "./store.js?v=__VERSION__";

const FACES = __FACES__, NARROW = matchMedia("(max-width: 760px)");
const POSITIVE = ["восторг", "умилена", "внимательна"], NEGATIVE = ["скептична", "придирчива", "обижена", "задумчива"];
const STORY_WORDS = 140, FOLD_AT = 320, IDLE_HOLD = 10000;
const GREETING = " [написал|написала|получилось|вы написали] что-то крутое, [жми|жмите] «Разобрать рассказ». Если [хочешь|хотите] просто "
  + "поговорить или обсудить разобранное, не [стесняйся|стесняйтесь] — кнопка «Поболтать» для этого и создана.";
const TOUCH = matchMedia("(hover: none) and (pointer: coarse)").matches, MAC = /Mac/.test(navigator.platform);
const HINT = "[Вставь|Вставьте] рассказ и [нажми|нажмите] «Разобрать рассказ» или [напиши|напишите] что угодно и [нажми|нажмите] «Поболтать»"
  + (TOUCH ? "." : ` (${MAC ? "⌘" : "Ctrl"}+Enter).`);

const chat = $("#chat"), text = $("#text"), guide = $("#guide"), bubble = $("#bubble"), tail = $("#tail");
let about, busy = false, hinted = false;

// ------------------------------------------------------------ разбор (worker.js)
const worker = new Worker("worker.js?v=__VERSION__", { type: "module" });
const waiting = new Map();
let seq = 0;

worker.onmessage = ({ data }) => {
  if (data.total) return showLoaded(data.loaded, data.total);
  const w = waiting.get(data.id);
  if (data.progress) return w.on.progress?.(data.progress);
  if (data.got) return w.on.got?.(data.got);
  waiting.delete(data.id);
  if (data.error) w.fail(new Error(data.error)); else w.ok(data.result);
};

const mb = (bytes) => (bytes / 1e6).toFixed(1).replace(".", ",");

function showLoaded(now, total) {
  const done = now >= total, bar = $("progress", loading) || el("progress");
  bar.max = total;
  bar.value = now;
  loading.replaceChildren(done ? "Поли просыпается: всё загружено, запускаю критика…"
    : `Поли просыпается: загружено ${mb(now)} из ${mb(total)} МБ. В следующий раз будет быстрее.`, bar);
}

function ask(op, name, args = {}, on = {}) {
  return new Promise((ok, fail) => {
    waiting.set(++seq, { ok, fail, on });
    worker.postMessage({ id: seq, op, name, args });
  });
}

// ------------------------------------------------------------ чаты посетителя (D-230, D-248)
// items — сообщения; page — журнал, разбор и темы шуток из bridge.py; job — задача без ответа и то, что модели
// успели на неё ответить. Чаты лежат в store.js, пока их не удалят, а здесь, в KEEP, — какой открыт и его черновик:
// при закрытии страницы записать успевает только localStorage.
const KEEP = "writing-critic-chat";
const blank = (page) => ({ id: String(Date.now()), time: Date.now(), items: [], page, draft: "", job: null });
let kept = blank(null), ready = false, moving = false, shut = false, past = [], gone = null;      // shut — хранилище закрыто

function jot() {
  if (!ready) return;
  try {
    localStorage.setItem(KEEP, JSON.stringify(shut ? { ...kept, draft: text.value } : { id: kept.id, draft: text.value }));
  } catch { /* места нет: чат живёт, пока открыта страница */ }
}

function keep(item) {
  if (item) Object.assign(kept, { items: [...kept.items, item], time: Date.now() });
  jot();
  if (!ready || !kept.items.length) return;
  store.putChat({ ...kept, draft: text.value }).then(() => { shut = false; if (item) drawPast(); }, () => { shut = true; jot(); });
}

async function lastTime() {
  let last;
  try { last = JSON.parse(localStorage.getItem(KEEP)); } catch { /* испорчено */ }
  if (!last) return null;
  if (Array.isArray(last.items)) return { ...blank(null), ...last };           // сохранено до D-248 или при закрытом хранилище
  const chat = await store.getChat(last.id).catch(() => null);
  return { ...(chat || blank(null)), draft: last.draft };
}

// ------------------------------------------------------------ прошлые чаты: меню слева
const WHEN = new Intl.DateTimeFormat("ru", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

async function drawPast() {
  past = await store.titles().catch(() => []);
  const list = $("#chats div"), at = list.scrollTop;
  $("#chats summary").textContent = `Прошлые чаты (${past.length})`;
  const rows = past.map((c) => {
    const go = button("", () => openChat(c.id), "go");
    go.append(el("b", "", c.title), el("small", "", WHEN.format(c.time)));
    const row = el("div", c.id === kept.id ? "past now" : "past", go, trash(`Удалить чат «${c.title}»`, () => dropChat(c)));
    if (c.id === kept.id) go.setAttribute("aria-current", "true");
    return row;
  });
  if (gone) {
    const place = past.findIndex((c) => c.time < gone.time);
    rows.splice(place < 0 ? rows.length : place, 0, el("div", "past gone", "Чат удалён", button("Вернуть", undrop)));
  }
  list.replaceChildren(...(rows.length ? rows : [el("p", "", you("Здесь появятся [твои|ваши] разборы и разговоры."))]));
  list.scrollTop = at;
}

async function dropChat({ id }) {
  if (busy || moving) return;
  const chat = await store.getChat(id);
  await store.removeChat(id);
  gone = chat;
  setTimeout(() => { if (gone === chat) { gone = null; drawPast(); } }, 15000);
  if (id === kept.id) await turn(fresh);
  drawPast();
}

async function undrop() {
  await store.putChat(gone);
  gone = null;
  drawPast();
}

// Сменить чат на экране: how готовит новый kept.
async function turn(how) {
  if (moving) return;
  moving = true;
  begin(true);
  chat.replaceChildren();
  hinted = false;
  try { await how(); } finally { moving = false; begin(false); }
  howLong();
  jot();
  drawPast();
  lacking("judge", "voice");
}

async function openChat(id) {
  if (busy || moving || id === kept.id) return;
  const next = await store.getChat(id);
  if (!next) return drawPast();
  if (kept.items.length || text.value.trim()) await store.putChat({ ...kept, draft: text.value });
  await turn(() => resume(next));
  if (side.classList.contains("open")) slide(false);                           // на телефоне меню закрывает чат
}

// Чего не хватает, чтобы роли ответили; сообщение в чате живёт, пока это не исправят.
function lacking(...roles) {
  $(".no-key", chat)?.remove();
  const what = settings.lack(...roles);
  if (!what) return false;
  sys(`Чтобы критик ответил, ${what}. `, button("Модели и провайдеры", settings.openModels)).classList.add("no-key");
  return true;
}

// ------------------------------------------------------------ чат
function add(node, toStart = false) {
  chat.append(node);
  if (toStart) node.scrollIntoView({ block: "start" }); else chat.scrollTop = chat.scrollHeight;
  return node;
}

const sys = (...parts) => add(el("div", "msg sys", ...parts.map((p) => (typeof p === "string" ? you(p) : p))));

function user(s) {
  const box = el("div", "msg user"), body = el("span", "", s);
  box.append(body, copyMark(s));
  if (s.length > FOLD_AT) {
    const short = s.slice(0, FOLD_AT).trimEnd() + " …";
    let open = false;
    const fold = button("Развернуть ▾", () => {
      open = !open;
      body.textContent = open ? s : short;
      fold.textContent = open ? "Свернуть ▴" : "Развернуть ▾";
    }, "fold");
    body.textContent = short;
    body.after(fold);
  }
  add(box);
}

// Значок «копировать»: два квадрата, после нажатия — зелёная галочка (как в окне).
function copyMark(raw) {
  let timer;
  const b = button("", async () => {
    try { await navigator.clipboard.writeText(raw); } catch { return; }
    b.classList.add("done");
    clearTimeout(timer);
    timer = setTimeout(() => b.classList.remove("done"), 1500);
  }, "copy");
  b.title = "Копировать";
  b.setAttribute("aria-label", "Копировать сообщение");
  b.append($("#copy-icon").content.cloneNode(true));
  return b;
}

// blocks: [{mood, parts: [[текст, статья методички или ""]]}]
function critic(blocks, raw) {
  const box = el("div", "msg critic");
  for (const { mood, parts } of blocks) {
    const img = el("img");
    img.src = faceUrl(mood);
    img.alt = mood;
    box.append(el("div", "block", img, el("div", "", ...parts.map(([s, ref]) =>
      ref ? link(s, () => openGuide(ref)) : s))));
  }
  box.append(copyMark(raw));
  add(box, true);
}

function loader(base, usual = "") {
  const box = sys(""), from = Date.now();
  let step = "";
  box.setAttribute("aria-live", "off");
  const draw = () => {
    const s = Math.floor((Date.now() - from) / 1000);
    const last = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 40;
    box.textContent = `${base}${step && ` (${step})`}… ${s >= 60 ? `${Math.floor(s / 60)} мин ` : ""}${s % 60} с${usual && `, ${usual}`}`;
    if (last) chat.scrollTop = chat.scrollHeight;                    // строка выросла — не прятать её под поле ввода
  };
  const timer = setInterval(draw, 1000);
  draw();
  return { step(s) { step = s; }, usual(s) { usual = s; }, stop() { clearInterval(timer); } };
}

// ------------------------------------------------------------ лицо
let mood = "внимательна", idleTimer, blinkTimer;
const { faceUrl } = sheets;
const rnd = (a, b) => a + Math.random() * (b - a);
const pick = (list) => list[Math.floor(Math.random() * list.length)];

// На узком экране лицо в меню, а меню закрыто: то же лицо — на кнопке «Меню».
const look = (blink) => { for (const s of ["#face img", "#show-side img"]) $(s).src = faceUrl(mood, blink); };

function face(m) {
  mood = m in FACES ? m : "внимательна";
  look();
  $("#mood").textContent = mood;
}

function blink() {
  clearTimeout(blinkTimer);
  blinkTimer = setTimeout(() => {
    look(true);
    blinkTimer = setTimeout(() => { look(); blink(); }, rnd(200, 400));
  }, busy ? rnd(5000, 8000) : rnd(10000, 15000));
}

function idle(after = 0) {
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    face(pick(POSITIVE));
    idleTimer = setTimeout(() => {
      face(pick(NEGATIVE));
      idle(rnd(2000, 4000));
    }, rnd(20000, 60000));
  }, after);
}

// Сменили лист персонажа: новое лицо и у прежних сообщений.
function redraw() {
  face(mood);
  for (const img of chat.querySelectorAll(".block img")) img.src = faceUrl(img.alt);
}

$("#face").onclick = () => {
  if (busy) return;
  face("озорство");
  idle(1000);
};

// ------------------------------------------------------------ облачко ожидания (сроки — из critic/waiting.py)
const cloud = { timer: 0, item: null, asked: false, due: 0, age: -1, last: 0 };

function cloudStart() {
  const now = Date.now() / 1000;
  Object.assign(cloud, { item: null, asked: false, due: now + about.bubble.first, age: -1, last: now });
  clearInterval(cloud.timer);
  cloud.timer = setInterval(cloudTick, 100);
}

function cloudStop() {
  clearInterval(cloud.timer);
  cloudHide();
}

function cloudHide() {
  cloud.age = -1;
  bubble.hidden = true;
  tail.toggleAttribute("hidden", true);
}

async function cloudAsk() {
  cloud.asked = true;
  const round = cloud.timer;
  const res = await ask("run", "bubble").catch(() => null);
  if (round === cloud.timer) cloud.item = res?.done || {};
}

function cloudTick() {
  const t = about.bubble, now = Date.now() / 1000, dt = now - cloud.last;
  cloud.last = now;
  if (cloud.age >= 0) {
    cloud.age = bubble.matches(":hover, :focus-within") ? Math.min(cloud.age, t.fade_from) : cloud.age + dt;
    if (cloud.age >= t.life) cloudHide(); else cloudDraw(Math.min(1, (t.life - cloud.age) / (t.life - t.fade_from)));
  }
  if (!cloud.asked && now >= cloud.due - t.lead) cloudAsk();
  if (now < cloud.due || (cloud.age < 0 && !cloud.item)) return;
  while (cloud.due <= now) cloud.due += t.every;
  if (cloud.age >= 0) return;
  const item = cloud.item;
  Object.assign(cloud, { item: null, asked: false });
  if (!item.quote && !item.remark) return;
  $(".quote", bubble).textContent = item.quote || "";
  $(".source", bubble).textContent = item.source ? `— ${item.source}` : "";
  $(".remark", bubble).textContent = item.remark || "";
  cloud.age = 0;
  bubble.hidden = false;
  tail.toggleAttribute("hidden", false);
  cloudDraw(1);
}

function cloudDraw(alpha) {
  const side = !NARROW.matches, f = $(side ? "#face img" : "#show-side img").getBoundingClientRect();
  const mouth = [f.left + f.width * 0.61, f.top + f.height * 0.72];        // уголок рта, как в ui/bubble.py
  bubble.style.left = side ? `${f.right + 34}px` : "12px";
  bubble.style.top = side ? "64px" : `${f.bottom + 22}px`;
  bubble.style.opacity = tail.style.opacity = alpha;
  const b = bubble.getBoundingClientRect();
  const y = Math.min(Math.max(mouth[1], b.top + 40), b.bottom - 40), x = Math.min(mouth[0] + 30, b.right - 60);
  const [p, q] = side ? [[b.left + 3, y - 14], [b.left + 3, y + 14]] : [[x - 13, b.top + 3], [x + 13, b.top + 3]];
  $("path", tail).setAttribute("d", `M${p}L${mouth}L${q}`);
}

$("button", bubble).onclick = cloudHide;

// ------------------------------------------------------------ действия
function begin(on) {
  busy = on;
  for (const id of ["#analyze", "#send", "#new-chat"]) $(id).disabled = on;
  $("#chats div").inert = on;
  clearTimeout(idleTimer);
  if (on) face("задумчива"); else idle(IDLE_HOLD);
  blink();
}

// Отказ сервиса — по-человечески: failed = {text, url} последнего сорвавшегося запроса.
function explain(failed) {
  const code = failed?.text.match(/^HTTP (\d+)/)?.[1], who = failed && settings.nameOf(failed.url);
  return { 401: `${who} не принял ключ. [Проверь|Проверьте], целиком ли он скопирован.`,
    402: `На счёте «${who}» не хватает средств.`,
    403: `${who} не принял ключ. [Проверь|Проверьте], целиком ли он скопирован и доступна ли по нему эта модель.` }[code];
}

// ------------------------------------------------------------ сколько ждать разбор (D-250)
const TIMES = "writing-critic-times", TIMES_MAX = 40;
const times = () => { try { return JSON.parse(localStorage.getItem(TIMES)) || []; } catch { return []; } };

function took(key, sec) {
  try { localStorage.setItem(TIMES, JSON.stringify([...times(), { key, sec }].slice(-TIMES_MAX))); } catch { /* места нет */ }
}

async function expect(s) {
  await ask("call", "setup", settings.wire());
  return ask("call", "expect", { text: s, past: times() });
}

async function howLong() {
  const s = text.value.trim(), story = !busy && s.split(/\s+/).length > STORY_WORDS;
  const line = story ? (await expect(s).catch(() => ({ line: "" }))).line : "";
  if (busy || s !== text.value.trim()) return;                                // пока считали, текст изменился
  $("#how-long").textContent = line;
  $("#how-long").hidden = !line;
  $("#free-limit").hidden = !!line || !settings.isFree();
}

const TASKS = { review: { base: "Разбираю рассказ", show: showReview }, chat: { base: "Диалог", show: showChat } };

async function work(op, name, args) {
  const { base, show } = TASKS[name], line = loader(base);
  begin(true);
  if (op === "run") kept.job = { name, text: args.text, got: args.got || {} };
  keep();
  if (name === "review") cloudStart();
  let res;
  try {
    await ask("call", "setup", settings.wire());
    const from = Date.now(), wait = name === "review" && op === "run" && await expect(args.text);
    if (wait) line.usual(wait.wait);
    res = await ask(op, name, args, { progress: line.step, got(a) { Object.assign(kept.job.got, a); keep(); } });
    if (wait && res.done && !res.done.partial && !args.got) took(wait.key, Math.round((Date.now() - from) / 1000));
  } catch (e) {
    res = { error: `Сбой: ${e.message}` };
  }
  line.stop();
  cloudStop();
  begin(false);
  howLong();
  const again = () => { box.querySelectorAll("button").forEach((b) => b.remove()); work("retry", name, { job: res.job }); };
  let box;
  if (res.done) {
    show(res.done);
    kept.page = await ask("call", "state");
    if (!res.done.partial) kept.job = null;
  }
  keep();
  if (res.error) face("обижена");
  const failed = res.failed || res.done?.failed, why = explain(failed);
  if (res.error || res.done?.partial) {
    const parts = [res.error ? why || res.error : `Разбор готов, не хватило только отзыва. ${why || failed?.text || "Модель не ответила."}`];
    if (why || /^HTTP 4(?!29)|нет связи/.test(failed?.text)) parts.push(button("Модели и провайдеры", settings.openModels));
    if (res.job) parts.push(button("Попробовать ещё раз", again));
    box = sys(...parts);
  }
}

function take(empty, ...roles) {
  const s = text.value.trim();
  if (!s) { sys(empty); return ""; }
  if (lacking(...roles)) { settings.openModels(); return ""; }                 // написанное остаётся в поле
  text.value = "";
  howLong();
  user(s);
  keep({ who: "user", text: s });
  return s;
}

function analyze() {
  if (busy) return;
  const s = take("Пустой текст — [вставь|вставьте] рассказ или [открой|откройте] файл.", "judge", "voice");
  if (s) work("run", "review", { text: s });
}

function showReview(r) {
  const blocks = [];
  for (const p of r.pieces) {
    if (p.start) blocks.push({ mood: p.mood, parts: [] });
    blocks.at(-1).parts.push(...p.parts, [" ", ""]);
  }
  critic(blocks, r.text);
  const runs = `прогонов судьи: ${r.vote.runs}${r.vote.maxed ? "  ⚠ достигнут максимум" : ""}`;
  chat.append(el("div", "msg sys", runs));
  for (const item of [{ who: "critic", blocks, text: r.text }, { who: "sys", text: runs }]) keep(item);
  face(blocks[0].mood);
}

function showChat(r) {
  const blocks = [{ mood: r.mood, parts: r.parts }];
  critic(blocks, r.text);
  keep({ who: "critic", blocks, text: r.text });
  face(r.mood);
  if (r.suggest) storyHint();
}

$("#analyze").onclick = analyze;
$("#send").onclick = () => {
  if (busy) return;
  const s = take("Пустой текст — [вставь|вставьте] реплику или [открой|откройте] файл.", "voice");
  if (s) work("run", "chat", { text: s });
};

function storyHint() {
  if (hinted) return;
  hinted = true;
  sys("Похоже на рассказ. Запустить разбор?", button("Разобрать", analyze));
}
text.dataset.youHint = HINT;
text.onkeydown = (e) => {
  if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey) || e.isComposing) return;
  e.preventDefault();
  if (!$("#send").disabled) $("#send").click();
};
let typing;
text.oninput = () => {
  if (text.value.split(/\s+/).length > STORY_WORDS) storyHint();
  clearTimeout(typing);
  typing = setTimeout(() => { jot(); howLong(); }, 500);
};
addEventListener("pagehide", () => jot());

const motifs = ({ main, others }) => {
  $("#motifs").textContent = main ? `темы шуток: главная — ${main}${others.length ? `; вторая — ${others.join(", ")}` : ""}` : "";
};

// Новый разговор: лист персонажа и темы шуток — по нынешним настройкам.
async function fresh() {
  await ask("call", "setup", settings.wire());
  const page = await ask("call", "clear");
  motifs(page.motifs);
  kept = blank(await ask("call", "state"));
}

// Вернуть прошлый чат. Прерванную задачу продолжаем по кнопке: ответы моделей могут быть платными.
async function resume(old) {
  await ask("call", "setup", settings.wire());
  motifs((await ask("call", "restore", old.page)).motifs);
  kept = old;
  for (const m of old.items) {
    if (m.who === "user") user(m.text);
    else if (m.who === "critic") critic(m.blocks, m.text);
    else if (!/^форма: .*POV: /.test(m.text)) sys(m.text);               // техническая строка в чатах до D-251
  }
  text.value = old.draft || "";
  hinted = old.items.length > 0;
  const { job } = old, mood = old.items.findLast((m) => m.who === "critic")?.blocks[0].mood;
  if (mood) face(mood);
  if (!job) return;
  const n = Object.keys(job.got).length;
  const box = sys(`${job.name === "review" ? "Разбор" : "Ответ"} не закончен. ${n ? "Готовые ответы моделей сохранились. " : ""}`,
    button("Продолжить", () => {
      if (busy) return;
      if (lacking("judge", "voice")) return settings.openModels();
      $("button", box).remove();
      work("run", job.name, { text: job.text, got: job.got });
    }));
}

$("#new-chat").onclick = async () => {
  if (busy || moving) return;
  if (kept.items.length) await store.putChat({ ...kept, draft: "" }).catch(() => {});       // черновик переходит в новый чат
  await turn(fresh);
  sys("Новый чат. [Вставь|Вставьте] текст: «Поболтать» — поговорить, «Разобрать рассказ» — полный разбор.");
};

$("#open-file").onclick = () => $("#file").click();
$("#file").onchange = async ({ target }) => {
  const file = target.files[0];
  if (!file) return;
  const note = sys(`Открываю файл: ${file.name}`);
  try {
    const got = await ask("call", "open", { data: await base64(file) });
    if (got.error) throw new Error(got.error);
    text.value = got.text;
    howLong();
    keep();
    note.textContent = `Загружен файл: ${file.name}`;
  } catch (e) {
    note.textContent = you(`Не удалось прочитать файл: ${e.message}`);          // набранное в поле остаётся
  }
  target.value = "";
};

const base64 = (file) => new Promise((ok, fail) => {
  const r = new FileReader();
  r.onload = () => ok(r.result.slice(r.result.indexOf(",") + 1));
  r.onerror = () => fail(new Error("браузер не смог его открыть"));
  r.readAsDataURL(file);
});

addEventListener("beforeunload", (e) => { if (busy) e.preventDefault(); });

// ------------------------------------------------------------ методичка
function inline(s, refs) {
  return s.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[A-Z]{2,4}-\d{3}\])/).map((p) =>
    refs?.[p] ? refs[p]() : refs?.[p.slice(1, -1)] ? refs[p.slice(1, -1)]() : p.length > 4 && p.startsWith("**") ? el("b", "", p.slice(2, -2))
      : p.length > 2 && p[0] === "*" ? el("i", "", p.slice(1, -1))
        : p.length > 2 && p[0] === "`" ? el("code", "", p.slice(1, -1)) : p);
}

const headings = () => [...guide.querySelectorAll("article :is(h3, h4, h5, h6)")].filter((e) => !e.closest("nav"));

function goTo(e) {
  $(".hit", guide)?.classList.remove("hit");
  e.classList.add("hit");
  const box = e.closest("article > details");
  if (box) box.open = true;
  e.scrollIntoView({ block: "start" });
}

// Оглавление: разделы и статьи с подстатьями раскрываются, статья открывается по щелчку. n — который это заголовок в тексте.
function contentsOf(list, heads) {
  const go = ({ title, n }) => button(title, () => goTo(heads[n]), "ref");
  const item = (i) => (i.parts.length ? el("details", "parts", el("summary", "", go(i)), ...i.parts.map(go)) : go(i));
  const part = (s) => (s.items.length
    ? el("details", "", el("summary", "", s.title), go({ title: "Весь раздел", n: s.n }), ...s.items.map(item)) : el("p", "", go(s)));
  return el("nav", "", el("h4", "", "Оглавление"), ...list.map(part));
}

// Сколько разделов стоит до оглавления: то же, что guide.front.
const front = (contents) => contents.findIndex((s) => /^\d/.test(s.title));

function renderGuide(md, contents) {
  const out = [], refs = {}, owner = {}, to = (title, n) => () => link(title, () => goTo(headings()[n]));
  for (const i of (contents || []).flatMap((s) => s.items)) {
    for (const c of i.codes) refs[c] = to(i.title, i.n);                                // код статьи в тексте — ссылка с её названием
    for (const k of [i, ...i.parts]) owner[k.n] = i;
  }
  let head = -1, steps = {};                                                            // «**Порог.**» в списке статьи — ссылка на подстатью
  for (const ln of md.split("\n").map((s) => s.trimEnd()).filter((s) => s && s !== "---")) {
    const h = ln.match(/^(#{1,6})\s+(.*)$/), level = h ? Math.min(h[1].length, 4) : 0;
    const art = h && owner[++head];
    if (h) steps = art && level === 3 ? Object.fromEntries(art.parts.map((p) => [`**${p.title}.**`, to(`${p.title}.`, p.n)])) : {};
    out.push(h ? el(`h${level + 2}`, "", ...inline(h[2]))
      : ln.startsWith("> ") ? el("blockquote", "", ...inline(ln.slice(2)))
        : el("p", ln.startsWith("**") ? "part" : "", ...inline(ln.replace(/^- /, "• "), { ...refs, ...steps })));
    if (art && level === 4) out.push(el("p", "part", "↑ ", refs[art.codes[0]]()));
  }
  if (contents) {
    const heads = out.filter((e) => /^H\d$/.test(e.tagName));
    const k = front(contents), at = contents.slice(0, k + 1).map((s) => heads[s.n]);     // первые разделы — до оглавления (D-257, D-282)
    const nav = contentsOf(contents.slice(k), heads);
    out.splice(out.indexOf(at[k]), 0, nav);
    at[k] = nav;
    for (let i = 0; i < k; i++) {                                                       // они сворачиваются, сначала открыты (D-283)
      const from = out.indexOf(at[i]), rest = out.slice(from + 1, out.indexOf(at[i + 1]));
      const box = el("details", "", el("summary", "", at[i]), ...rest);
      box.open = true;
      out.splice(from, rest.length + 1, box);
    }
  }
  $("article", guide).replaceChildren(...out);
}

// Методичка и рассказ о бесплатных моделях открываются в одном окне.
function showDoc(title, md, contents) {
  for (const id of ["#to-contents", "#to-help", "#guide search"]) $(id).hidden = !contents;
  if ($("h2", guide).textContent !== title) {
    $("h2", guide).textContent = title;
    renderGuide(md, contents);
    $("article", guide).scrollTop = 0;
  }
  guide.showModal();
}

// Место в методичке по коду статьи или названию раздела: сначала среди заголовков, после оглавления (как в окне).
function openGuide(name) {
  showDoc("Методичка: как писать, чтобы работало", about.guide, about.contents);
  $(".hit", guide)?.classList.remove("hit");
  $("#find").value = "";
  showFound();
  if (!name) return;
  const find = [name, ...[24, 16, 10].filter((n) => name.length > n).map((n) => name.slice(0, n).trimEnd())]
    .map((s) => s.toLowerCase());
  for (const sel of ["h5", "h4", "h3", "p"])
    for (const f of find)
      for (const e of guide.querySelectorAll(`article > nav ~ ${sel}`))
        if (e.textContent.toLowerCase().includes(f)) {
          goTo(e);
          return;
        }
}

// Поиск по методичке: правила те же, что в critic/guide.py (stems, search).
const flat = (s) => s.toLowerCase().replaceAll("ё", "е");
const stems = (s) => [...new Set((flat(s).match(/[а-яa-z]{3,}/g) || []).filter((w) => !about.skip.includes(w))
  .map((w) => w.slice(0, Math.max(4, w.length - 2))))];

function findIn(query, limit = 8) {
  const best = [], rest = [];
  for (const a of about.index) {
    let named = 0, score = 0;
    for (const w of stems(query).map((s) => " " + s)) {
      named += 10 * a.head.includes(w) + 6 * a.pain.includes(w) + 3 * a.part.includes(w);
      score += a.body.includes(w);
    }
    if (named + score) (named ? best : rest).push([named + score, a]);
  }
  return (best.length ? best : rest).sort((a, b) => b[0] - a[0]).slice(0, limit).map(([, a]) => a);
}

function showFound() {
  const query = $("#find").value, hits = findIn(query);
  $("#found").replaceChildren(...hits.map((a) => button(a.title, () => {
    $("#found").replaceChildren();
    goTo(headings()[a.n]);
  }, "ref")),
    ...(!hits.length && stems(query).length
      ? [el("p", "note", you("Такой статьи нет. [Попробуй|Попробуйте] другое слово или «Быструю помощь»."))] : []));
}
$("#find").oninput = showFound;
$("#find").onkeydown = (e) => {
  const [first] = e.key === "Enter" ? findIn(e.target.value, 1) : [];
  if (!first) return;
  $("#found").replaceChildren();
  goTo(headings()[first.n]);
};
$("#to-help").onclick = () => goTo(headings()[about.contents[front(about.contents) - 1].n]);
$("#open-guide").onclick = () => openGuide();
$("#open-free").onclick = ({ currentTarget: b }) => showDoc(b.textContent, about.freeDoc);
$("#wide-guide").onclick = ({ currentTarget: b }) => {
  const art = $("article", guide), top = art.getBoundingClientRect().top;
  const rows = art.querySelectorAll(":scope > :not(details), :scope > details > summary, :scope > details[open] > *");
  const seen = [...rows].find((e) => e.getBoundingClientRect().bottom > top);        // не терять место
  b.textContent = guide.classList.toggle("wide") ? "Сжать" : "На всю страницу";
  seen?.scrollIntoView({ block: "start" });
};
$("#to-contents").onclick = () => $("nav", guide).scrollIntoView({ block: "start" });
$("#close-guide").onclick = () => guide.close();

// ------------------------------------------------------------ узкий экран: лицо и настройки — меню, которое выезжает слева
const side = $("#side");

function slide(open) {
  side.classList.toggle("open", open);
  $("#show-side").setAttribute("aria-expanded", open);
  fold();
  if (!NARROW.matches) return;
  $(open ? "#hide-side" : "#show-side").focus();
}

// Закрытое меню не должно ловить Tab, а под открытым — страница.
function fold() {
  const open = side.classList.contains("open");
  side.inert = NARROW.matches && !open;
  $("main").inert = NARROW.matches && open;
}
NARROW.onchange = fold;
fold();
$("#show-side").onclick = () => slide(true);
$("#hide-side").onclick = $("#shade").onclick = () => slide(false);
addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("dialog[open]") && side.classList.contains("open")) slide(false); });

// ------------------------------------------------------------ запуск
face(mood);
idle();
blink();
const greeting = sys();
function greet() {
  const who = settings.who();
  address(who);
  greeting.textContent = (who.name ? `${who.name}, если` : "Если") + you(GREETING);
}
greet();
const loading = sys("Поли просыпается…");
loading.ariaLive = "off";                      // иначе программа чтения с экрана произносит каждое число

try {
  about = await ask("call", "about");
  settings.start(about, { ask, sys, changed() {
    if ($(".no-key", chat)) lacking("judge", "voice");
    greet();
    $("#where").textContent = `Рассказ уходит только сюда: ${settings.places()}.`;
    howLong();
  } });
  const old = await lastTime();
  await sheets.start({ chosen: settings.sheetId, save: settings.setSheet, changed: redraw });
  if (!old?.page) await fresh();
  loading.remove();
  if (old?.page) await resume(old);
  else text.value ||= old?.draft || "";
  howLong();
  ready = true;
  if (kept.items.length) sys("Это [твой|ваш] прошлый чат. Начать заново — «Новый чат».");
  keep();
  drawPast();
  $("#analyze").disabled = $("#send").disabled = $("#new-chat").disabled = false;
  lacking("judge", "voice");
} catch (e) {
  loading.textContent = you(`Не удалось запустить критика: ${e.message}. [Обнови|Обновите] страницу или [открой|откройте] её в свежей версии браузера.`);
}
