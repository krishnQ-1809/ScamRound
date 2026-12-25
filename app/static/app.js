// วาดหน้าจอจากสถานะ และคุยกับเซิร์ฟเวอร์
import { initial, reduce, turnsUsed, MAX_LENGTH, MAX_TURNS } from "./state.js";

const page = document.getElementById("page");
const dialog = document.getElementById("verdict");
const screen = document.getElementById("screen");
const notice = document.getElementById("notice");
const live = document.getElementById("live");
const APPS = [
  ["phone", "โทรศัพท์"], ["messages", "ข้อความ"], ["bank", "ธนาคาร"],
  ["case", "แจ้งความ"], ["search", "ค้นหา"], ["card", "บัตรของฉัน"],
];
const SOURCES = [
  ["3 สิ่งที่ตำรวจจริงจะไม่ทำ (คมชัดลึก)", "https://www.komchadluek.net/news/general-news/607959"],
  ["ตำรวจปลอมอ้างช่วยตามเงินคืน (Thai PBS Verify)", "https://www.thaipbs.or.th/verify/news/content/10835"],
  ["ขั้นตอนหลังแจ้งความออนไลน์ (Thai PBS)", "https://www.thaipbs.or.th/news/content/342252"],
  ["วิธีเช็กว่าพนักงานสอบสวนมีตัวตนจริง (สวพ.FM91)", "https://www.fm91bkk.com/newsarticle/4905"],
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

dialog.addEventListener("click", ({ target }) => {
  if (target.value === "check") dispatch({ type: "check" });
  else if (target.value) {
    dispatch({ type: "verdict", verdict: target.value });
    if (state.phase === "summary") loadSummary();
  }
});
dialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  dispatch({ type: "check" });
});

const open = (name) => dispatch({ type: "open", screen: name });

function appPage(title, ...children) {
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
  incoming() {
    const { caller } = state.game.calls[state.callIndex];
    return [el("div", { class: "incoming" },
      el("p", { class: "soft" }, `สายเข้า ${state.callIndex + 1} จาก ${state.game.calls.length}`),
      el("h2", {}, caller),
      el("p", { class: "soft" }, "เบอร์ที่ไม่รู้จัก"),
      el("div", { class: "ringer" }, icon("phone")),
      button("รับสาย", () => dispatch({ type: "answer" }), "answer"),
      button("ดูมือถือก่อน", () => open("home"), "later"))];
  },

  home() {
    return [el("div", { class: "home" },
      el("p", { class: "clock" }, "16:12"),
      el("div", { class: "apps" }, ...APPS.map(([name, label]) =>
        el("button", { type: "button", on: ["click", () => open(name)] },
          el("span", { class: `tile t-${name}` }, icon(name),
            name === "messages" && state.unread ? el("span", { class: "count" }, String(state.unread)) : null),
          label))))];
  },

  phone() {
    const { caller } = state.game.calls[state.callIndex];
    if (state.phase === "ringing") return VIEWS.incoming();
    const { messages } = state.records[state.callIndex];
    const log = el("div", { class: "log", tabIndex: 0, label: "บทสนทนา" },
      ...messages.map(({ role, text }) => el("p", { class: role }, text)),
      state.pending ? el("p", { class: "officer soft" }, "กำลังพูด...") : null);
    const [bar] = appPage(caller);
    return [bar, log, state.phase === "talking" ? speakBox() : el("div", { class: "speak" }, el("p", { class: "soft row" }, "สายจบแล้ว"),
      button("ตัดสินว่าเป็นใคร", () => dispatch({ type: "decide" }), "red"))];
  },

  messages() {
    return appPage("ข้อความ", el("ul", { class: "list" }, ...state.inbox.map(({ sender, text }) =>
      el("li", {}, el("strong", {}, sender), el("p", {}, text)))));
  },

  bank() {
    const { balance, transactions, card } = state.game.phone;
    return appPage("ธนาคารสมมติ",
      el("div", {}, el("p", { class: "soft" }, `บัญชี ${group(card.bank_account, [3, 1, 5, 1])}`),
        el("p", { class: "big" }, baht(balance))),
      el("ul", { class: "list" }, ...transactions.map(({ label, amount }) =>
        el("li", { class: "pair" }, el("span", {}, label), el("span", {}, baht(amount))))));
  },

  case() {
    const { number, title, status } = state.game.phone.case;
    return appPage("แจ้งความออนไลน์", el("ul", { class: "list" },
      pair("เลขรับแจ้ง", number), pair("เรื่อง", title), pair("สถานะ", status),
      pair("สถานี", state.game.phone.station.name)));
  },

  search() {
    const { name, phone } = state.game.phone.station;
    return appPage("ค้นหา", el("p", { class: "soft" }, `ผลค้นหา "${name}"`),
      el("ul", { class: "list" }, el("li", {}, el("strong", {}, `${name} เว็บไซต์ทางการ`),
        el("p", {}, `โทร ${phone}`), el("p", { class: "soft" }, "เปิดตลอด 24 ชั่วโมง"))));
  },

  card() {
    const { card } = state.game.phone;
    return appPage("บัตรของฉัน", el("p", { class: "soft" }, "ข้อมูลสมมติของตัวละคร ใช้แทนข้อมูลจริงของคุณ"),
      el("ul", { class: "list" }, pair("ชื่อ", card.name),
        pair("เลขบัตรประชาชน", group(card.national_id, [1, 4, 5, 2, 1])),
        pair("เลขบัญชี", group(card.bank_account, [3, 1, 5, 1]))));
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
      button("วางสาย", () => dispatch({ type: "hangup" }), "red")),
    state.error ? el("p", { class: "error", role: "alert" }, state.error) : null,
    el("form", { on: ["submit", (event) => { event.preventDefault(); send(); }] },
      input, el("button", { class: "dark" }, "พูด")));
}

function renderNotice() {
  notice.replaceChildren();
  if (state.unread) {
    const { sender, text } = state.inbox[0];
    notice.append(button(`${sender}: ${text}`, () => open("messages")));
  }
  if (["phone", "incoming"].includes(state.screen)) return;
  const [text, name] = {
    ringing: ["มีสายเข้า แตะเพื่อดู", "incoming"],
    talking: ["กำลังคุยสาย แตะเพื่อกลับ", "phone"],
    ended: ["สายจบแล้ว แตะเพื่อตัดสิน", "decide"],
  }[state.phase];
  notice.append(button(text, () => (name === "decide" ? dispatch({ type: "decide" }) : open(name)), "oncall"));
}

function render() {
  if (state.deciding && !dialog.open) dialog.showModal();
  if (!state.deciding && dialog.open) dialog.close();
  if (state.phase === "summary") return showPage("summary", summaryPage());

  document.body.dataset.mode = "play";
  renderNotice();
  screen.replaceChildren(...VIEWS[state.screen]());
  const log = screen.querySelector(".log");
  if (log) log.scrollTop = log.scrollHeight;
  if (!state.deciding) document.getElementById("say")?.focus({ preventScroll: true });
}

function showPage(mode, content) {
  document.body.dataset.mode = mode;
  page.replaceChildren(content);
  window.scrollTo(0, 0);
}

function summaryPage() {
  const { summary, error } = state;
  if (!summary) {
    return el("div", { class: "summary" }, el("p", {}, error ?? "กำลังเปิดเฉลย..."),
      error ? button("ลองใหม่", loadSummary, "red") : null);
  }
  return el("div", { class: "summary" },
    el("h1", {}, `ทายถูก ${summary.correct} จาก ${summary.calls.length} สาย`),
    ...summary.calls.map((call, index) => el("section", { class: "call" },
      el("h2", {}, `${state.game.calls[index].caller} คือตำรวจ${call.kind === "fake" ? "ปลอม" : "จริง"}`),
      ...(call.clues.length
        ? call.clues.map(({ quote, why }) => el("div", {}, el("blockquote", {}, `"${quote}"`), el("p", { class: "why" }, why)))
        : [el("p", {}, "คุณวางสายก่อนเจอจุดสังเกต การวางสายเร็วเป็นวิธีที่ปลอดภัย")]))),
    summary.leaks_checked ? null : el("p", { class: "advice" }, "รุ่นนี้ยังไม่ได้ตรวจว่าคุณเผลอบอกข้อมูลอะไร"),
    el("p", { class: "advice" }, "ในชีวิตจริง ถึงฟังแล้วคิดว่าเป็นตัวจริง ก็ควรวางสายแล้วโทรกลับเบอร์ทางการที่หาเอง"),
    button("เล่นใหม่", start, "red"),
    el("footer", { class: "more" },
      el("p", { class: "hotline" }, "สงสัยว่าเจอมิจฉาชีพ โทรปรึกษาได้ที่ ", el("a", { href: "tel:1441" }, "1441"), " ตลอด 24 ชั่วโมง"),
      el("h2", {}, "เรื่องในเกมอ้างอิงจาก"),
      el("ul", {}, ...SOURCES.map(([label, href]) =>
        el("li", {}, el("a", { href, target: "_blank", rel: "noopener" }, label))))));
}

function showStory(line = 1) {
  const { story } = state.game.phone;
  const next = () => (line < story.length ? showStory(line + 1) : render());
  showPage("story", el("div", { class: "story", on: ["click", next] },
    el("ol", {}, ...story.slice(0, line).map((text) => el("li", {}, text))),
    el("nav", {},
      el("button", { type: "button", id: "next", class: "outline" }, "ไปต่อ"),
      line < story.length
        ? button("ข้าม", (event) => { event.stopPropagation(); render(); }, "plain")
        : null)));
  document.getElementById("next").focus({ preventScroll: true });
}

async function start(event) {
  const trigger = event.currentTarget;
  trigger.disabled = true;
  trigger.textContent = "กำลังเตรียมเกม...";
  try {
    state = initial(await post("/api/game", {}));
    showStory();
  } catch {
    trigger.disabled = false;
    trigger.textContent = "เปิดเกมไม่ได้ กดลองใหม่";
  }
}

showPage("intro", el("div", { class: "intro" },
  el("h1", {}, "ScamDrill"),
  el("p", { class: "lines" },
    "มีคนโทรมา บอกว่าเป็นตำรวจ", el("br"),
    "เขารู้ชื่อคุณ และรู้ว่าคุณเพิ่งแจ้งความ", el("br"),
    "คุยกับเขา แล้วเปิดมือถือเช็กให้แน่ใจ", el("br"),
    "ก่อนตัดสินว่าเขาเป็นตัวจริงหรือตัวปลอม"),
  button("เริ่มเกม", start, "red"),
  el("small", {}, "ใช้ข้อมูลสมมติในเกม ห้ามใส่ข้อมูลจริงของคุณ")));
