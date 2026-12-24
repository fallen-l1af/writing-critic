// Мелочи для разметки, общие для всех частей страницы.

export const $ = (sel, root = document) => root.querySelector(sel);

export function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids);
  return e;
}

// Подсказки говорят с посетителем, как он выбрал: [ты|вы] или [мужской|женский|пол не указан|вы] (critic/address.py).
let user = {};
export const you = (text) => text.replace(/\[([^[\]|]*(?:\|[^[\]|]*){1,3})\]/g, (all, list) => {
  const v = list.split("|");
  if (v.length === 2) return v[+!!user.formal];
  return v.length === 4 ? v[user.formal ? 3 : { m: 0, f: 1 }[user.gender] ?? 2] : all;
});

// Сменили имя, пол или «ты» на «вы»: переписать подписи с data-you и data-you-hint (подсказка внутри поля).
export function address(who) {
  user = who;
  for (const e of document.querySelectorAll("[data-you]")) e.textContent = you(e.dataset.you);
  for (const e of document.querySelectorAll("[data-you-hint]")) e.placeholder = you(e.dataset.youHint);
}

// Ссылка внутри фразы: в отличие от кнопки, переносится по словам вместе с текстом.
export function link(label, onclick) {
  const a = el("a", "ref", label);
  a.href = "#";
  a.onclick = (e) => {
    e.preventDefault();
    onclick();
  };
  return a;
}

export function button(label, onclick, cls) {
  const b = el("button", cls, label);
  b.type = "button";
  b.onclick = onclick;
  return b;
}

// Кнопка с белой мусоркой.
export function trash(label, onclick) {
  const b = button("", onclick, "trash");
  b.title = "Удалить";
  b.setAttribute("aria-label", label);
  b.append($("#trash-icon").content.cloneNode(true));
  return b;
}
