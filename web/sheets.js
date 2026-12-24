// Лица персонажа (D-248): одна картинка со всеми выражениями лица, раскладка — как у ui/sheets_template.png.
// Верхний ряд — открытые глаза, нижний — закрытые, для моргания. Свои листы хранит только этот браузер (store.js).

import { $, button, el, trash, you } from "./dom.js?v=__VERSION__";
import * as store from "./store.js?v=__VERSION__";

const FACES = __FACES__, SHEET = __SHEET__;           // SHEET: {size: [ширина, высота], fields: {эмоция: [поле, поле моргания]}}
const TEMPLATE = "sheets/template.png?v=__VERSION__", USUAL = "внимательна";
const OWN = { id: "", name: "Поли", src: "sheets/poli.png?v=__VERSION__" };
const dialog = $("#sheet"), urls = [];
let own = [], mine = null, host;                      // mine — {эмоция: [адрес, адрес моргания]} своего листа

export const faceUrl = (mood, blink) => {
  const m = mood in FACES ? mood : USUAL;
  return mine ? mine[m][+!!blink] : `faces/${FACES[m]}${blink ? "b" : ""}.svg?v=__VERSION__`;
};

const say = (...parts) => $(".say", dialog).replaceChildren(...parts.map((p) => (typeof p === "string" ? you(p) : p)));

// ------------------------------------------------------------ разрезать лист на лица
function piece(img, [x, y, w, h], outW = w, outH = h) {
  const k = img.width / SHEET.size[0], c = el("canvas");
  Object.assign(c, { width: outW, height: outH });
  const ctx = c.getContext("2d", { willReadFrequently: outW < w });
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, x * k, y * k, w * k, h * k, 0, 0, outW, outH);
  return c;
}

const picture = (blob) => createImageBitmap(blob).catch(() => { throw new Error("это не картинка или файл повреждён"); });

// Поле не заполнено, если оно одного цвета или в нём осталась надпись шаблона.
function isEmpty(img, sample, field) {
  const [a, b] = [img, sample].map((i) => piece(i, field, 54, 45).getContext("2d").getImageData(0, 0, 54, 45).data);
  let differs = 0, varied = false;
  for (let i = 0; i < a.length; i++) {
    if (i % 4 === 3) continue;                       // прозрачность
    differs += Math.abs(a[i] - b[i]);
    varied ||= Math.abs(a[i] - a[i % 4]) > 12;
  }
  return !varied || differs / (a.length * 0.75) < 1.5;
}

async function cut(blob) {
  const img = await picture(blob), [w, h] = SHEET.size;
  if (img.width < w / 4 || Math.abs(img.height * w / img.width / h - 1) > 0.01)
    throw new Error(`размер картинки ${img.width} × ${img.height}, а у шаблона ${w} × ${h}. [Сохрани|Сохраните] лист целиком, не обрезая`);
  const sample = await picture(await (await fetch(TEMPLATE)).blob()), drawn = {}, blank = [];
  for (const [mood, fields] of Object.entries(SHEET.fields)) {
    drawn[mood] = fields.map((f) => !isEmpty(img, sample, f));
    if (!drawn[mood][0]) blank.push(mood);
  }
  const spare = drawn[USUAL][0] ? USUAL : Object.keys(drawn).find((m) => drawn[m][0]);
  if (!spare) throw new Error("на листе нет ни одного лица: [вставь|вставьте] картинки в верхний ряд полей");
  const faces = {};
  for (const mood in SHEET.fields) {
    const from = drawn[mood][0] ? mood : spare;
    const url = (row) => new Promise((ok) => piece(img, SHEET.fields[from][row]).toBlob((b) => ok(URL.createObjectURL(b))));
    const open = await url(0);
    faces[mood] = [open, drawn[from][1] ? await url(1) : open];
  }
  return { faces, note: blank.length ? `Пустые поля: ${blank.join(", ")}. Вместо них будет «${spare}».` : "" };
}

function wear(faces) {
  const old = mine;
  mine = faces;
  host.changed();
  if (old) setTimeout(() => new Set(Object.values(old).flat()).forEach((u) => URL.revokeObjectURL(u)), 1000);
}

async function choose(id) {
  const sheet = own.find((s) => s.id === id);
  if (!sheet) wear(null);
  else wear((await cut(sheet.file)).faces);
  host.save(sheet ? id : "");
}

// ------------------------------------------------------------ меню
function card({ id, name, src, file }) {
  const pick = el("input"), img = el("img"), get = el("a", "button", "Скачать"), row = el("div", "row");
  const url = src || URL.createObjectURL(file);
  if (file) urls.push(url);
  Object.assign(pick, { type: "radio", name: "sheet", checked: id === host.chosen() });
  pick.onchange = () => choose(id).then(() => say(), (e) => say(`Не удалось открыть лист: ${e.message}.`)).then(draw);
  Object.assign(img, { src: url, alt: "", loading: "lazy" });
  Object.assign(get, { href: url, download: /\.\w+$/.test(name) ? name : `${name}.png` });
  row.append(el("label", "use", pick, name.replace(/\.\w+$/, "")), get);
  if (file) row.append(trash(`Удалить лист «${name}»`, () => drop(id)));
  return el("section", "", row, img);
}

function draw() {
  urls.splice(0).forEach((u) => URL.revokeObjectURL(u));
  $(".sheets", dialog).replaceChildren(...[OWN, ...own].map(card));
}

async function drop(id) {
  const sheet = own.find((s) => s.id === id), worn = id === host.chosen();
  await store.removeSheet(id);
  own = own.filter((s) => s !== sheet);
  if (worn) await choose("");
  draw();
  say(`Лист «${sheet.name}» удалён. `, button("Вернуть", async () => {
    await store.putSheet(sheet);
    own = await store.sheets();
    if (worn) await choose(id);
    draw();
    say();
  }));
}

$("#load-sheet").onclick = () => $("#sheet-file").click();
$("#sheet-file").onchange = async ({ target }) => {
  const file = target.files[0];
  if (!file) return;
  say("Смотрю лист…");
  try {
    const { faces, note } = await cut(file), sheet = { id: String(Date.now()), name: file.name, time: Date.now(), file };
    const kept = await store.putSheet(sheet).then(() => true, () => false);
    own = [...own, sheet];
    wear(faces);
    host.save(sheet.id);
    draw();
    say(["Лист загружен, лицо уже новое.", note, kept ? "" : "Браузер не дал его сохранить: после закрытия страницы [загрузи|загрузите] снова."].filter(Boolean).join(" "));
  } catch (e) {
    say(`Не получилось: ${e.message}.`);
  }
  target.value = "";
};

$("#open-sheet").onclick = () => {
  say();
  draw();
  dialog.showModal();
};
$(".main", dialog).onclick = () => dialog.close();

// hooks: chosen() — id листа из настроек, save(id), changed() — перерисовать лица.
export async function start(hooks) {
  host = hooks;
  $("#get-template").href = TEMPLATE;
  own = await store.sheets().catch(() => []);
  if (host.chosen()) await choose(host.chosen()).catch(() => {});       // лист не открылся — остаётся обычное лицо
}
