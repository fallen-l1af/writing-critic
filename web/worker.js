// Python (Pyodide) и сеть — в отдельном потоке: страница не замирает, а фоновая вкладка не тормозит разбор.
// Задача в web/bridge.py доходит до запроса к модели и отдаёт его сюда; ответ возвращается, и она идёт дальше.

let bridge;
const ready = boot();

// Сколько скачано из BYTES (их считает web/build.py): только тяжёлые файлы, мелочь на полоску не влияет.
const BYTES = __BYTES__, HEAVY = /(\.wasm|stdlib\.zip|code\.zip\?.*)$/;

function counting(download) {
  let got = 0;
  return async (...args) => {
    const r = await download(...args);
    if (!r.ok || !r.body || !HEAVY.test(r.url)) return r;
    const count = new TransformStream({ transform(part, out) {
      got += part.length;
      postMessage({ loaded: got, total: BYTES });
      out.enqueue(part);
    } });
    return new Response(r.body.pipeThrough(count), { status: r.status, headers: r.headers });
  };
}

async function boot() {
  const download = self.fetch;
  self.fetch = counting(download.bind(self));
  const { loadPyodide } = await import("./__PYODIDE__/pyodide.mjs");
  const [py, code] = await Promise.all([
    loadPyodide({ indexURL: new URL("./__PYODIDE__/", import.meta.url).href }),
    fetch("code.zip?v=__VERSION__").then((r) => {
      if (!r.ok) throw new Error("код разбора не загрузился");
      return r.arrayBuffer();
    }),
  ]);
  self.fetch = download;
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
    const state = res.ask.map(() => "жду ответа");
    const show = () => {
      const now = state.length > 1 ? state.map((s, i) => `запрос ${i + 1}: ${s}`).join(", ") : state[0];
      postMessage({ id, progress: [res.progress, now].filter(Boolean).join(" · ") });
    };
    show();
    answers = Object.fromEntries(await Promise.all(res.ask.map(async (q, i) =>
      [q.id, await ask(q, (s) => { state[i] = s; show(); }).then((a) => {
        if (a.data) postMessage({ id, got: { [q.id]: a } });          // пригодится, если страницу закроют
        return a;
      })])));
  }
}

const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

const size = (messages) => messages.reduce((n, m) => n + m.content.length, 0);      // как size в critic/provider.py

// «Ответь по своим раздумьям», как finishing в critic/provider.py: длиннее предела сервиса — без рассказа и без повторов в конце раздумий.
function closing(question, thoughts, { words, must, most, spare, spareWords }) {
  const ask = (messages, notes, say) => [...messages, { role: "assistant", content: notes }, { role: "user", content: say }];
  const full = ask(question.messages, thoughts, words);
  if (!most || size(full) <= most) return full;
  const notes = thoughts.slice(0, Math.max(0, most - size(spare) - spareWords.length));
  return decided(must, notes) ? ask(spare, notes, spareWords) : null;
}

// tell: что сейчас с этим запросом — видно в строке ожидания.
async function ask({ url, headers, body: question, timeout, retries, finish: words, must, longer, most, spare, spareWords }, tell) {
  const waits = retries ? [10, 20, 30, 30, 60, 60, 60] : [];     // как BUSY_WAITS в critic/provider.py
  const finishWaits = retries ? [20, 40] : [];                    // как FINISH_WAITS
  const same = url + JSON.stringify(question);
  let body = cured.get(same) || question, heat = body.temperature, circles = 0, finish = null, lucky = false, notes = null;
  for (let attempt = 0; ; attempt++) {
    const res = await post(url, headers, body, timeout, tell);
    const pauses = body === finish && heat !== undefined ? finishWaits : waits;
    if (/^HTTP 429/.test(res.error) && !res.error.includes("insufficient_quota")) {
      if (pauses.length) {
        tell(`сервис просит подождать, повторю через ${pauses[0]} с`);
        await pause(1000 * pauses.shift());
        attempt--;
        continue;
      }
      res.again = false;
    }
    if (res.cut && must.length && body !== finish)               // голосу и облачку хватит и того, что есть
      Object.assign(res, { data: null, error: "ответ модели оборвался: не хватило длины", again: true });
    else res.cut = false;
    if (body === finish && (res.data ? !complete(res.data) : /^HTTP 4(00|29)/.test(res.error)))     // не умеет отвечать без раздумий или не принял их
      Object.assign(res, { data: null, error: "модель ходит по кругу в раздумьях", again: true, circle: true });
    if ((res.circle || res.cut || res.broken && must.length) && !finish && res.thoughts && decided(must, res.thoughts)
        && (notes = closing(question, res.thoughts, { words, must, most, spare, spareWords }))) {
      tell(res.circle ? "модель пошла по кругу, прошу ответить по её раздумьям"
        : res.cut ? "ответ оборвался, прошу дописать его по готовым раздумьям"
        : "связь оборвалась, прошу ответить по готовым раздумьям");
      lucky = !res.circle;                            // после обрыва это случай, а не лекарство от круга: не запоминаем
      body = finish = { ...question, reasoning_effort: "none", messages: notes };
      await pause(1500);
      attempt--;
      continue;
    }
    if (res.cut && question.max_tokens < longer) {                // у Claude предел длины задаём мы
      tell("ответ оборвался, спрашиваю ещё раз с запасом");
      body = question = { ...question, max_tokens: longer };
      await pause(1500);
      attempt--;
      continue;
    }
    if ((res.circle || res.cut) && heat !== undefined && circles < CIRCLE_TRIES) {       // с той же температурой круг повторится
      tell(`${res.cut ? "ответ оборвался" : "модель пошла по кругу"}, спрашиваю ещё раз${++circles > 1 ? ` (${circles})` : ""}`);
      heat = +(heat + CIRCLE_STEP).toFixed(2);
      body = { ...question, temperature: heat };
      await pause(1500);
      attempt--;
      continue;
    }
    if (!res.again || attempt >= retries) {
      if (res.data && body !== question && !lucky) cured.set(same, body);
      tell(res.error ? "нет ответа" : "готово");
      return res.error ? { error: res.error } : { data: res.data };
    }
    tell(res.quiet ? "сервис замолчал, спрашиваю ещё раз" : "сбой у сервиса, спрашиваю ещё раз");
    await pause(1500 * (attempt + 1));
  }
}

// Все ли оси меню названы в раздумьях; «Inciting Incident» — тоже имя оси inciting_incident.
function decided(axes, thoughts) {
  const letters = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  const seen = letters(thoughts);
  return axes.every((axis) => seen.includes(letters(axis)));
}

function complete(data) {
  const { message, finish_reason } = data.choices[0];
  return !!message.content?.trim() && finish_reason !== "length";
}

// Ответ просим потоком: он идёт минутами, а браузеры обрывают запрос, по которому долго нет ни байта.
// Поэтому timeout здесь — предел молчания, а не всего ответа. Пустые «я ещё тут» от сервиса молчание не прерывают.
// Модель, которая уже присылала раздумья, долго молчать не должна; остальным даём больше.
const QUIET = 300, QUIET_THINKER = 120, thinkers = new Set();
// Раздумья пошли по кругу, если их конец уже встречался в них слово в слово несколько раз (D-230). К этому времени
// модель обычно всё решила, поэтому сначала просим её ответить по раздумьям до круга, не думая заново (D-237). Не вышло —
// спрашиваем с начала, грея понемногу: чем ближе к нулю, тем меньше прогоны расходятся (D-234).
// Удавшийся запрос помним: следующие прогоны на том же вопросе начинают с него.
const CIRCLE_TAIL = 200, CIRCLE_TIMES = 4, CIRCLE_STEP = 0.1, CIRCLE_TRIES = 5, cured = new Map();

async function post(url, headers, body, timeout, tell) {
  const abort = new AbortController();
  const who = `${url} ${body.model}`;
  let timer, limit;
  const alive = (thinks) => {
    if (thinks) thinkers.add(who);
    limit = Math.min(timeout, thinkers.has(who) ? QUIET_THINKER : QUIET);
    clearTimeout(timer);
    timer = setTimeout(() => abort.abort(), limit * 1000);
  };
  alive();
  if (headers["x-api-key"]) headers = { ...headers, "anthropic-dangerous-direct-browser-access": "true" };  // так Anthropic пускает страницы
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
    return await collect(r.body, alive, tell);
  } catch (e) {
    const quiet = abort.signal.aborted;
    return { error: quiet ? `модель не отвечает ${limit} с` : `нет связи с ${new URL(url).host} (${e.message})`, again: true, quiet };
  } finally {
    clearTimeout(timer);
  }
}

// Собрать поток в тот же ответ, что приходит без потока: его и ждёт critic/provider.py.
// У OpenAI-совместимых сервисов кусок текста лежит в choices, у Anthropic — в событиях с полем type.
async function collect(stream, alive, tell) {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "", content = "", thoughts = "", checked = 0, note = "", finish = null, ended = false, claude = false;
  for (;;) {
    const { done, value } = await reader.read().catch((e) => {
      if (e.name === "AbortError") throw e;
      return { done: true };                          // обрыв связи — просто конец: ответ без завершения считается оборванным
    });
    const lines = (rest + (value || "")).split(/\r?\n/);
    rest = done ? "" : lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const text = line.slice(5).trim();
      if (text === "[DONE]") { ended = true; continue; }
      let d;
      try { d = JSON.parse(text); } catch { continue; }
      const delta = d.type ? d.delta : d.choices?.[0]?.delta;
      const thought = delta?.thinking || delta?.reasoning_content || delta?.reasoning || "";
      const thinks = !!thought || d.content_block?.type === "thinking";
      alive(thinks);
      thoughts += thought;
      note = thoughts ? `размышляет, ${thoughts.length} зн.` : thinks ? "размышляет" : note || "сервис на связи";
      if (d.error) return { error: `Сбой запроса: ${d.error.message || JSON.stringify(d.error).slice(0, 400)}`, again: true };
      if (d.type) {
        claude = true;
        content += d.delta?.type === "text_delta" ? d.delta.text : "";
        finish = d.delta?.stop_reason || finish;
        ended ||= d.type === "message_stop";
        continue;
      }
      const choice = d.choices?.[0];
      content += choice?.delta?.content || "";
      finish = choice?.finish_reason || finish;
    }
    if (!content && thoughts.length - checked > 1000) {
      checked = thoughts.length;
      const tail = thoughts.slice(-CIRCLE_TAIL);
      if (thoughts.split(tail).length > CIRCLE_TIMES) {
        await reader.cancel();
        return { error: "модель ходит по кругу в раздумьях", again: true, circle: true,
          thoughts: claude ? "" : thoughts.slice(0, thoughts.indexOf(tail) + CIRCLE_TAIL) };
      }
    }
    if (note) tell(content ? `пишет ответ, ${content.length} зн.` : note);
    if (done) break;
  }
  if (!ended && !finish)
    return { error: "Сбой запроса: связь оборвалась посреди ответа", again: true, broken: true, thoughts: claude ? "" : thoughts };
  const cut = finish === "length" || finish === "max_tokens";
  if (claude) return { cut, thoughts: "", data: { content: [{ type: "text", text: content }], stop_reason: finish } };
  return { cut, thoughts, data: { choices: [{ message: { role: "assistant", content }, finish_reason: finish }] } };
}
