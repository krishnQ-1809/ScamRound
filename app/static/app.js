// วาดหน้าจอจากสถานะ และคุยกับเซิร์ฟเวอร์
import { initial, reduce, turnsUsed, MAX_LENGTH, MAX_TURNS } from "./state.js";

const screen = document.getElementById("screen");
const notice = document.getElementById("notice");
const live = document.getElementById("live");
const APPS = [
  ["phone", "โทรศัพท์"], ["messages", "ข้อความ"], ["bank", "ธนาคาร"],
  ["case", "แจ้งความ"], ["search", "ค้นหา"], ["card", "บัตรของฉัน"],
];
let state = null;

// ใส่ข้อความด้วย textContent เท่านั้น สิ่งที่ผู้เล่นพิมพ์จึงไม่กลายเป็น HTML
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "on") node.addEventListener(value[0], value[1]);
    else if (key === "label") node.setAttribute("aria-label", value);
    else node[key] = value;
  }
  node.append(...children.filter((child) => child !== null));
  return node;
}

const button = (text, onClick, className = "") =>
  el("button", { type: "button", class: className, on: ["click", onClick] }, text);

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `icons.svg#${name}`);
  svg.append(use);
  return svg;
}

const baht = (amount) => `${amount.toLocaleString("th-TH")} บาท`;
const group = (digits, sizes) => {
  let start = 0;
  return sizes.map((size) => digits.slice(start, (start += size))).join("-");
};

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(20000),
  });
  if (!response.ok) throw new Error(`${path} ${response.status}`);
  return response.json();
}

function dispatch(action) {
  const before = state;
  state = reduce(state, action);
  if (state !== before && action.type !== "draft") render();
}

async function send() {
  const before = state;
  dispatch({ type: "send" });
  if (state === before) return;
  const { callIndex, game } = state;
  try {
    const reply = await post("/api/chat", {
      game_id: game.game_id,
      call_index: callIndex,
      messages: state.records[callIndex].messages,
    });
    if (state.game !== game) return;
    dispatch({ type: "replied", callIndex, reply });
    live.textContent = reply.text;
  } catch {
    if (state.game === game) dispatch({ type: "failed", callIndex });
  }
}

async function loadSummary() {
  try {
    const { game, records } = state;
    const summary = await post("/api/summary", { game_id: game.game_id, records });
    dispatch({ type: "summarized", summary });
  } catch {
    dispatch({ type: "summaryFailed" });
  }
}

function decide(verdict) {
  dispatch({ type: "verdict", verdict });
  if (state.phase === "summary") loadSummary();
}

const open = (name) => dispatch({ type: "open", screen: name });

function page(title, ...children) {
  return [
    el("header", { class: "bar" },
      el("button", { type: "button", label: "กลับหน้าหลัก", on: ["click", () => open("home")] }, icon("back")),
      el("h2", {}, title)),
    el("div", { class: "body" }, ...children),
  ];
}

const pair = (label, value) =>
  el("li", { class: "pair" }, el("span", { class: "soft" }, label), el("span", {}, value));

const VIEWS = {
  home() {
    const { phone, calls } = state.game;
    const ringing = state.phase === "ringing";
    return [
      el("div", { class: "home" },
        el("p", { class: "clock" }, "16:12"),
        el("p", {}, phone.story),
        ringing
          ? el("div", { class: "incoming" },
              el("div", {}, el("p", { class: "soft" }, `สายเข้า ${state.callIndex + 1} จาก ${calls.length}`),
                el("strong", {}, calls[state.callIndex].caller)),
              button("รับสาย", () => dispatch({ type: "answer" }), "primary"))
          : null,
        el("div", { class: "apps" }, ...APPS.map(([name, label]) =>
          el("button", { type: "button", on: ["click", () => open(name)] },
            el("span", { class: `tile t-${name}` }, icon(name),
              name === "messages" && state.unread ? el("span", { class: "count" }, String(state.unread)) : null),
            label)))),
    ];
  },

  phone() {
    const { caller } = state.game.calls[state.callIndex];
    if (state.phase === "ringing") {
      return page("โทรศัพท์", el("p", {}, `สายเข้าจาก ${caller}`),
        button("รับสาย", () => dispatch({ type: "answer" }), "primary"));
    }
    const { messages } = state.records[state.callIndex];
    const log = el("div", { class: "log", tabIndex: 0, label: "บทสนทนา" },
      ...messages.map(({ role, text }) => el("p", { class: role }, text)),
      state.pending ? el("p", { class: "officer soft" }, "กำลังพูด...") : null);
    const [bar] = page(caller);
    return [bar, log, state.phase === "talking" ? speakBox() : verdictBox()];
  },

  messages() {
    return page("ข้อความ", el("ul", { class: "list" }, ...state.inbox.map(({ sender, text }) =>
      el("li", {}, el("strong", {}, sender), el("p", {}, text)))));
  },

  bank() {
    const { balance, transactions, card } = state.game.phone;
    return page("ธนาคารสมมติ",
      el("div", {}, el("p", { class: "soft" }, `บัญชี ${group(card.bank_account, [3, 1, 5, 1])}`),
        el("p", { class: "big" }, baht(balance))),
      el("ul", { class: "list" }, ...transactions.map(({ label, amount }) =>
        el("li", { class: "pair" }, el("span", {}, label), el("span", {}, baht(amount))))));
  },

  case() {
    const { number, title, status } = state.game.phone.case;
    return page("แจ้งความออนไลน์", el("ul", { class: "list" },
      pair("เลขรับแจ้ง", number), pair("เรื่อง", title), pair("สถานะ", status),
      pair("สถานี", state.game.phone.station.name)));
  },

  search() {
    const { name, phone } = state.game.phone.station;
    return page("ค้นหา", el("p", { class: "soft" }, `ผลค้นหา "${name}"`),
      el("ul", { class: "list" }, el("li", {}, el("strong", {}, `${name} เว็บไซต์ทางการ`),
        el("p", {}, `โทร ${phone}`), el("p", { class: "soft" }, "เปิดตลอด 24 ชั่วโมง"))));
  },

  card() {
    const { card } = state.game.phone;
    return page("บัตรของฉัน", el("p", { class: "soft" }, "ข้อมูลสมมติของตัวละคร ใช้แทนข้อมูลจริงของคุณ"),
      el("ul", { class: "list" }, pair("ชื่อ", card.name),
        pair("เลขบัตรประชาชน", group(card.national_id, [1, 4, 5, 2, 1])),
        pair("เลขบัญชี", group(card.bank_account, [3, 1, 5, 1]))));
  },

  summary() {
    const { summary, error } = state;
    if (!summary) {
      return [el("div", { class: "body" }, el("p", {}, error ?? "กำลังเปิดเฉลย..."),
        error ? button("ลองใหม่", loadSummary, "primary") : null)];
    }
    return [el("div", { class: "body" },
      el("h1", {}, `ทายถูก ${summary.correct} จาก ${summary.calls.length} สาย`),
      ...summary.calls.map((call, index) => el("section", { class: "result" },
        el("h2", {}, `${state.game.calls[index].caller} คือตำรวจ${call.kind === "fake" ? "ปลอม" : "จริง"}`),
        ...(call.clues.length
          ? call.clues.map(({ quote, why }) => el("div", {}, el("blockquote", {}, `"${quote}"`), el("p", { class: "soft" }, why)))
          : [el("p", {}, "คุณวางสายก่อนเจอจุดสังเกต การวางสายเร็วเป็นวิธีที่ปลอดภัย")]))),
      summary.leaks_checked ? null : el("p", { class: "soft" }, "รุ่นนี้ยังไม่ได้ตรวจว่าคุณเผลอบอกข้อมูลอะไร"),
      el("p", {}, "ในชีวิตจริง ถึงฟังแล้วคิดว่าเป็นตัวจริง ก็ควรวางสายแล้วโทรกลับเบอร์ทางการที่หาเอง"),
      button("เล่นใหม่", start, "primary"))];
  },
};

function speakBox() {
  const input = el("input", {
    type: "text", id: "say", value: state.draft, maxLength: MAX_LENGTH, autocomplete: "off",
    placeholder: "พิมพ์สิ่งที่จะพูด", label: "สิ่งที่จะพูด", readOnly: state.pending,
    on: ["input", (event) => dispatch({ type: "draft", text: event.target.value })],
  });
  return el("div", { class: "speak" },
    el("div", { class: "row" },
      el("span", { class: "soft" }, `พูดได้อีก ${MAX_TURNS - turnsUsed(state)} ครั้ง`),
      button("วางสาย", () => dispatch({ type: "hangup" }), "danger")),
    state.error ? el("p", { class: "error", role: "alert" }, state.error) : null,
    el("form", { on: ["submit", (event) => { event.preventDefault(); send(); }] },
      input, el("button", { class: "primary" }, "พูด")));
}

function verdictBox() {
  return el("div", { class: "speak" },
    el("p", {}, "วางสายแล้ว คุณคิดว่าคนนี้เป็นใคร"),
    el("p", { class: "soft row" }, "ยังไม่แน่ใจก็กลับไปเปิดแอปอื่นเช็กก่อนได้"),
    el("div", { class: "choices" },
      button("ตำรวจจริง", () => decide("real")), button("ตำรวจปลอม", () => decide("fake"))));
}

function renderNotice() {
  notice.replaceChildren();
  if (state.phase === "summary") return;
  if (state.unread) {
    const { sender, text } = state.inbox[0];
    notice.append(button(`${sender}: ${text}`, () => open("messages")));
  }
  if (state.screen === "phone") return;
  if (state.phase === "talking") notice.append(button("กำลังคุยสาย แตะเพื่อกลับ", () => open("phone"), "oncall"));
  if (state.phase === "ended") notice.append(button("วางสายแล้ว แตะเพื่อตัดสิน", () => open("phone"), "oncall"));
}

function render() {
  renderNotice();
  screen.replaceChildren(...VIEWS[state.screen]());
  const log = screen.querySelector(".log");
  if (log) log.scrollTop = log.scrollHeight;
  document.getElementById("say")?.focus({ preventScroll: true });
}

async function start() {
  notice.replaceChildren();
  screen.replaceChildren(el("div", { class: "body" }, el("p", {}, "กำลังเตรียมเกม...")));
  try {
    state = initial(await post("/api/game", {}));
    render();
  } catch {
    screen.replaceChildren(el("div", { class: "body" }, el("p", {}, "เปิดเกมไม่ได้"), button("ลองใหม่", start, "primary")));
  }
}

function intro() {
  screen.replaceChildren(el("div", { class: "body" },
    el("h1", {}, "ถ้ามีคนโทรมาบอกว่าเป็นตำรวจ คุณจะรู้ได้ยังไงว่าจริง"),
    el("p", {}, "คุณกำลังจะได้มือถือของคนที่เพิ่งถูกโกงและแจ้งความไว้ รับสาย คุย เปิดแอปเช็ก แล้วตัดสินว่าปลายสายเป็นตำรวจจริงหรือปลอม"),
    el("p", {}, "ห้ามพิมพ์ข้อมูลจริงของตัวเอง ใช้ข้อมูลสมมติในแอปบัตรของฉันเท่านั้น"),
    button("เริ่มเล่น", start, "primary")));
}

intro();
