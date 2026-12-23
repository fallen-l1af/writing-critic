// Мелочи для разметки, общие для app.js и settings.js.

export const $ = (sel, root = document) => root.querySelector(sel);

export function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids);
  return e;
}

export function button(label, onclick, cls) {
  const b = el("button", cls, label);
  b.type = "button";
  b.onclick = onclick;
  return b;
}
