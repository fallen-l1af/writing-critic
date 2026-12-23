// Страница: чат, лицо, облачко, ключ. Разбор и тексты промптов — в critic/ (через worker.js и bridge.py).

const $ = (sel, root = document) => root.querySelector(sel);
const FACES = __FACES__;
const POSITIVE = ["восторг", "умилена", "внимательна"], NEGATIVE = ["скептична", "придирчива", "обижена", "задумчива"];
const STORY_WORDS = 140, FOLD_AT = 320, IDLE_HOLD = 10000;
const GREETING = "Если написал что-то крутое, жми «Разобрать рассказ». Если хочешь просто поговорить или обсудить "
  + "разобранное, не стесняйся — кнопка «Поболтать» для этого и создана.";

const chat = $("#chat"), text = $("#text"), setup = $("#setup"), guide = $("#guide"), bubble = $("#bubble"), tail = $("#tail");
let about, service, busy = false, hinted = false;

// ------------------------------------------------------------ разбор (worker.js)
const worker = new Worker("worker.js?v=__VERSION__", { type: "module" });
const waiting = new Map();
let seq = 0;

worker.onmessage = ({ data }) => {
  const w = waiting.get(data.id);
  if (data.progress) return w.progress?.(data.progress);
  waiting.delete(data.id);
  if (data.error) w.fail(new Error(data.error)); else w.ok(data.result);
};

function ask(op, name, args = {}, progress) {
  return new Promise((ok, fail) => {
    waiting.set(++seq, { ok, fail, progress });
    worker.postMessage({ id: seq, op, name, args });
  });
}

// ------------------------------------------------------------ ключ и имя: только в этом браузере
const store = {
  get() { try { return JSON.parse(localStorage.getItem("writing-critic")) || {}; } catch { return {}; } },
  set(v) { try { localStorage.setItem("writing-critic", JSON.stringify(v)); } catch { /* хранилище закрыто: помним до перезагрузки */ } },
};
let mine = store.get();

function openSetup() {
  $("#key").value = mine.key || "";
  $("#name").value = mine.name || "";
  $("#gender").value = mine.gender || "n";
  setup.showModal();
}

setup.addEventListener("close", async () => {
  mine = { key: $("#key").value.trim(), name: $("#name").value.trim(), gender: $("#gender").value };
  store.set(mine);
  $("#key").value = "";
  if (mine.key) $(".no-key", chat)?.remove();
  if (about) await ask("call", "setup", { service, ...mine });
});

function noKey() {
  if (mine.key) return false;
  $(".no-key", chat)?.remove();
  const box = sys("Чтобы критик ответил, нужен бесплатный ключ. ");
  box.classList.add("no-key");
  box.append(button("Где взять ключ", openSetup));
  return true;
}

// ------------------------------------------------------------ чат
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids);
  return e;
}

function button(label, onclick, cls) {
  const b = el("button", cls, label);
  b.type = "button";
  b.onclick = onclick;
  return b;
}

function add(node, toStart = false) {
  chat.append(node);
  if (toStart) node.scrollIntoView({ block: "start" }); else chat.scrollTop = chat.scrollHeight;
  return node;
}

const sys = (s) => add(el("div", "msg sys", s));

function user(s) {
  const box = el("div", "msg user"), body = el("span", "", s);
  box.append(body);
  if (s.length > FOLD_AT) {
    const short = s.slice(0, FOLD_AT).trimEnd() + " …";
    let open = false;
    const fold = button("Развернуть ▾", () => {
      open = !open;
      body.textContent = open ? s : short;
      fold.textContent = open ? "Свернуть ▴" : "Развернуть ▾";
    }, "fold");
    body.textContent = short;
    box.append(fold);
  }
  add(box);
}

// blocks: [{mood, parts: [[текст, статья методички или ""]]}]
function critic(blocks, raw) {
  const box = el("div", "msg critic");
  for (const { mood, parts } of blocks) {
    const img = el("img");
    img.src = faceUrl(mood);
    img.alt = mood;
    box.append(el("div", "block", img, el("div", "", ...parts.map(([s, ref]) =>
      ref ? button(s, () => openGuide(ref), "ref") : s))));
  }
  const copy = button("Копировать", async () => {
    try { await navigator.clipboard.writeText(raw); } catch { return; }
    copy.textContent = "✓ Скопировано";
    copy.classList.add("done");
    setTimeout(() => { copy.textContent = "Копировать"; copy.classList.remove("done"); }, 1500);
  }, "copy");
  box.append(copy);
  add(box, true);
}

function loader(base) {
  const box = sys(""), from = Date.now();
  let step = "";
  box.setAttribute("aria-live", "off");
  const draw = () => {
    const s = Math.floor((Date.now() - from) / 1000);
    box.textContent = `${base}${step && ` (${step})`}… ${s >= 60 ? `${Math.floor(s / 60)} мин ` : ""}${s % 60} с`;
  };
  const timer = setInterval(draw, 1000);
  draw();
  return { step(s) { step = s; draw(); }, stop() { clearInterval(timer); } };
}

// ------------------------------------------------------------ лицо
let mood = "внимательна", idleTimer, blinkTimer;
const faceUrl = (m, blink) => `faces/${FACES[m] ?? FACES["внимательна"]}${blink ? "b" : ""}.svg?v=__VERSION__`;
const rnd = (a, b) => a + Math.random() * (b - a);
const pick = (list) => list[Math.floor(Math.random() * list.length)];

function face(m) {
  mood = m in FACES ? m : "внимательна";
  $("#face img").src = faceUrl(mood);
  $("#mood").textContent = mood;
}

function blink() {
  clearTimeout(blinkTimer);
  blinkTimer = setTimeout(() => {
    $("#face img").src = faceUrl(mood, true);
    blinkTimer = setTimeout(() => { $("#face img").src = faceUrl(mood); blink(); }, rnd(200, 400));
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
  const f = $("#face img").getBoundingClientRect(), side = innerWidth > 760;
  const mouth = [f.left + f.width * 0.61, f.top + f.height * 0.72];        // уголок рта, как в ui/bubble.py
  bubble.style.left = side ? `${f.right + 34}px` : "12px";
  bubble.style.top = side ? "64px" : `${f.bottom + 26}px`;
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
  for (const id of ["#analyze", "#send", "#clear"]) $(id).disabled = on;
  clearTimeout(idleTimer);
  if (on) face("задумчива"); else idle(IDLE_HOLD);
  blink();
}

async function work(op, name, args, base, show) {
  const line = loader(base);
  begin(true);
  if (base.startsWith("Разбираю")) cloudStart();
  let res;
  try {
    res = await ask(op, name, args, line.step);
  } catch (e) {
    res = { error: `Сбой: ${e.message}` };
  }
  line.stop();
  cloudStop();
  begin(false);
  const again = () => { box.querySelectorAll("button").forEach((b) => b.remove()); work("retry", name, { job: res.job }, base, show); };
  let box;
  if (res.done) show(res.done);
  if (res.error) face("обижена");
  const badKey = /HTTP 40[13]/.test(res.error || "");
  if (badKey) res.error = `${about.services[service].label} не принял ключ. Проверьте, целиком ли он скопирован.`;
  if (res.error || res.done?.partial) {
    box = sys(res.error || "Разбор готов, не хватило только отзыва: модель не ответила.");
    if (badKey) box.append(button("Проверить ключ", openSetup));
    if (res.job) box.append(button("Попробовать ещё раз", again));
  }
}

function take(empty) {
  const s = text.value.trim();
  if (!s) { sys(empty); return ""; }
  if (noKey()) { openSetup(); return ""; }                 // написанное остаётся в поле
  text.value = "";
  user(s);
  return s;
}

function analyze() {
  if (busy) return;
  const s = take("Пустой текст — вставьте рассказ или откройте файл.");
  if (s) work("run", "review", { text: s }, "Разбираю рассказ", showReview);
}

function showReview(r) {
  sys(r.meta);
  const blocks = [];
  for (const p of r.pieces) {
    if (p.start) blocks.push({ mood: p.mood, parts: [] });
    blocks.at(-1).parts.push(...p.parts, [" ", ""]);
  }
  critic(blocks, r.text);
  chat.append(el("div", "msg sys", `прогонов судьи: ${r.vote.runs}${r.vote.maxed ? "  ⚠ достигнут максимум" : ""}`));
  face(blocks[0].mood);
}

$("#analyze").onclick = analyze;
$("#send").onclick = () => {
  if (busy) return;
  const s = take("Пустой текст — вставьте реплику или откройте файл.");
  if (s) work("run", "chat", { text: s }, "Диалог", (r) => {
    critic([{ mood: r.mood, parts: r.parts }], r.text);
    face(r.mood);
    if (r.suggest) storyHint();
  });
};

function storyHint() {
  if (hinted) return;
  hinted = true;
  sys("Похоже на рассказ. Запустить разбор?").append(button("Разобрать", analyze));
}
text.oninput = () => { if (text.value.split(/\s+/).length > STORY_WORDS) storyHint(); };

const motifs = ({ main, others }) => {
  $("#motifs").textContent = main ? `темы шуток: главная — ${main}${others.length ? `; вторая — ${others.join(", ")}` : ""}` : "";
};

$("#clear").onclick = async () => {
  chat.replaceChildren();
  hinted = false;
  motifs((await ask("call", "clear")).motifs);
  sys("Чат очищен. Вставьте текст: «Поболтать» — поговорить, «Разобрать рассказ» — полный разбор.");
};

$("#open-file").onclick = () => $("#file").click();
$("#file").onchange = async ({ target }) => {
  const file = target.files[0];
  if (!file) return;
  const data = await file.arrayBuffer(), head = new Uint8Array(data, 0, Math.min(2, data.byteLength));
  const wide = { "255,254": "utf-16le", "254,255": "utf-16be" }[head.join()];
  try {
    text.value = new TextDecoder(wide || "utf-8", { fatal: true }).decode(data);
  } catch {
    text.value = new TextDecoder("windows-1251").decode(data);       // старые файлы «Блокнота»
  }
  target.value = "";
  sys(`Загружен файл: ${file.name}`);
};

$("#open-setup").onclick = openSetup;
addEventListener("beforeunload", (e) => { if (busy) e.preventDefault(); });

// ------------------------------------------------------------ методичка
function inline(s) {
  return s.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/).map((p) =>
    p.length > 4 && p.startsWith("**") ? el("b", "", p.slice(2, -2))
      : p.length > 2 && p[0] === "*" ? el("i", "", p.slice(1, -1))
        : p.length > 2 && p[0] === "`" ? el("code", "", p.slice(1, -1)) : p);
}

function renderGuide(md) {
  const out = [];
  for (const ln of md.split("\n").map((s) => s.trimEnd()).filter(Boolean)) {
    const h = ln.match(/^(#{1,6})\s+(.*)$/);
    out.push(h ? el(`h${Math.min(h[1].length, 3) + 2}`, "", ...inline(h[2]))
      : ln.startsWith("> ") ? el("blockquote", "", ...inline(ln.slice(2)))
        : el("p", "", ...inline(ln.replace(/^- /, "• "))));
  }
  $("article", guide).replaceChildren(...out);
}

// Место в методичке по коду статьи или названию раздела: сначала среди заголовков (как в окне).
function openGuide(name) {
  guide.showModal();
  $(".hit", guide)?.classList.remove("hit");
  if (!name) return;
  const find = [name, ...[24, 16, 10].filter((n) => name.length > n).map((n) => name.slice(0, n).trimEnd())]
    .map((s) => s.toLowerCase());
  for (const sel of ["h5", "h4", "h3", "p"])
    for (const f of find)
      for (const e of guide.querySelectorAll(`article ${sel}`))
        if (e.textContent.toLowerCase().includes(f)) {
          e.classList.add("hit");
          e.scrollIntoView({ block: "start" });
          return;
        }
}
$("#open-guide").onclick = () => openGuide();
$("header button", guide).onclick = () => guide.close();

// ------------------------------------------------------------ запуск
face(mood);
idle();
blink();
sys(GREETING);
const loading = sys("Поли просыпается: первая загрузка — около 12 МБ, дальше быстрее…");

try {
  about = await ask("call", "about");
  service = Object.keys(about.services)[0];
  const s = about.services[service];
  for (const k of ["label", "about", "steps", "privacy"]) $(`[data-${k}]`).textContent = s[k];
  $("[data-link]").href = s.key_url;
  $("#where").textContent = `Рассказ уходит только в ${s.label}, где работает модель.`;
  motifs(about.motifs);
  renderGuide(about.guide);
  await ask("call", "setup", { service, ...mine });
  loading.remove();
  $("#analyze").disabled = $("#send").disabled = false;
  noKey();
} catch (e) {
  loading.textContent = `Не удалось запустить критика: ${e.message}. Обновите страницу или откройте её в свежей версии браузера.`;
}
