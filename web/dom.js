// Мелочи для разметки, общие для всех частей страницы.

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

// Кнопка с белой мусоркой.
export function trash(label, onclick) {
  const b = button("", onclick, "trash");
  b.title = "Удалить";
  b.setAttribute("aria-label", label);
  b.append($("#trash-icon").content.cloneNode(true));
  return b;
}
