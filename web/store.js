// Чаты и листы персонажа посетителя (D-248). Лежат в IndexedDB этого браузера: там, в отличие от localStorage,
// хватает места на сотни рассказов, поэтому число чатов не ограничено.
// chats — чаты целиком; titles — их названия и время, чтобы список не читал все рассказы; sheets — листы.

const db = new Promise((ok, fail) => {
  const r = indexedDB.open("writing-critic", 1);
  r.onupgradeneeded = () => { for (const name of ["chats", "titles", "sheets"]) r.result.createObjectStore(name, { keyPath: "id" }); };
  r.onsuccess = () => ok(r.result);
  r.onerror = () => fail(r.error);
});
db.catch(() => {});                                  // хранилище закрыто: узнаем при первом обращении

async function run(names, mode, fn) {
  const t = (await db).transaction(names, mode);
  return new Promise((ok, fail) => {
    const r = fn(...names.map((n) => t.objectStore(n)));
    t.oncomplete = () => ok(r?.result);
    t.onabort = () => fail(t.error);
  });
}

const all = (name) => run([name], "readonly", (s) => s.getAll());

const titleOf = ({ items, draft }) => {
  const said = items.find((m) => m.who === "user")?.text || draft || "";
  return said.trim().split("\n")[0].slice(0, 120) || "Без названия";
};

export const putChat = (chat) => run(["chats", "titles"], "readwrite", (chats, titles) => {
  chats.put(chat);
  titles.put({ id: chat.id, time: chat.time, title: titleOf(chat) });
});
export const getChat = (id) => run(["chats"], "readonly", (s) => s.get(id));
export const removeChat = (id) => run(["chats", "titles"], "readwrite", (...both) => { for (const s of both) s.delete(id); });
export const titles = () => all("titles").then((list) => list.sort((a, b) => b.time - a.time));

export const sheets = () => all("sheets").then((list) => list.sort((a, b) => a.time - b.time));
export const putSheet = (sheet) => run(["sheets"], "readwrite", (s) => s.put(sheet));
export const removeSheet = (id) => run(["sheets"], "readwrite", (s) => s.delete(id));
