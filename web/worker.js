// Python (Pyodide) и сеть — в отдельном потоке: страница не замирает, а фоновая вкладка не тормозит разбор.
// Задача в web/bridge.py доходит до запроса к модели и отдаёт его сюда; ответ возвращается, и она идёт дальше.

let bridge;
const ready = boot();

async function boot() {
  const { loadPyodide } = await import("./__PYODIDE__/pyodide.mjs");
  const [py, code] = await Promise.all([
    loadPyodide({ indexURL: new URL("./__PYODIDE__/", import.meta.url).href }),
    fetch("code.zip?v=__VERSION__").then((r) => {
      if (!r.ok) throw new Error("код разбора не загрузился");
      return r.arrayBuffer();
    }),
  ]);
  py.FS.mkdirTree("/app");
  py.unpackArchive(code, "zip", { extractDir: "/app" });
  py.runPython("import sys; sys.path.insert(0, '/app')");
  bridge = py.pyimport("bridge");
}

const call = (name, args = {}) => JSON.parse(bridge.call(name, JSON.stringify(args)));

onmessage = async ({ data: { id, op, name, args } }) => {
  try {
    await ready;
    const result = op === "call" ? call(name, args)
      : await run(op === "retry" ? args.job : call(name, args).job, id, op === "retry");
    postMessage({ id, result });
  } catch (e) {
    postMessage({ id, error: String(e.message || e) });
  }
};

async function run(job, id, again) {
  if (again) call("retry", { job });
  let answers = null;
  for (;;) {
    const res = call("step", { job, answers });
    if (!res.ask) return { job, ...res };
    if (res.progress) postMessage({ id, progress: res.progress });
    answers = Object.fromEntries(await Promise.all(res.ask.map(async (q) => [q.id, await ask(q)])));
  }
}

const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

async function ask({ url, headers, body, timeout, retries }) {
  for (let attempt = 0; ; attempt++) {
    const res = await post(url, headers, body, timeout);
    if (!res.again || attempt >= retries) return res.error ? { error: res.error } : { data: res.data };
    await pause(1500 * (attempt + 1));
  }
}

// Ответ просим потоком: он идёт минутами, а браузеры обрывают запрос, по которому долго нет ни байта.
async function post(url, headers, body, timeout) {
  const abort = new AbortController();
  let timer;
  const alive = () => { clearTimeout(timer); timer = setTimeout(() => abort.abort(), timeout * 1000); };
  alive();
  try {
    const r = await fetch(url, {
      method: "POST", headers, body: JSON.stringify({ ...body, stream: true }), signal: abort.signal,
      credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store",
    });
    if (!r.ok) {
      const again = [429, 500, 502, 503, 504].includes(r.status);
      return { error: `HTTP ${r.status}: ${(await r.text()).slice(0, 400)}`, again };
    }
    if (!(r.headers.get("content-type") || "").includes("event-stream")) return { data: await r.json() };
    return await collect(r.body, alive);
  } catch (e) {
    return { error: abort.signal.aborted ? `модель не отвечает ${timeout} с` : `нет связи с ${new URL(url).host} (${e.message})`, again: true };
  } finally {
    clearTimeout(timer);
  }
}

// Собрать поток в тот же ответ, что приходит без потока: его и ждёт critic/provider.py.
async function collect(stream, alive) {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "", content = "", finish = null, ended = false;
  for (;;) {
    const { done, value } = await reader.read();
    alive();
    const lines = (rest + (value || "")).split(/\r?\n/);
    rest = done ? "" : lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const text = line.slice(5).trim();
      if (text === "[DONE]") { ended = true; continue; }
      let d;
      try { d = JSON.parse(text); } catch { continue; }
      if (d.error) return { error: `Сбой запроса: ${d.error.message || JSON.stringify(d.error).slice(0, 400)}`, again: true };
      const choice = d.choices?.[0];
      content += choice?.delta?.content || "";
      finish = choice?.finish_reason || finish;
    }
    if (done) break;
  }
  if (!ended && !finish) return { error: "Сбой запроса: связь оборвалась посреди ответа", again: true };
  return { data: { choices: [{ message: { role: "assistant", content }, finish_reason: finish }] } };
}
