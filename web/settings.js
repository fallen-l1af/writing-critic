// Настройки: модели и провайдеры, обращение, прогоны судьи, авторы, размер текста. Правки сохраняются сами,
// хранятся только в этом браузере; в critic/ они уходят перед каждой задачей (wire → Page.setup в bridge.py).

import { $, button, el, you } from "./dom.js?v=__VERSION__";

const FREE = "slot0", ROLES = { judge: "Судья", voice: "Голос/диалог" };
const CLAUDE = { label: "claude", url: "https://api.anthropic.com/v1" };
const SIZE = { ui: [70, 200], guide: [70, 230] };            // %, как пределы A−/A+ в окне
const dialog = $("#models"), marks = new Map(), slots = {};
let about, host, mine = read(), before;

function read() {
  try { return JSON.parse(localStorage.getItem("writing-critic")) || {}; } catch { return {}; }
}

function save() {
  try { localStorage.setItem("writing-critic", JSON.stringify(mine)); } catch { /* хранилище закрыто: помним до перезагрузки */ }
  if (about) $("#runs").hidden = freeJudge();
  host?.changed();
}

// ------------------------------------------------------------ размер текста
function resize() {
  document.documentElement.style.fontSize = `${mine.size?.ui || 100}%`;
  $("#guide").style.setProperty("--size", (mine.size?.guide || 100) / 100);
}

for (const b of document.querySelectorAll("[data-size]"))
  b.onclick = () => {
    const name = b.dataset.size, [lo, hi] = SIZE[name], now = mine.size?.[name] || 100;
    mine.size = { ...mine.size, [name]: Math.min(hi, Math.max(lo, now + 10 * b.dataset.step)) };
    resize();
    save();
  };
resize();

// ------------------------------------------------------------ что уходит в critic/
export function wire() {
  const { name, gender, formal, pets, persona, runs, authors, roles, providers } = mine, out = {};
  for (const [slot, p] of Object.entries(providers))
    if (p.on) out[slot] = slot === FREE ? { service: about.free.service, key: p.key }
      : { label: caption(slot), kind: p.kind, base_url: p.url.trim(), key: p.key };
  return { name, gender, formal, pets: pets.on && pets.name === name ? pets.list : "", persona, runs, authors, roles, providers: out };
}

const url = (slot) => (slot === FREE ? about.free.base_url : mine.providers[slot].url.trim());
const label = (slot) => (slot === FREE ? about.free.label : mine.providers[slot].label.trim() || `провайдер ${slot.at(-1)}`);
const caption = (slot) => `${slot.at(-1)} · ${label(slot)}${slot === FREE ? " (бесплатно)" : ""}`;
const used = () => [...new Set(Object.values(mine.roles).map((r) => r.slot))];

// Как config.free_judge: прогоны бесплатной модели совпадают, выбирать их число незачем (D-242).
const freeJudge = () => about.free.judge.includes(mine.roles.judge.model)
  && url(mine.roles.judge.slot).replace(/\/+$/, "") === about.free.base_url;

export const who = () => ({ name: mine.name, gender: mine.gender, formal: mine.formal });
export const places = () => [...new Set(used().map(label))].join(" и ");
export const isFree = () => used().includes(FREE);
export const nameOf = (address) => {
  const slot = used().find((s) => url(s) && address.startsWith(url(s).replace(/\/+$/, "")));
  return slot ? label(slot) : new URL(address).host;
};

const badUrl = (s) => !/^(https:\/\/[^/\s]+|http:\/\/(localhost|127\.0\.0\.1)(?=[:/]|$))\S*$/.test(s);

export function lack(...roles) {
  for (const role of roles) {
    const { slot, model } = mine.roles[role], who = `у провайдера «${label(slot)}»`;
    if (!mine.providers[slot].key) return slot === FREE ? `нужен бесплатный ключ ${label(slot)}` : `[впиши|впишите] ключ ${who}`;
    if (!url(slot)) return `[впиши|впишите] base_url ${who}`;
    if (badUrl(url(slot))) return `[исправь|исправьте] base_url ${who}: он начинается с https://`;
    if (!model) return `[добавь|добавьте] модель ${who}`;
  }
  return "";
}

// ------------------------------------------------------------ модели и роли
const active = () => Object.keys(mine.providers).filter((s) => mine.providers[s].on);

function usual(slot) {
  const p = mine.providers[slot];
  return slot === FREE ? about.free.models : p.kind === "anthropic" ? about.models.anthropic
    : p.url.includes("requesty") ? about.models.openai : [];
}

const modelsOf = (slot) => mine.providers[slot].models || usual(slot);

function suggested(role, slot) {
  const known = modelsOf(slot);
  return (role === "voice" && known.find((m) => about.models.voice_first.includes(m))) || known[0] || "";
}

function setRole(role, slot) {
  const old = mine.roles[role];
  mine.chosen[`${role} ${old.slot}`] = old.model;
  const model = mine.chosen[`${role} ${slot}`];
  mine.roles[role] = { slot, model: modelsOf(slot).includes(model) ? model : suggested(role, slot) };
}

// Модель роли убрали или её провайдер сменил тип — подобрать другую из нынешнего списка.
function settle(slot) {
  const moved = [];
  for (const role in ROLES) {
    const r = mine.roles[role];
    if (r.slot !== slot || modelsOf(slot).includes(r.model)) continue;
    r.model = suggested(role, slot);
    if (r.model) moved.push(`${ROLES[role]} теперь на модели ${r.model}.`);
  }
  return moved.join(" ");
}

const say = (text = "") => { $(".say", dialog).textContent = you(text); };

function options(select, items, value) {
  select.replaceChildren(...items.map(([v, text]) => new Option(text, v, false, v === value)));
}

function draw() {
  $(".roles", dialog).replaceChildren(...Object.entries(ROLES).map(([role, name]) => {
    const { slot, model } = mine.roles[role], where = el("select"), what = el("select");
    options(where, active().map((s) => [s, caption(s)]), slot);
    options(what, modelsOf(slot).length ? modelsOf(slot).map((m) => [m, m]) : [["", you("[добавь|добавьте] модель ниже")]], model);
    where.setAttribute("aria-label", `${name}: провайдер`);
    what.setAttribute("aria-label", `${name}: модель`);
    where.onchange = () => { setRole(role, where.value); done(); };
    what.onchange = () => { mine.roles[role].model = what.value; done(); };
    return el("div", "role", el("span", "", name), where, what);
  }));
  for (const s of Object.values(slots)) s.draw();
}

function done(text) {
  save();
  draw();
  say(text);
}

function toggle(slot, on) {
  mine.providers[slot].on = on;
  if (!active().length) {
    mine.providers[slot].on = true;
    return done("Хотя бы один провайдер должен быть включён.");
  }
  const moved = Object.keys(ROLES).filter((r) => !mine.providers[mine.roles[r].slot].on);
  for (const role of moved) setRole(role, active()[0]);
  done(moved.length ? `Теперь на провайдере «${label(active()[0])}»: ${moved.map((r) => ROLES[r].toLowerCase()).join(" и ")}.` : "");
}

// Вписали ключ, а у провайдера роли ключа нет: скорее всего, работать хотят на этом.
function adopt(slot) {
  if (!mine.providers[slot].key || !url(slot)) return "";
  const moved = Object.keys(ROLES).filter((r) => mine.roles[r].slot !== slot && !mine.providers[mine.roles[r].slot].key);
  for (const role of moved) setRole(role, slot);
  return moved.length ? `Теперь на провайдере «${label(slot)}»: ${moved.map((r) => ROLES[r].toLowerCase()).join(" и ")}.` : "";
}

// ------------------------------------------------------------ список моделей с проверкой (D-226)
const markKey = (slot, model) => JSON.stringify([slot === FREE ? "openai" : mine.providers[slot].kind, url(slot), mine.providers[slot].key, model]);

async function probe(slot, again) {
  if (!mine.providers[slot].key || !url(slot) || badUrl(url(slot))) return;
  await Promise.all(modelsOf(slot).map(async (model) => {
    const key = markKey(slot, model), [kind, address, secret] = JSON.parse(key);
    if (marks.get(key)?.wait || (marks.has(key) && !again)) return;
    marks.set(key, { ok: null, why: "проверяю…", wait: true });
    const res = await host.ask("run", "check", { kind, url: address, key: secret, model }).catch((e) => ({ error: e.message }));
    marks.set(key, res.done || { ok: null, why: res.error });
    slots[slot].draw();
  }));
}

function modelMenu(slot) {
  let open = false;
  const rows = el("div"), tail = el("div"), input = el("input"), hint = el("p", "note");
  input.setAttribute("aria-label", "id модели");
  input.placeholder = "id модели, как его пишет провайдер";
  input.spellcheck = false;
  const add = () => {
    const m = input.value.trim();
    input.value = "";
    if (!m || modelsOf(slot).includes(m)) return;
    mine.providers[slot].models = [...modelsOf(slot), m];
    done(settle(slot));
  };
  const remove = (m) => {
    const rest = modelsOf(slot).filter((x) => x !== m);
    if (!rest.length) return say("В списке должна остаться хотя бы одна модель.");
    mine.providers[slot].models = rest;
    done(settle(slot));
  };
  input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } };
  const btn = button("", () => { open = !open; show(); }), body = el("div", "models",
    rows, el("div", "row", input, button("Добавить модель", add)), tail, hint);

  function show() {
    const known = modelsOf(slot), ready = mine.providers[slot].key && url(slot);
    btn.textContent = `Модели: ${known.length} ${open ? "▴" : "▾"}`;
    btn.setAttribute("aria-expanded", open);
    body.hidden = !open;
    if (!open) return;
    probe(slot);
    rows.replaceChildren(...known.map((m) => {
      const { ok = null, why = "" } = marks.get(markKey(slot, m)) || {}, dot = el("span", "mark", { true: "✓", false: "✕" }[ok] || "");
      dot.classList.add({ true: "ok", false: "bad" }[ok] || "none");
      dot.setAttribute("role", "img");
      dot.setAttribute("aria-label", { true: "отвечает", false: "недоступна" }[ok] || "не проверена");
      return el("div", "model", dot, el("span", "id", m), el("span", "why", you(why)), button("Убрать", () => remove(m)));
    }));
    tail.replaceChildren();
    if (known.length) tail.append(button("Проверить заново", () => { probe(slot, true); show(); }));
    if (mine.providers[slot].models && usual(slot).length && String(known) !== String(usual(slot)))
      tail.append(button("Вернуть обычный список", () => { mine.providers[slot].models = null; done(settle(slot)); }));
    hint.textContent = you((ready ? "Проверка — один короткий вопрос каждой модели."
      : "Чтобы проверить модели, [впиши|впишите] base_url и ключ.")
      + (slot === FREE ? ` Бесплатны не все модели ${about.free.label}: за остальные он спишет деньги.` : ""));
  }
  return { nodes: [btn, body], show };
}

// ------------------------------------------------------------ провайдеры
function field(slot, name, text, type = "text", placeholder = "") {
  const input = el("input"), p = mine.providers[slot];
  Object.assign(input, { type, placeholder, value: p[name], spellcheck: false, autocomplete: "off" });
  input.oninput = () => {
    p[name] = name === "key" ? input.value.trim() : input.value;
    save();
  };
  input.onchange = () => {                           // дописали: теперь можно и проверять, и переключать
    const text = name === "url" ? settle(slot) : "";
    done([text, adopt(slot), name === "url" && p.url && badUrl(p.url.trim()) ? "base_url должен начинаться с https://" : ""].filter(Boolean).join(" "));
  };
  return { input, node: el("label", "", text, input) };
}

// Подпись, которая сменится вместе с обращением (address в dom.js).
function told(tag, text) {
  const e = el(tag, tag === "p" ? "note" : "", you(text));
  e.dataset.you = text;
  return e;
}

function block(slot) {
  const p = mine.providers[slot], check = el("input"), title = el("b"), menu = modelMenu(slot);
  check.type = "checkbox";
  check.onchange = () => toggle(slot, check.checked);
  const body = el("div", "slot"), key = field(slot, "key", "Ключ (api_key)", "password");
  const seen = el("input"), peek = el("label", "use peek", seen, "Показать ключ");
  seen.type = "checkbox";
  seen.onchange = () => { key.input.type = seen.checked ? "text" : "password"; };
  if (slot === FREE) {
    const link = el("a", "", "Получить ключ");
    Object.assign(link, { href: about.free.key_url, target: "_blank", rel: "noopener noreferrer" });
    body.append(told("p", about.free.about), el("p", "note", told("span", about.free.steps), " ", link),
      el("p", "note", about.free.privacy), key.node, peek);
  } else {
    const kind = el("select"), name = field(slot, "label", "Название"),
      address = field(slot, "url", "base_url — адрес сервиса", "url", "https://api.openai.com/v1");
    options(kind, [["openai", "openai (почти все сервисы)"], ["anthropic", "anthropic (Claude напрямую)"]], p.kind);
    kind.onchange = () => {
      p.kind = kind.value;
      p.models = null;                               // у другого типа другие модели
      if (p.kind === "anthropic" && !p.key && (!p.url || p.url === about.own.url))
        for (const [k, f] of [["label", name], ["url", address]]) p[k] = f.input.value = CLAUDE[k];
      done(settle(slot));
    };
    body.append(name.node, el("label", "", "Тип", kind), address.node, key.node, peek);
  }
  body.append(...menu.nodes);
  slots[slot] = {
    key: key.input,
    hide() { seen.checked = false; seen.onchange(); },
    draw() {
      check.checked = p.on;
      title.textContent = slot === FREE ? `Использовать провайдера 0 — бесплатная модель на ${label(slot)}`
        : `Использовать провайдера ${slot.at(-1)}${p.label.trim() ? ` — ${p.label.trim()}` : ""}`;
      body.hidden = !p.on;
      menu.show();
    },
  };
  return el("section", "", el("label", "use", check, title), body);
}

export function openModels() {
  draw();
  for (const s of Object.values(slots)) s.hide();       // открыли заново — ключи снова скрыты
  say();
  before = JSON.stringify(mine.roles);
  dialog.showModal();
  if (lack("judge", "voice")) slots[mine.roles.judge.slot].key.focus();
}

$(".main", dialog).onclick = () => dialog.close();
dialog.addEventListener("close", () => {
  const { judge, voice } = mine.roles;
  if (before !== JSON.stringify(mine.roles))
    host.sys(`Судья — ${caption(judge.slot)}, ${judge.model}; голос/диалог — ${caption(voice.slot)}, ${voice.model}.`);
});

// ------------------------------------------------------------ обращение и персонаж
// mine.pets: {on, list, name, own} — name: для какого имени список; own: его правил сам посетитель.
const user = $("#user"), sheet = $("#persona textarea");
let inventing = "";                                  // имя, для которого обращения сейчас придумываются

function drawPets(hint) {
  const { on, list, name } = mine.pets;
  $("#pets-on").checked = on;
  $("#pets").disabled = !on;
  $("#pets").value = name === mine.name ? list : "";
  $("#pets-hint").textContent = you(hint || (!on ? "Критик будет звать [тебя|вас] только по имени."
    : !mine.name ? "[Впиши|Впишите] имя, и критик придумает ласковые обращения."
      : inventing === mine.name ? `Придумываю обращения для имени «${mine.name}»…` : "Через запятую. Можно поправить или удалить лишние."));
}

// Попросить модель голоса придумать обращения, если для этого имени их ещё нет (как в окне, D-207).
async function invent(force) {
  const { name, gender, pets } = mine;
  if (!pets.on || !name || inventing === name || (!force && pets.name === name)) return drawPets();
  const need = lack("voice");
  if (need) return drawPets(`[Впиши|Впишите] свои обращения, через запятую. Чтобы их придумал критик, ${need}.`);
  const { slot, model } = mine.roles.voice, p = mine.providers[slot];
  inventing = name;
  drawPets();
  const res = await host.ask("run", "petnames", { kind: slot === FREE ? "openai" : p.kind, url: url(slot), key: p.key, model, name, gender })
    .catch((e) => ({ error: e.message }));
  if (inventing === name) inventing = "";
  if (mine.name !== name || (mine.pets.name === name && mine.pets.own)) return;   // имя сменили или вписали своё
  if (!res.done) return drawPets("Не получилось придумать. [Впиши|Впишите] свои, через запятую.");
  mine.pets = { ...mine.pets, list: res.done.pets, name, own: false };
  save();
  drawPets();
  if (!user.open && mine.pets.on) host.sys(`Буду звать [тебя|вас] ласково: ${res.done.pets}. Поправить — «Как к [тебе|вам] обращаться».`);
}

$("#open-user").onclick = () => {
  $("#name").value = mine.name;
  $("#gender").value = mine.gender;
  $("#formal").value = mine.formal ? "1" : "";
  user.showModal();
  invent();
};
$("#name").onchange = ({ target }) => {
  mine.name = target.value.trim();
  save();
  invent();
};
$("#gender").onchange = ({ target }) => {
  mine.gender = target.value;
  save();
  invent(mine.pets.name === mine.name && !mine.pets.own);
};
$("#formal").onchange = ({ target }) => {
  mine.formal = !!target.value;
  save();
  drawPets();
};
$("#pets-on").onchange = ({ target }) => {
  mine.pets.on = target.checked;
  save();
  invent(!mine.pets.list.trim());
};
$("#pets").oninput = ({ target }) => {
  Object.assign(mine.pets, { list: target.value, name: mine.name, own: true });
  save();
};
$("#open-persona").onclick = () => {
  sheet.value = mine.persona || about.persona;
  $("#persona").showModal();
  sheet.scrollTop = 0;
};
sheet.oninput = () => {
  const text = sheet.value.trim();
  mine.persona = text && text !== about.persona.trim() ? sheet.value : null;       // null — исходный лист
  save();
};
$("#persona-reset").onclick = () => {
  mine.persona = null;
  sheet.value = about.persona;
  save();
};

// ------------------------------------------------------------ лист персонажа (sheets.js)
export const sheetId = () => mine.sheet || "";
export const setSheet = (id) => { mine.sheet = id; save(); };

// ------------------------------------------------------------ прогоны, авторы

function drawRuns() {
  const range = (n) => Array.from({ length: n }, (_, i) => [i + 1, i + 1]);
  options($("#runs-min"), range(5), mine.runs[0]);
  options($("#runs-max"), range(8), mine.runs[1]);
}

for (const [i, id] of ["#runs-min", "#runs-max"].entries())
  $(id).onchange = ({ target }) => {
    mine.runs[i] = +target.value;
    if (mine.runs[0] > mine.runs[1]) mine.runs[1 - i] = Math.min(+target.value, i ? 5 : 8);
    drawRuns();
    save();
  };

function drawAuthors() {
  const title = () => { $("#authors summary").textContent = `Приоритетные авторы (${mine.authors.length})`; };
  $("#authors div").replaceChildren(...about.authors.map(({ name, folder }) => {
    const box = el("input");
    box.type = "checkbox";
    box.checked = mine.authors.includes(folder);
    box.onchange = () => {
      mine.authors = about.authors.map((a) => a.folder).filter((f) => (f === folder ? box.checked : mine.authors.includes(f)));
      title();
      save();
    };
    return el("label", "", box, name);
  }));
  title();
}

$("#open-models").onclick = openModels;

// ------------------------------------------------------------ запуск
export function start(info, hooks) {
  about = info;
  host = hooks;
  const old = mine, own = { on: false, label: "", kind: "openai", url: "", key: "", models: null };
  const free = { slot: FREE, model: about.free.models[0] }, known = about.authors.map((a) => a.folder);
  mine = {
    name: "", gender: "n", formal: false, chosen: {}, runs: about.runs, persona: null, pets: { on: true, list: "", name: "", own: false }, ...old,
    authors: old.authors?.filter((f) => known.includes(f)) || about.authors.filter((a) => a.on).map((a) => a.folder),
    providers: {
      slot0: { on: true, key: old.key || "", models: null, ...old.providers?.slot0 },
      slot1: { ...own, ...about.own, ...old.providers?.slot1 },
      slot2: { ...own, ...old.providers?.slot2 },
    },
    roles: { judge: { ...free }, voice: { ...free }, ...old.roles },
  };
  delete mine.key;                                   // первая версия страницы хранила один ключ
  for (const slot in mine.providers) settle(slot);
  $(".slots", dialog).replaceChildren(...Object.keys(mine.providers).map(block));
  drawRuns();
  drawAuthors();
  save();
}
