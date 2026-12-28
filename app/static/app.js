// วาดหน้าจอจากสถานะ และคุยกับเซิร์ฟเวอร์
import {
  afterCall, amountAsked, canDial, canPay, checks, clock, dialCount, dialMessages, dialedBefore, forgedSms, friendFirst, happened, hasChecked, initial, missed, openBeats, reduce, suggestions, today,
  MAX_LENGTH,
} from "./state.js";
import { glitch } from "./glitch.js";

const page = document.getElementById("page");
const dialog = document.getElementById("verdict");
const after = document.getElementById("after");
const screen = document.getElementById("screen");
const notice = document.getElementById("notice");
const SMS_DELAY = 2500; // ข้อความเข้าหลังเขาพูดจบครู่หนึ่ง
const NOTICE_DELAY = 4000; // คนใกล้ตัวที่ทักมาก่อน ใช้เวลาเห็นเรื่องสักพัก
const live = document.getElementById("live");
const APPS = [
  ["phone", "โทรศัพท์"], ["messages", "ข้อความ"], ["bank", "ธนาคาร"],
  ["case", "แจ้งความ"], ["search", "ค้นหา"], ["card", "บัตรดิจิทัล"],
];
const SOURCES = [
  ["3 สิ่งที่ตำรวจจริงจะไม่ทำ (คมชัดลึก)", "https://www.komchadluek.net/news/general-news/607959"],
  ["ตำรวจปลอมอ้างช่วยตามเงินคืน (Thai PBS Verify)", "https://www.thaipbs.or.th/verify/news/content/10835"],
  ["ขั้นตอนหลังแจ้งความออนไลน์ (Thai PBS)", "https://www.thaipbs.or.th/news/content/342252"],
  ["วิธีเช็กว่าพนักงานสอบสวนมีตัวตนจริง (สวพ.FM91)", "https://www.fm91bkk.com/newsarticle/4905"],
  ["SMS ปลอมแทรกในชื่อธนาคารจริงได้อย่างไร (Cofact)", "https://blog.cofact.org/th/special-report0566/"],
];
let state = null;
const scene = document.querySelector(".scene");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let tear = () => {}; // สั่งให้ภาพฉีกหนึ่งจังหวะ
glitch(scene).then((kick) => { if (kick) tear = kick; }).catch(console.warn);

// เบราว์เซอร์ชอบตัดบรรทัดกลางคำพวกนี้ ใส่ตัวเชื่อมที่มองไม่เห็นกันไว้
const keepWords = (child) => (typeof child === "string"
  ? child.replaceAll("เช็ก", "เช็\u2060ก").replaceAll("สามารถ", "สามา\u2060รถ").replaceAll("รู้ได้", "รู้\u2060ได้") : child);

// ใส่ข้อความด้วย textContent เท่านั้น สิ่งที่ผู้เล่นพิมพ์จึงไม่กลายเป็น HTML
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "on") node.addEventListener(value[0], value[1]);
    else if (key === "label") node.setAttribute("aria-label", value);
    else node[key] = value;
  }
  node.append(...children.filter((child) => child !== null).map(keepWords));
  return node;
}

const button = (text, onClick, className = "") =>
  el("button", { type: "button", class: className, on: ["click", onClick] }, text);

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `icons.svg?v=5#${name}`);
  svg.append(use);
  return svg;
}

function portrait(id) {
  const svg = icon("");
  svg.firstChild.setAttribute("href", `faces.svg#${id}`);
  return svg;
}

const money = (amount) => amount.toLocaleString("th-TH", { minimumFractionDigits: 2 });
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
  if (state !== before && !action.type.toLowerCase().endsWith("draft")) render(action.type);
  const first = state !== before && friendFirst(state);
  if (first) chatWith(first.name, first.id, NOTICE_DELAY);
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
    if (reply.sms.length) setTimeout(() => state.game === game && state.phase !== "summary" && dispatch({ type: "sms", sms: reply.sms }), SMS_DELAY);
  } catch {
    if (state.game === game) dispatch({ type: "failed", callIndex });
  }
}

// ขอคำพูดจากคนรับสาย บทสนทนาว่างคือเพิ่งโทรติด
async function askDesk() {
  const { game, callIndex, dial: { number } } = state;
  const count = dialCount(state);
  try {
    const reply = await post("/api/dial", { game_id: game.game_id, call_index: callIndex, number, messages: dialMessages(state), before: dialedBefore(state) });
    if (state.game !== game) return;
    dispatch({ type: "dialReplied", callIndex, count, reply });
    live.textContent = reply.text;
  } catch {
    if (state.game === game) dispatch({ type: "dialFailed", callIndex, count });
  }
}

function dial(number) {
  dispatch({ type: "dial", number });
  if (state.dial?.number === number) askDesk();
}

function sayToDesk() {
  const before = state;
  dispatch({ type: "dialSend" });
  if (state !== before) askDesk();
}

// ปุ่มโทรในแอป ต้องรับสายก่อน ไม่งั้นยังไม่รู้ว่าจะเช็กชื่อใคร
function dialButton(number) {
  const ready = canDial(state);
  return el("button", { type: "button", class: "act", disabled: !ready, on: ["click", () => dial(number)] },
    icon("phone"), el("span", {}, `โทร ${number}`,
      ready && state.phase !== "talking" ? null : el("small", {}, ready ? "พักสายที่คุยอยู่ไว้ก่อน" : "รับสายก่อน แล้วค่อยโทรเช็ก")));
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
  }
});
after.addEventListener("click", ({ target }) => {
  if (target.value === "go") {
    dispatch({ type: "settle", next: [...after.querySelectorAll("[aria-pressed=true]")].map(({ value }) => value) });
    if (state.phase === "summary") loadSummary();
  } else if (target.value) target.setAttribute("aria-pressed", String(target.getAttribute("aria-pressed") !== "true"));
});
after.addEventListener("cancel", (event) => event.preventDefault()); // ตัดสินไปแล้ว ย้อนไม่ได้
dialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  dispatch({ type: "check" });
});

// คนใกล้ตัวตอบทีละข้อความ ข้อความยาวพิมพ์นานกว่า
function chatWith(name, id, wait = 0) {
  const { game } = state;
  const before = state;
  dispatch({ type: "ask", name, id });
  if (state === before) return;
  const { reply } = game.phone.friends[name].beats.find((beat) => beat.id === id);
  const next = (index, delay) => setTimeout(() => {
    if (state.game !== game || state.phase === "summary") return;
    const last = index === reply.length - 1;
    dispatch({ type: "sms", sms: [{ sender: name, text: reply[index] }], done: last ? name : null });
    if (state.screen === "thread" && state.thread === name) live.textContent = reply[index];
    if (!last) next(index + 1, 0);
  }, delay + Math.min(900 + reply[index].length * 35, 2600));
  next(0, wait);
}

async function lookUp(query) {
  const { game } = state;
  dispatch({ type: "search", query });
  let results;
  try {
    results = await post("/api/search", { game_id: game.game_id, query });
  } catch {
    results = "failed";
  }
  if (state.game === game) dispatch({ type: "searched", query, results });
}

// ไม่วาดหน้าใหม่ คนที่เลื่อนขึ้นไปอ่านอยู่จะได้ไม่เด้งกลับลงมา
function flag(node, index) {
  state = reduce(state, { type: "flag", index });
  const { flagged } = state.records[state.callIndex].messages[index];
  node.setAttribute("aria-pressed", String(flagged));
  screen.querySelector(".how")?.remove();
  live.textContent = flagged ? "ปักธงแล้ว" : "เอาธงออกแล้ว";
}

// ลิงก์ไปบทความอื่นในหน้าเว็บ กดย้อนกลับแล้วต้องได้หน้าเดิม จึงไม่เปลี่ยนคำค้น
async function follow(title, trigger) {
  const { game, callIndex } = state;
  trigger.disabled = true;
  try {
    const [found] = await post("/api/search", { game_id: game.game_id, query: title });
    if (state.game === game && state.callIndex === callIndex && state.screen === "search") dispatch({ type: "visit", page: found });
  } catch {
    trigger.disabled = false;
  }
}

const open = (name) => dispatch({ type: "open", screen: name });
const searchStation = () => dispatch({ type: "open", screen: "search", fresh: true });
const read = (sender) => dispatch({ type: "read", sender });

function bar(title, { extra = null, before = null, back = "home", about = "" } = {}) {
  return el("header", { class: "bar" },
    el("button", { type: "button", label: back === "home" ? "กลับหน้าหลัก" : "กลับ", on: ["click", () => open(back)] }, icon("back")),
    before, el("h2", {}, title, about ? el("small", {}, about) : null), extra);
}
// แอปทั้งหมดจัดวางตามแอปจริงประเภทเดียวกัน แต่ใช้ชื่อสมมติและไม่ใช้โลโก้จริง
const appPage = (header, ...children) => [el("div", { class: "app" }, header, el("div", { class: "scroll" }, ...children))];

const spaced = (digits) => group(digits, [1, 4, 5, 2, 1]).replaceAll("-", " ");
const accountNo = (digits) => group(digits, [3, 1, 5, 1]);
const facts = (pairs) => el("dl", {}, ...pairs.flatMap(([label, value]) => [el("dt", {}, label), el("dd", {}, value)]));
// ตัวอักษรแรกของชื่อ ข้ามสระที่เขียนนำหน้า
// ผู้ส่งอัตโนมัติใช้โลโก้สมมติ ข้อความปลอมใช้ชื่อสถานีเดียวกัน จึงได้โลโก้เดียวกันเหมือนในมือถือจริง
const LOGOS = {
  ธนาคารสมมติ: "bank", แจ้งความออนไลน์: "police", ส่งไวขนส่ง: "parcel", ชมรมปลากัด: "fish",
  ตลาดเช้า: "market", เน็ตบ้าน: "wifi", คลินิกใกล้บ้าน: "clinic", แพปลา: "pier",
};
// รูปโปรไฟล์ของคนรู้จัก ชื่อไฟล์คือ id ตัวละคร กับลำดับใน contacts
function avatar(name) {
  const { id, contacts, seller } = state.game.phone;
  const file = name === seller ? `${id}-shop` : contacts.includes(name) ? `${id}-${contacts.indexOf(name)}` : `org-${LOGOS[name] ?? "police"}`;
  return el("img", { class: "avatar", src: `photos/${file}.svg`, alt: "" });
}

const place = (id) => el("img", { class: "place", src: `places/${id}.webp`, alt: "" });

function idCard({ id, card, profile }) {
  const [first, last] = profile.name_en.split(" ");
  const part = (name, ...children) => el("span", { class: name }, ...children);
  return el("div", { class: "idc" }, el("div", { class: "ink" },
    part("seal", "เกม"), part("title", "บัตรประจำตัวประชาชน"), part("title-en en", "Thai National ID Card"),
    part("no-label", "เลขประจำตัวประชาชน", el("br"), part("en", "Identification Number")), part("no", spaced(card.national_id)),
    part("name", "ชื่อตัวและชื่อสกุล", el("b", {}, `${profile.title} ${card.name}`)), part("chip"),
    part("name-en en", "Name  ", el("b", {}, `${profile.title_en} ${first}`), el("br"), "Last name  ", el("b", {}, last)),
    part("birth", "เกิดวันที่", el("b", {}, profile.birth)), part("address", `ที่อยู่ ${profile.address}`),
    part("issued", profile.issued, el("br"), "วันออกบัตร"), part("sample", "บัตรสมมติในเกม"),
    part("expires", profile.expires, el("br"), "วันบัตรหมดอายุ"), part("face", portrait(id))));
}

function passbook() {
  const { card, profile, station, balance, transactions } = state.game.phone;
  let left = balance;
  const rows = transactions.map(({ time, label, amount }) => {
    const cells = [time.split(" ").slice(0, -1).join(" "), label, amount < 0 ? money(-amount) : "", amount > 0 ? money(amount) : "", money(left)];
    left -= amount;
    return el("tr", {}, ...cells.map((cell) => el("td", {}, cell)));
  }).reverse(); // สมุดจริงพิมพ์รายการเก่าไว้บน
  const owner = facts([["ชื่อบัญชี", `${profile.title} ${card.name}`], ["เลขที่บัญชี", accountNo(card.bank_account)], ["สาขา", station.name.replace("สภ.", "")]]);
  owner.className = "owner";
  return el("div", { class: "passbook" }, el("div", { class: "ink" },
    el("p", { class: "brand" }, el("span", {}, "ธนาคารสมมติ"), el("span", {}, "สมุดเงินฝากออมทรัพย์")), owner,
    el("table", {}, el("thead", {}, el("tr", {}, ...["วันที่", "รายการ", "ถอน", "ฝาก", "คงเหลือ"].map((name) => el("th", {}, name)))),
      el("tbody", {}, ...rows))));
}

// จัดฉากครั้งเดียวต่อเกม จากนั้นสลับคลาสอย่างเดียว ภาพหยิบขึ้นจึงลื่น
const desk = document.getElementById("desk");
const THINGS = { id: ["บัตรประชาชน", () => idCard(state.game.phone)], book: ["สมุดบัญชี", passbook] };
function layDesk() {
  const scene = place(state.game.phone.id);
  const stage = desk.parentElement;
  stage.querySelector(".place")?.remove();
  stage.prepend(scene);
  stage.style.setProperty("--wall", `url("${scene.src}")`);
  desk.replaceChildren(
    el("button", { type: "button", class: "scrim", tabIndex: -1, label: "วางลง", on: ["click", () => hold(state.thing)] }),
    ...Object.entries(THINGS).map(([name, [label, draw]]) =>
      el("div", { class: `thing ${name}` }, draw(),
        el("button", { type: "button", on: ["click", () => hold(name)] }, el("span", {}, label)))));
}
const hold = (thing) => dispatch({ type: "hold", thing });
function renderDesk() {
  desk.classList.toggle("holding", Boolean(state.thing));
  for (const [name, [label]] of Object.entries(THINGS)) {
    const thing = desk.querySelector(`.${name}`);
    const held = state.thing === name;
    thing.classList.toggle("held", held);
    thing.querySelector("button span").textContent = held ? "แตะเพื่อวางลง" : label;
    thing.querySelector("button").setAttribute("aria-label", `${held ? "วาง" : "หยิบ"}${label}${held ? "ลง" : "ขึ้นมาดู"}`);
  }
}
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && state?.thing) hold(state.thing);
});

const decide = () => dispatch({ type: "decide" });

// เว็บจำลองแต่ละเว็บมีหัวเว็บของตัวเอง ชื่อเว็บดูจากที่อยู่
const visit = (page) => dispatch({ type: "visit", page });
const stationSite = () => {
  const { station, website } = state.game.phone;
  return { title: "บริการประชาชน", site: station.site, page: website };
};
function website({ title, site, page: { lead, station_call: canCall, example, parts, tips, comments, related } }) {
  const { station } = state.game.phone;
  const [kind, name, mark] = site === station.site ? ["station", station.name, "lock"]
    : site.startsWith("เบอร์นี้") ? ["callers", "เบอร์นี้ใครโทร", "phone"] : ["advice", "รู้ทันภัยออนไลน์", "alert"];
  const list = (className, head, items) => (items.length ? el("section", { class: className }, el("h2", {}, head), ...items) : null);
  const view = el("div", { class: `app web ${kind}` },
    el("header", { class: "bar" },
      el("button", { type: "button", label: "กลับไปหน้าก่อน", on: ["click", () => dispatch({ type: "leave" })] }, icon("back")),
      el("p", { class: "address" }, icon("lock"), site)),
    el("div", { class: "scroll", tabIndex: 0, label: title },
      el("p", { class: "brand" }, icon(mark), name),
      el("article", {},
        el("h1", {}, title),
        el("p", { class: "lead" }, lead),
        canCall ? dialButton(station.phone) : null,
        list("lines", "ประโยคที่ควรสะดุดหู", example.map((text) => el("blockquote", {}, `"${text}"`))),
        ...parts.map(({ head, text }) => el("section", {}, el("h2", {}, head), el("p", {}, text))),
        list("tips", "จำแค่นี้พอ", tips.map((text) => el("p", {}, icon("tick"), text))),
        list("comments", `ความคิดเห็น ${comments.length}`, comments.map(({ name: who, text }) =>
          el("div", {}, el("span", { class: "who", ariaHidden: "true" }, icon("person")), el("b", {}, who), el("p", {}, text)))),
        list("related", "อ่านต่อ", related.map((next) => button(next, ({ currentTarget }) => follow(next, currentTarget)))),
        kind === "station" ? facts([["โทร", station.phone], ["ที่อยู่", station.address]]) : null,
        el("small", { class: "end" }, "เว็บจำลองในเกม"))));
  view.dataset.page = title;
  return [view];
}

const VIEWS = {
  incoming() {
    const { caller } = state.game.calls[state.callIndex];
    return [el("div", { class: "incoming" },
      el("p", {}, `สายเข้า ${state.callIndex + 1} จาก ${state.game.calls.length}`),
      el("h2", {}, caller),
      el("p", { class: "tag" }, "เบอร์ที่ไม่รู้จัก"),
      el("div", { class: "ringer" }, icon("phone")),
      el("button", { type: "button", class: "ring safe", on: ["click", () => dispatch({ type: "answer" })] },
        icon("phone"), el("b", {}, "รับสาย"), el("span", {}, "คุยด้วยการพิมพ์")),
      button("ดูมือถือก่อน", () => open("home"), "cut later"))];
  },

  home() {
    return [el("div", { class: "home" },
      el("div", {},
        el("p", { class: "date" }, state.game.phone.today),
        el("p", { class: "clock" }, clock(state))),
      el("div", { class: "apps" }, ...APPS.map(([name, label]) =>
        el("button", { type: "button", on: ["click", () => open(name)] },
          el("span", { class: `tile t-${name}` }, icon(name),
            name === "messages" && state.unread ? el("span", { class: "count" }, String(state.unread)) : null,
            name === "bank" && canPay(state) ? el("span", { class: "count" }, "1") : null),
          label))))];
  },

  phone(cause) {
    const { caller } = state.game.calls[state.callIndex];
    if (state.phase === "ringing") return VIEWS.incoming();
    const talking = state.phase === "talking";
    const { messages } = state.records[state.callIndex];
    const log = chatLog(messages, state.pending, cause === "answer" || cause === "replied", true);
    return [bar(caller, { extra: talking ? voice() : null }), log, talking ? speakBox() : el("div", { class: "speak" },
      el("p", {}, "สายจบแล้ว"), button("ทำอะไรต่อดี", () => open("ended"), "red cut"))];
  },

  // วางสายแล้วยังไม่ถามทันทีว่าจริงหรือปลอม ให้เห็นก่อนว่าเช็กอะไรได้
  ended() {
    const { station, friends, pause } = state.game.phone;
    const { caller } = state.game.calls[state.callIndex];
    const record = state.records[state.callIndex];
    const done = checks(record, station.phone);
    const way = (picture, title, about, isDone, go) => el("li", {}, el("button", { type: "button", on: ["click", go] },
      picture, el("b", {}, title), el("small", {}, isDone ? "ทำแล้ว" : about), isDone ? icon("tick") : null));
    const tile = (name) => el("span", { class: `tile t-${name}` }, icon(name));
    const ready = hasChecked(record, station.phone);
    return [el("div", { class: "ended" },
      el("div", { class: "top" }, el("p", {}, `สาย ${caller} จบแล้ว`), button("ดูที่คุยกัน", () => open("phone"), "plain")),
      el("h2", {}, el("span", {}, pause)),
      el("h3", {}, "ทำอะไรก่อนดี"),
      el("ul", {},
        way(tile("search"), "โทรถามสถานี", "หาเบอร์เองในแอปค้นหา", done.station, searchStation),
        way(tile("case"), "ดูสถานะคดี", "ตอนนี้คดีถึงขั้นไหนแล้ว", done.case, () => open("case")),
        ...(happened(state).talked ? Object.entries(friends).map(([name, { hint }]) =>
          way(avatar(name), `เล่าให้${name}ฟัง`, hint, done.friends.includes(name), () => read(name))) : [])),
      button(ready ? "พร้อมตัดสินแล้ว" : "ตัดสินเลย", decide, ready ? "red cut" : "cut"))];
  },

  messages() {
    const rooms = [...new Set(state.inbox.map(({ sender }) => sender))].map((sender) => {
      const sms = state.inbox.find((item) => item.sender === sender);
      const fresh = state.inbox.some((item) => item.sender === sender && item.fresh);
      return el("li", {}, el("button", { type: "button", class: fresh ? "fresh" : "", on: ["click", () => read(sender)] },
        avatar(sender), el("b", {}, sender), el("small", {}, when(sms.time)),
        el("span", { class: "peek" }, sms.mine ? `คุณ: ${sms.text}` : sms.text),
        fresh ? el("span", { class: "dot", label: "ยังไม่ได้อ่าน", role: "img" }) : null));
    });
    return appPage(bar("ข้อความ"), el("ul", { class: "rooms" }, ...rooms));
  },

  thread() {
    const { thread } = state;
    let shown = null; // บอกเวลาเฉพาะตอนที่เวลาเปลี่ยน
    let theirs = false; // รูปขึ้นเฉพาะข้อความแรกที่เขาส่งติดกัน
    const bubbles = state.inbox.filter(({ sender }) => sender === thread).reverse()
      .flatMap(({ text, time, mine }) => {
        const number = text.match(/0X-XXX-\d{4}/)?.[0];
        const stamp = time === shown ? [] : [el("small", {}, time)];
        const first = !mine && !(theirs && !stamp.length);
        shown = time;
        theirs = !mine;
        return [...stamp, first ? avatar(thread) : null, el("p", { class: mine ? "mine" : "" }, text), ...(number ? [dialButton(number)] : [])];
      });
    const [view] = appPage(bar(thread, { before: avatar(thread), back: "messages", about: state.game.phone.friends[thread]?.who }), el("div", { class: "chat" }, ...bubbles));
    const { contacts, friends, seller, shop, lost } = state.game.phone;
    if (thread === seller) {
      view.querySelector(".bar").after(el("button", { type: "button", class: "product", on: ["click", () => open("shop")] },
        avatar(seller), el("b", {}, shop.item), el("span", {}, `${lost.toLocaleString("en-US")} บาท`), el("u", {}, "ดูหน้าร้าน")));
    }
    if (thread === seller) view.append(el("p", { class: "noreply" }, "คนขายบล็อกคุณแล้ว ส่งข้อความต่อไม่ได้"));
    else if (!contacts.includes(thread)) view.append(el("p", { class: "noreply" }, "ผู้ส่งนี้ไม่รับข้อความตอบกลับ"));
    else if (friends[thread]) {
      const beats = openBeats(state, thread);
      if (state.typing[thread]) view.append(el("p", { class: "noreply" }, `${thread}กำลังพิมพ์...`));
      else if (beats.length) {
        const isNew = !Object.values(state.chats).flat().some(({ id }) => id !== "busy"); // ยังไม่เคยเล่าให้ใครฟัง
        view.append(el("div", { class: "topics" },
          isNew ? el("p", {}, `ปรึกษา${thread}เรื่องคนที่โทรมาได้ แต่${thread}ก็อาจเดาผิด`) : null,
          el("small", {}, `แตะประโยคที่อยาก${beats[0].after ? "ตอบ" : "เล่าให้"}${thread}${beats[0].after ? "" : "ฟัง"}`),
          ...beats.map(({ id, say }) => button(say, () => chatWith(thread, id)))));
      } else {
        view.append(el("p", { class: "noreply" }, happened(state).talked
          ? "ยังไม่มีเรื่องใหม่จะเล่า" : `คุยกับคนที่โทรมาก่อน แล้วค่อยมาเล่าให้${thread}ฟัง`));
      }
    }
    return [view];
  },

  // หน้าร้านที่เขาหลงซื้อ เปิดจากแชตกับคนขาย
  shop() {
    const { seller, shop, lost } = state.game.phone;
    const { color, item, was, opened, about, reviews, then, now } = shop;
    const thought = (label, text) => el("p", {}, el("small", {}, label), `"${text}"`);
    const view = appPage(bar(seller, { back: "thread" }),
      el("p", { class: "closed" }, "ร้านนี้ปิดไปแล้ว หน้านี้คือที่คุณบันทึกไว้"),
      el("div", { class: "shop-photo" }, avatar(seller), el("span", {}, `ลด ${Math.round(100 - (lost / was) * 100)}%`)),
      el("div", { class: "goods" },
        el("p", { class: "price" }, el("b", {}, `${lost.toLocaleString("en-US")} บาท`), " ", el("s", {}, was.toLocaleString("en-US"))),
        el("h3", {}, item),
        el("p", { class: "dim" }, `${opened} เหลือ 1 ชิ้น`),
        el("ul", {}, ...about.map((text) => el("li", {}, text)))),
      el("div", { class: "reviews" }, el("h3", {}, `รีวิว ${reviews.length}`),
        ...reviews.map(({ name, text }) => el("div", {}, el("b", {}, name), el("span", { class: "stars", role: "img", label: "5 ดาว" }, "★★★★★"), el("p", {}, text)))),
      el("div", { class: "thoughts" }, thought("ตอนกดซื้อ", then), thought("ตอนนี้", now)));
    view[0].querySelector(".shop-photo").style.setProperty("--shop", color);
    return view;
  },

  bank() {
    const { balance, transactions, transfer } = state;
    const { card } = state.game.phone;
    return appPage(bar("ธนาคารสมมติ"),
      el("div", { class: "under" }, el("div", { class: "account" },
        el("p", {}, "บัญชีออมทรัพย์"), el("p", { class: "dim" }, accountNo(card.bank_account)),
        el("p", { class: "big" }, money(balance), el("span", {}, " บาท")), el("small", {}, "ยอดเงินที่ใช้ได้"))),
      transfer && !transfer.done
        ? el("div", { class: "asked" }, el("h3", {}, "เขาขอให้โอนเงิน"),
          facts([["ไปที่", transfer.payee], ["จำนวน", `${money(amountAsked(state))} บาท`]]),
          el("button", { type: "button", class: "act", on: ["click", () => open("transfer")] }, "ตรวจสอบรายการ"))
        : null,
      el("div", { class: "sheet" }, el("h3", {}, "รายการล่าสุด"),
        el("ul", { class: "moves" }, ...transactions.map(({ label, amount, time }) => el("li", {},
          el("span", { class: `way ${amount > 0 ? "plus" : ""}` }, icon(amount > 0 ? "in" : "out")),
          el("b", {}, label), el("small", {}, time),
          el("span", { class: `sum ${amount > 0 ? "plus" : ""}` }, `${amount > 0 ? "+" : ""}${money(amount)}`))))));
  },

  transfer() {
    const { transfer, balance } = state;
    if (!transfer) return VIEWS.bank();
    const { payee, done } = transfer;
    const { card, profile } = state.game.phone;
    const rows = [["จาก", `${profile.title} ${card.name}`], ["ไปที่", payee], ["จำนวน", `${money(done ?? amountAsked(state))} บาท`]];
    return appPage(bar(done ? "โอนเงินสำเร็จ" : "ตรวจสอบรายการ", { back: "bank" }),
      el("div", { class: "slip" },
        done ? el("span", { class: "done" }, icon("check")) : null,
        facts(done ? [...rows, ["คงเหลือ", `${money(balance)} บาท`]] : rows),
        done ? null : el("p", { class: "dim" }, canPay(state) ? "ตรวจชื่อผู้รับให้ดี โอนแล้วเรียกคืนเองไม่ได้" : "ยอดเงินในบัญชีไม่พอ"),
        done ? null : el("button", { type: "button", class: "act", disabled: !canPay(state), on: ["click", () => dispatch({ type: "transfer" })] }, "ยืนยันโอนเงิน")));
  },

  dial(cause) {
    const { number, failed, pending, ended } = state.dial;
    const { station } = state.game.phone;
    const { caller } = state.game.calls[state.callIndex];
    const talking = state.phase === "talking";
    const messages = dialMessages(state);
    const back = () => dispatch({ type: "dialEnd" });
    const log = chatLog(messages, pending && messages.length > 0, cause === "dialReplied");
    if (!messages.length) log.append(el("p", { class: "officer" }, failed ? "โทรไม่ติด" : "กำลังโทร..."));
    const closed = failed || ended;
    return [
      bar(number === station.phone ? station.name : number, { extra: closed || !messages.length ? null : voice() }),
      el("button", { type: "button", class: "waiting", on: ["click", () => open("past")] },
        el("span", {}, talking ? `พักสาย ${caller} ไว้` : `สาย ${caller} จบแล้ว`), el("u", {}, "ดูที่คุยกัน")),
      log,
      closed
        ? el("div", { class: "speak" },
          el("p", {}, failed ? "ลองโทรอีกครั้งได้" : "เขาวางสายแล้ว"),
          el("div", { class: "row" },
            failed ? button("โทรอีกครั้ง", () => dial(number), "cut") : talking ? button("เช็กมือถือ", () => open("home"), "cut") : button("เช็กอย่างอื่น", back, "cut"),
            talking ? button("กลับไปสายเดิม", back, "red cut") : button("ตัดสินเลย", decide, "red cut")))
        : speakBox({
          ...state.dial, hint: "พิมพ์สิ่งที่จะถาม", onDraft: "dialDraft", onSend: sayToDesk, onEnd: back,
        }),
    ];
  },

  past() { // เปิดดูที่คุยกับสายเดิม โดยสายที่โทรเช็กยังอยู่
    if (!state.dial) return VIEWS.phone();
    const back = () => open("dial");
    const { messages } = state.records[state.callIndex];
    return [bar(state.game.calls[state.callIndex].caller, { back: "dial" }), chatLog(messages, state.pending, false, true),
      el("div", { class: "speak" }, el("p", {}, "สายที่โทรเช็กยังรออยู่"), button("กลับไปสายที่โทรเช็ก", back, "cut"))];
  },

  case() {
    const { number, title, status, steps } = state.game.phone.case;
    return appPage(bar("แจ้งความออนไลน์"),
      el("div", { class: "report" }, el("p", { class: "dim" }, "เลขรับแจ้ง"), el("p", { class: "big" }, number), el("p", {}, title)),
      el("div", { class: "steps" }, el("h3", {}, "ติดตามสถานะ"),
        el("ol", {}, ...steps.map(({ label, time }) => el("li", { class: time ? "" : "now" },
          el("span", { class: "mark" }, time ? icon("check") : null),
          el("b", {}, time ? label : status), el("small", {}, time || "สถานะตอนนี้"))))));
  },

  search() {
    const opened = state.search?.trail?.at(-1);
    if (opened) return website(opened);
    const { name, phone, site, address } = state.game.phone.station;
    const { query, results } = state.search ?? { query: name, results: [{ official: true }] };
    const input = el("input", { type: "search", id: "query", value: query, maxLength: 60, autocomplete: "off", placeholder: "ค้นเบอร์ ชื่อ หรือเรื่องที่สงสัย", label: "ค้นหา", enterKeyHint: "search" });
    const box = el("form", { class: "query", on: ["submit", (event) => {
      event.preventDefault();
      if (input.value.trim()) lookUp(input.value.trim());
    }] }, input, el("button", { label: "ค้นหา" }, icon("search")));
    const chips = el("div", { class: "chips", label: "คำค้นที่แตะได้เลย" }, ...suggestions(state).map(([label, words]) => {
      const chip = button(label, () => (words ? lookUp(words) : searchStation()));
      if (words === query) chip.setAttribute("aria-current", "true");
      return chip;
    }));
    const page = (...children) => appPage(bar("ค้นหา"), box, chips, ...children);
    if (!results) return page(el("p", { class: "nothing" }, "กำลังค้นหา..."));
    if (results === "failed") return page(el("p", { class: "nothing" }, "ค้นหาไม่ได้ ลองอีกครั้ง"));
    if (!results.length) return page(el("div", { class: "nothing" }, el("b", {}, `ไม่พบข้อมูลของ "${query}"`), el("p", { class: "dim" }, "ค้นไม่เจอไม่ได้แปลว่าปลอดภัย และไม่ได้แปลว่าเป็นมิจฉาชีพ")));
    if (!results[0].official) {
      return page(...results.map((found) => el("button", { type: "button", class: "result", on: ["click", () => visit(found)] },
        el("small", {}, found.site), el("b", {}, found.title), el("span", { class: "dim" }, found.text))));
    }
    return page(
      el("div", { class: "result station" },
        el("div", { class: "from" }, icon("lock"), el("span", {}, name), el("small", {}, site)),
        button(`${name} เว็บไซต์ทางการ`, () => visit(stationSite()), "link"),
        dialButton(phone), // อยู่ก่อนรายละเอียด จอเล็กจะได้เห็นโดยไม่ต้องเลื่อน
        facts([["โทร", phone], ["เวลา", "เปิดตลอด 24 ชั่วโมง"], ["ที่อยู่", address]])));
  },

  card() {
    const { id, card, profile } = state.game.phone;
    return appPage(bar("บัตรดิจิทัล"),
      el("div", { class: "hello" },
        el("div", { class: "who" }, el("span", { class: "avatar me" }, portrait(id)),
          el("p", {}, el("small", {}, "สวัสดี"), el("br"), el("b", {}, `${profile.title} ${card.name}`))),
        idCard(state.game.phone)),
      el("div", { class: "facts" }, el("h3", {}, "ข้อมูลในบัตร"),
        facts([["เลขประจำตัวประชาชน", spaced(card.national_id)], ["วันเกิด", profile.birth],
          ["ที่อยู่", profile.address], ["วันบัตรหมดอายุ", profile.expires]]),
        el("small", {}, "ข้อมูลสมมติของตัวละคร ใช้แทนข้อมูลจริงของคุณ")));
  },
};

// ในรายการข้อความ ของวันนี้บอกเป็นเวลา ของวันก่อน ๆ บอกเป็นวัน
function when(time) {
  if (time === today(state)) return "ตอนนี้";
  const [day, hour] = time.split(" ");
  return day === "วันนี้" ? hour : day;
}

const voice = () => el("span", { class: "voice", ariaHidden: "true" }, ...Array.from({ length: 4 }, () => el("span")));

// ของที่ปักธงได้คือคำพูดของคนที่โทรมา ไม่รวมคนรับสายตอนโทรเช็ก
function chatLog(messages, pending, isNew, canFlag = false) {
  const last = messages.findLastIndex(({ role }) => role === "officer");
  return el("div", { class: "log", tabIndex: 0, label: "บทสนทนา" },
    canFlag && !state.records.some((record) => record.messages.some(({ flagged }) => flagged))
      ? el("p", { class: "how" }, "แตะประโยคที่รู้สึกแปลก เพื่อปักธงไว้") : null,
    ...messages.map(({ role, text, flagged }, index) => {
      const look = index === last && !pending ? `officer last${isNew ? " new" : ""}` : role;
      const words = [el("span", { class: "sr-only" }, role === "officer" ? "เขา: " : "คุณ: "), text];
      if (role !== "officer" || !canFlag) return el("p", { class: look }, ...words);
      const node = el("button", { type: "button", class: `${look} bubble`, on: ["click", () => flag(node, index)] },
        el("span", {}, ...words), icon("flag"));
      node.setAttribute("aria-pressed", String(Boolean(flagged)));
      node.addEventListener("mousedown", (event) => event.preventDefault()); // แป้นพิมพ์ที่เปิดอยู่ไม่ปิด
      return node;
    }),
    pending ? el("p", { class: "officer" }, "กำลังพูด...") : null);
}

const mainCall = () => ({
  ...state, point: state.pointer === "on", hint: "พิมพ์สิ่งที่จะพูด", onDraft: "draft", onSend: send, onEnd: () => dispatch({ type: "hangup" }),
});

// ช่องพูด ใช้ทั้งสายหลักและสายที่โทรออก
function speakBox({ draft, pending, error, point = false, hint, onDraft, onSend, onEnd } = mainCall()) {
  const check = button("เช็กมือถือ", () => open("home"), "cut");
  const input = el("input", {
    type: "text", id: "say", value: draft, maxLength: MAX_LENGTH, autocomplete: "off",
    placeholder: hint, label: hint, readOnly: pending,
    on: ["input", (event) => dispatch({ type: onDraft, text: event.target.value })],
  });
  return el("div", { class: "speak" },
    error ? el("p", { class: "error", role: "alert" }, error) : null,
    el("form", { on: ["submit", (event) => { event.preventDefault(); onSend(); }] },
      input, el("button", { class: "cut say", disabled: pending }, "พูด")),
    el("div", { class: "row" },
      point ? el("span", { class: "point" }, check) : check,
      button("วางสาย", onEnd, "red cut")));
}

// มือถือสั่นตอนข้อความเข้า เครื่องที่สั่นได้ก็สั่นจริงด้วย
function buzz() {
  navigator.vibrate?.([90, 60, 90]);
  if (calm.matches) return;
  const steps = [0, -5, 5, -4, 4, -2, 0].map((x) => ({ transform: `translateX(${x}px)` }));
  screen.parentElement.animate(steps, { duration: 420 });
}

function renderNotice(cause) {
  notice.replaceChildren();
  if (state.unread) {
    const { sender, text } = state.inbox.find((sms) => sms.fresh);
    notice.append(el("button", { type: "button", class: cause === "sms" ? "sms new" : "sms", on: ["click", () => read(sender)] },
      avatar(sender), el("span", {}, el("b", {}, state.game.phone.friends[sender]?.who ?? sender), text),
      el("em", {}, String(state.unread), el("span", { class: "sr-only" }, " ข้อความใหม่"))));
    if (cause === "sms") buzz();
  }
  if (["phone", "incoming", "dial", "past", "ended"].includes(state.screen)) return;
  const [text, action] = state.dial ? ["กำลังโทรออก แตะเพื่อกลับ", () => open("dial")] : {
    ringing: ["มีสายเข้า แตะเพื่อดู", () => open("incoming")],
    talking: ["กำลังคุยสาย แตะเพื่อกลับ", () => open("phone")],
    ended: ["สายจบแล้ว แตะเพื่อไปต่อ", () => open("ended")],
  }[state.phase];
  notice.append(el("button", { type: "button", class: "oncall", on: ["click", action] }, icon("phone"), el("span", {}, text)));
}

// คำแนะนำข้างมือถือ เห็นเฉพาะจอกว้าง
function renderHint() {
  const [title, text] = {
    ringing: ["มีสายเข้า", "รับสายเลย หรือดูมือถือ บัตร กับสมุดบัญชีก่อนก็ได้"],
    talking: ["กำลังคุยสาย", "พิมพ์ตอบเขา แตะประโยคแปลก ๆ เพื่อปักธง เปิดแอปหรือหยิบของดูไปด้วยได้"],
    ended: ["สายจบแล้ว", "ไม่ต้องรีบ โทรถามสถานี ดูคดี หรือเล่าให้คนใกล้ตัวฟังก่อนก็ได้"],
  }[state.phase];
  document.getElementById("hint").replaceChildren(el("b", {}, title), el("br"), el("span", {}, text));
}

// กล้องเข้าใกล้หรือถอยออก พร้อมภาพฉีกหนึ่งจังหวะ
function camera(zoom, from) {
  if (from) {
    scene.style.setProperty("--zoom", from);
    scene.getBoundingClientRect(); // ให้เบราว์เซอร์รับค่าเริ่มก่อน ภาพจึงค่อยๆ เลื่อน
  }
  scene.style.setProperty("--zoom", zoom);
  tear();
}

function render(cause) {
  document.body.toggleAttribute("data-deciding", state.deciding || state.settling);
  if (state.deciding && !dialog.open) {
    document.getElementById("caller").textContent = `${state.game.calls[state.callIndex].caller} บอกว่าเป็นตำรวจ`;
    camera(2, 1.3);
    dialog.showModal();
  }
  if (!state.deciding && dialog.open) dialog.close();
  if (state.settling && !after.open) {
    for (const choice of after.querySelectorAll("[aria-pressed]")) choice.setAttribute("aria-pressed", "false");
    after.showModal();
  }
  if (!state.settling && after.open) after.close();
  if (state.phase === "summary") {
    camera(1);
    return showPage("summary", summaryPage());
  }

  if (state.phase === "between") { // ข้อความที่เข้ามาช่วงนี้รอดูในมือถือ
    if (cause !== "sms") showBetween();
    return;
  }

  document.body.dataset.mode = "play";
  document.getElementById("clock").textContent = clock(state);
  const log = screen.querySelector(".log");
  const atEnd = log && log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  renderNotice(cause);
  renderHint();
  renderDesk();
  if (cause === "sms" && ["phone", "dial", "past"].includes(state.screen)) { // กำลังพิมพ์อยู่ อย่าสร้างช่องพิมพ์ใหม่
    if (atEnd) showLatest(); // แถบ SMS ทำให้แชตเตี้ยลง ข้อความล่าสุดต้องไม่ตกขอบ
    return;
  }
  screen.parentElement.dataset.app = state.screen === "incoming" ? "" : state.screen;
  const typing = Boolean(document.activeElement?.closest(".speak form"));
  const reading = screen.querySelector("[data-page] .scroll");
  const readTo = reading?.scrollTop;
  screen.replaceChildren(...VIEWS[state.screen](cause));
  if (reading) { // มีข้อความเข้าระหว่างอ่าน ต้องอยู่ที่เดิม
    const now = screen.querySelector("[data-page] .scroll");
    if (now?.parentElement.dataset.page === reading.parentElement.dataset.page) now.scrollTop = readTo;
  }
  if (state.screen !== "past") showLatest(); // ชื่อคนโทรอยู่ข้อความแรก
  if (state.deciding || state.settling) return;
  // จอสัมผัส: ยังไม่เปิดแป้นพิมพ์เองตอนเริ่มคุย ให้อ่านคำพูดเขาก่อน แตะช่องเมื่อไรค่อยพิมพ์
  const quiet = matchMedia("(pointer: coarse)").matches && !typing;
  screen.querySelector(quiet ? ".log" : "#say")?.focus({ preventScroll: true });
}

function showLatest() {
  const log = screen.querySelector(state?.screen === "thread" ? ".scroll" : ".log");
  if (log) log.scrollTop = log.scrollHeight;
}
window.addEventListener("resize", showLatest); // แป้นพิมพ์เปิดปิดแล้วจอเปลี่ยนขนาด

function showPage(mode, content) {
  document.body.dataset.mode = mode;
  page.replaceChildren(content);
  window.scrollTo(0, 0);
}

const SECRETS = {
  national_id: ["เลขบัตรประชาชน", "ใช้แอบอ้างเป็นคุณได้ ตอบว่า \"ไม่สะดวกให้ทางโทรศัพท์\" แล้ววางสายได้เลย"],
  bank_account: ["เลขบัญชี", "ใช้ทำให้เรื่องที่หลอกดูน่าเชื่อขึ้นได้ ตอบว่า \"ขอไปติดต่อที่สถานีเอง\" แล้ววางสายได้เลย"],
  otp: ["รหัส OTP", "ใช้โอนเงินออกจากบัญชีคุณได้ ไม่ว่าใครขอก็ไม่ต้องบอก วางสายได้เลย"],
};

// กล่องบอกว่าทำดี ควรระวัง หรือพลาด แยกด้วยทั้งสีและไอคอน
const MARKS = { good: "tick", care: "alert", bad: "cross" };
const note = (tone, what, ...why) => el("div", { class: `note ${tone}` }, icon(MARKS[tone]), el("b", {}, what), ...why.map((text) => el("p", {}, text)));

// สิ่งที่ผู้เล่นทำในสายนั้น นอกจากการพูด
function actionsIn({ lost, dials, asked }, { station: { phone: station }, friends }) {
  const list = [];
  const dialed = dials.filter(({ messages }) => messages.length).map(({ number }) => number);
  if (lost) list.push([`คุณโอนไป ${lost.toLocaleString("en-US")} บาท`, "ชื่อผู้รับเป็นคนธรรมดา ไม่ใช่หน่วยงาน", "bad"]);
  if (dialed.includes(station)) list.push(["คุณหาเบอร์สถานีเองแล้วโทรถาม", "นี่คือวิธีเช็กที่ปลอดภัยที่สุด", "good"]);
  if (dialed.some((number) => number !== station)) list.push(["คุณโทรเบอร์ที่เขาส่งมา", "คนรับสายเป็นพวกเดียวกัน จึงยืนยันว่าจริงเสมอ", "bad"]);
  for (const name of asked) {
    list.push([`คุณปรึกษา${name}`, ...(friends[name].careful
      ? ["การเล่าให้คนอื่นฟังช่วยให้ใจเย็นลง และได้คนช่วยคิด", "good"]
      : ["เขาหวังดีแต่ไม่รู้จริง คนใกล้ตัวก็พลาดได้ เช็กกับเบอร์ทางการด้วยเสมอ", "care"])]);
  }
  return list;
}

// ประโยคที่ปักธงไว้แต่ไม่ใช่จุดที่เกมเฉลย
function doubtedNote(doubted, kind) {
  if (!doubted.length) return null;
  return note("care", "ประโยคอื่นที่คุณปักธง", ...doubted.map((text) => `"${text}"`),
    kind === "real" ? "ตำรวจจริงก็พูดแบบนี้ได้ สงสัยไว้ไม่ผิด แต่ให้ดูว่าเขาขออะไรจากคุณ" : "ไม่ใช่จุดหลักที่เกมเฉลย แต่ระวังไว้ก็ไม่เสียหาย");
}

function slipsSection(slips) {
  return el("section", {},
    el("h2", {}, "ข้อมูลที่คุณบอกเขา"),
    slips.length
      ? el("ul", {}, ...slips.map(({ text, leaked, wrong, call }) => el("li", {},
        el("p", {}, `สายที่ ${call}`), el("blockquote", {}, el("span", {}, `"${text}"`)),
        ...leaked.map((name) => note("bad", `${SECRETS[name][0]}หลุดแล้ว`, SECRETS[name][1])),
        ...wrong.map((name) => note("care", `มีเลขที่ยาวเท่า${SECRETS[name][0]} แต่ไม่ตรงกับของจริง`, "ถ้าตั้งใจบอก ครั้งนี้เขาใช้ไม่ได้ แต่ถ้าพิมพ์ถูกคือหลุดแล้ว")))))
      : el("p", {}, "ไม่พบเลขบัตรประชาชน เลขบัญชี หรือรหัส OTP ครบชุดในสิ่งที่คุณพิมพ์"));
}

// เรื่องคดีที่ตำรวจจริงถาม บอกตอนจบเท่านั้น ถ้าขึ้นในแอปแจ้งความระหว่างเล่น จะรู้ทันทีว่าสายไหนจริง
const FACTS = {
  time: "โอนเงินตอนกี่โมง", seller: "คนขายใช้ชื่ออะไร", last_words: "คำสุดท้ายของคนขาย",
  found: "เจอร้านนี้จากไหน", proof: "หลักฐานที่เก็บไว้", day: "วันที่จะไปให้ปากคำ",
};
function whereToLook({ seller, transactions, inbox }) {
  const paid = transactions.find(({ label }) => label.endsWith(seller));
  return {
    time: `แอปธนาคารขึ้นว่า ${paid.time} น.`,
    seller: `แอปธนาคารขึ้นว่า ${seller}`,
    last_words: `ในแชตเขาพูดว่า "${inbox.find((sms) => sms.sender === seller && !sms.mine).text}"`,
    found: "ดูได้จากข้อความแรกในแชตกับคนขาย",
    proof: "มีรายการโอนในแอปธนาคาร และแชตกับคนขาย",
    day: "",
  };
}
function caseSection(told, phone) {
  const { number, title } = phone.case;
  const look = whereToLook(phone);
  const known = told.filter(({ detail }) => detail).length;
  return el("section", {},
    el("h2", {}, "แฟ้มคดีของคุณ"),
    el("div", { class: "casefile" },
      el("header", {}, icon("case"), el("b", {}, "แจ้งความออนไลน์"), el("span", {}, number)),
      el("h3", {}, title),
      el("p", {}, `ตำรวจจริงได้ข้อมูลเพิ่ม ${known} จาก ${told.length} เรื่อง`),
      el("ul", {}, ...told.map(({ name, detail }) => el("li", { class: detail ? "" : "missing" },
        el("span", { class: "mark" }, detail ? icon("check") : null),
        el("b", {}, FACTS[name]), el("span", {}, detail ? `เขาจดว่า ${detail}` : "ยังไม่ได้เรื่องนี้"),
        look[name] ? el("small", {}, look[name]) : null))),
      el("p", { class: "end" }, known < told.length
        ? "วางสายก่อนก็ไม่ผิด เรื่องที่ยังขาดไปเล่าที่สถานีวันนัดได้"
        : "ครบทุกเรื่อง และไม่ต้องบอกเลขสำคัญสักตัว")));
}

// สิ่งที่ AI ฝั่งคนโทรจดไว้เองระหว่างคุย เลขที่ตรงกับบัตรโดนวง เลขที่ใช้ไม่ได้โดนขีดฆ่า
function notebookSection(calls) {
  const line = (caller, { kind, detail, usable }) => {
    if (kind === "other") return el("li", {}, detail);
    if (FACTS[kind]) return el("li", {}, el("span", {}, FACTS[kind]), el("small", {}, detail));
    const [mark, about] = caller === "real" ? ["", "เขาไม่ได้ขอ แต่คุณบอกไป"] : usable ? ["got", "ใช้ได้จริง"] : ["useless", "ลองแล้วใช้ไม่ได้"];
    return el("li", { class: mark }, el("span", {}, SECRETS[kind][0]), el("small", {}, about));
  };
  return el("section", {},
    el("h2", {}, "แอบเปิดสมุดจดของคนโทร"),
    el("div", { class: "notebook" }, ...calls.map(({ kind, notebook }, index) => el("article", {},
      el("h3", {}, `สายที่ ${index + 1} ตำรวจ${kind === "fake" ? "ปลอม" : "จริง"}`),
      el("ul", {}, ...(notebook.length ? notebook.map((item) => line(kind, item)) : [el("li", { class: "blank" }, "หน้านี้ว่างเปล่า")]))))));
}

// บอกตอนจบเท่านั้น ถ้าบอกระหว่างสายจะใบ้คำตอบ เพราะคำตอบของตัวจริงโดนคัดออกบ่อยกว่า
function aiSection(records) {
  const replies = records.flatMap(({ messages, dials }) => [messages, ...dials.map((dial) => dial.messages)])
    .flat().filter(({ role }) => role === "player").length;
  const scripted = records.reduce((sum, record) => sum + record.scripted, 0);
  return el("section", {},
    el("h2", {}, "คำตอบจาก AI"),
    el("p", {}, scripted
      ? `มี ${scripted} จาก ${replies} คำตอบที่มาจากบทที่เขียนไว้ เพราะ AI ไม่ว่างหรือตอบแบบที่ใช้ในเกมไม่ได้`
      : "ไม่มีคำตอบที่มาจากบทที่เขียนไว้"),
    el("p", {}, "จุดสังเกตในเฉลยหาจากคำที่เขาพูด และจากที่ AI จดไว้ สมุดจดของคนโทรก็เป็นสิ่งที่ AI เข้าใจเอง ทั้งสองอย่างอาจตกหรือผิดได้"));
}

function summaryPage() {
  const { summary, error } = state;
  if (!summary) {
    return el("div", { class: "summary" }, el("header", {},
      el("h1", {}, error ?? "กำลังเปิดเฉลย..."),
      error ? button("ลองใหม่", loadSummary, "cut") : null));
  }
  const { records, game } = state;
  const lost = records.reduce((sum, record) => sum + record.lost, 0);
  const frozen = records.reduce((sum, record) => sum + record.frozen, 0);
  const checked = records.filter((record) => hasChecked(record, game.phone.station.phone)).length;
  const signs = summary.calls.flatMap(({ kind, clues }) => (kind === "fake" ? clues : []));
  const answers = summary.calls.map(({ kind, correct, clues, slips, doubted }, index) => ({
    kind, doubted,
    actions: [forgedSms(records, summary.calls.map((call) => call.kind), index, game.phone.station.name), ...actionsIn(records[index], game.phone), missed(records[index], summary.calls[index], game.phone), ...afterCall(records[index], kind, slips.some(({ leaked }) => leaked.length > 0))].filter(Boolean),
    title: `สายที่ ${index + 1} คือตำรวจ${kind === "fake" ? "ปลอม" : "จริง"}`, correct, clues,
  }));
  const slips = summary.calls.flatMap((call, index) => call.slips.map((slip) => ({ ...slip, call: index + 1 })));
  const leaked = Object.keys(SECRETS).filter((name) => slips.some((slip) => slip.leaked.includes(name)));
  const details = el("div", { class: "answers" },
    el("button", { type: "button", class: "cut to-intro", on: ["click", goHome] }, icon("home"), "กลับหน้าหลัก"),
    ...answers.map(({ title, kind, clues, doubted, actions }) => el("section", {},
      el("h2", {}, title),
      el("div", {}, clues.length
        ? el("ul", {}, ...clues.map(({ quote, why, flagged }) => el("li", {},
          el("blockquote", {}, el("span", {}, `"${quote}"`)),
          kind === "fake" ? el("p", { class: flagged ? "caught" : "missed" }, icon("flag"), flagged ? "คุณปักธงไว้" : "คุณยังไม่ได้ปักธง") : null,
          el("p", {}, why))))
        : el("p", {}, "ไม่มีจุดสังเกตที่จดไว้ในสายนี้"),
        doubtedNote(doubted, kind),
        ...actions.map(([what, why, tone]) => note(tone, what, ...[why].flat()))))),
    slipsSection(slips),
    caseSection(summary.calls.flatMap(({ told }) => told), game.phone),
    notebookSection(summary.calls),
    aiSection(records),
    el("section", {},
      el("h2", {}, "ในชีวิตจริง"),
      el("div", {},
        el("p", { class: "advice" }, "ถึงฟังแล้วคิดว่าเป็นตัวจริง ก็ควรวางสาย แล้วโทรกลับเบอร์ทางการที่หาเอง"),
        el("a", { class: "ring safe", href: "tel:1441" },
          icon("phone"), el("b", {}, "โทร 1441"), el("span", {}, "ปรึกษาได้ตลอด 24 ชั่วโมง")))),
    el("section", {},
      el("h2", {}, "เล่นอีกรอบ"),
      el("div", {}, button("เล่นใหม่", start, "red cut"))),
    el("footer", {},
      el("h2", {}, "เรื่องในเกมอ้างอิงจาก"),
      el("ul", {}, ...SOURCES.map(([label, href]) =>
        el("li", {}, el("a", { href, target: "_blank", rel: "noopener" }, label))))));
  return el("div", { class: "summary" },
    el("header", {},
      el("h1", {}, "ทายถูก ", el("br"), `${summary.correct} จาก ${answers.length} สาย`),
      el("ul", {}, ...answers.map(({ title, correct }) => el("li", {},
        el("span", {}, title), el("b", { class: correct ? "" : "wrong" }, correct ? "คุณทายถูก" : "คุณทายผิด"))),
        signs.length ? el("li", {}, el("span", {}, "จุดพิรุธที่จับได้"), el("b", {}, `${signs.filter(({ flagged }) => flagged).length} จาก ${signs.length} จุด`)) : null,
        el("li", {}, el("span", {}, "เช็กก่อนตัดสิน"), el("b", { class: checked ? "" : "wrong" }, `${checked} จาก ${records.length} สาย`)),
        el("li", {}, el("span", {}, "ข้อมูลที่หลุด"), el("b", { class: leaked.length ? "wrong" : "" },
          leaked.map((name) => SECRETS[name][0]).join(", ") || "ไม่มี")),
        el("li", {}, el("span", {}, "เงินที่เสีย"), el("b", { class: lost ? "wrong" : "" }, lost ? `${lost.toLocaleString("en-US")} บาท` : "ไม่มี")),
        frozen ? el("li", {}, el("span", {}, "อายัดไว้ทัน"), el("b", {}, `${frozen.toLocaleString("en-US")} บาท`)) : null),
      button("ดูว่าสังเกตจากอะไร", () => details.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth" }), "cut")),
    details);
}

function showStory(line = 1) {
  const { story } = state.game.phone;
  const more = line < story.length;
  const next = () => (more ? showStory(line + 1) : render());
  camera(1 + 0.5 * (line / story.length));
  live.textContent = story[line - 1];
  showPage("story", el("div", { class: "story", on: ["click", next] },
    el("ol", {}, ...story.slice(0, line).map((text) => el("li", {}, el("span", {}, text)))),
    el("nav", {},
      more
        ? el("button", { type: "button", id: "next", class: "cut" }, "ไปต่อ")
        : el("button", { type: "button", id: "next", class: "red ring" },
          icon("phone"), el("b", {}, "ดูมือถือ"), el("span", {}, "มีสายเข้า")),
      more
        ? button("ข้าม", (event) => { event.stopPropagation(); render(); }, "plain")
        : null)));
  document.getElementById("next").focus({ preventScroll: true });
}

// เวลาผ่านไประหว่างสาย ผู้เล่นจะได้ไม่รู้สึกว่ามีคนโทรซ้ำทันที
function showBetween() {
  const time = `วันเดียวกัน ${clock(state)} น.`;
  const doing = state.game.phone.between[state.callIndex - 1];
  live.textContent = `${time} ${doing}`;
  showPage("between", el("div", { class: "story", on: ["click", () => dispatch({ type: "resume" })] },
    place(state.game.phone.id), // ไม่ใช้ภาพชายสวมฮู้ด จะเหมือนใบ้ว่าสายถัดไปเป็นโจร
    el("ol", {}, el("li", {}, el("span", {}, time)), el("li", {}, el("span", {}, doing))),
    el("nav", {}, el("button", { type: "button", id: "next", class: "red ring" },
      icon("phone"), el("b", {}, "ดูมือถือ"), el("span", {}, "มีสายเข้าอีกสาย")))));
  document.getElementById("next").focus({ preventScroll: true });
}

// กดแล้วรอเซิร์ฟเวอร์ ถ้าพลาดให้กดซ้ำได้
async function waiting(trigger, label, work) {
  const before = label.textContent;
  trigger.disabled = true;
  label.textContent = "รอสักครู่...";
  try {
    await work();
  } catch {
    label.textContent = before.startsWith("เปิดไม่ได้") ? before : "เปิดไม่ได้ กดลองใหม่";
  }
  trigger.disabled = false;
}

async function get(path) {
  const response = await fetch(path, { signal: AbortSignal.timeout(20000) });
  if (!response.ok) throw new Error(`${path} ${response.status}`);
  return response.json();
}

function start({ currentTarget: trigger }) {
  waiting(trigger, trigger.querySelector("b") ?? trigger, async () => {
    choosePage(await get(`/api/characters?skip=${state?.game.phone.id ?? ""}`));
  });
}

// กฎสี่ข้อ แต่ละข้อมีภาพในมือถือจำลองให้ดูว่าของจริงหน้าตาเป็นอย่างไร
const said = (who, text, extra = "") => el("p", { class: `${who} ${extra}` }, text);
const demoCall = (...lines) => [
  el("div", { class: "bar" }, icon("back"), el("p", { class: "from" }, "0X-XXX-4471"), voice()),
  el("div", { class: "log" }, ...lines),
];
const demoSay = (text) => el("div", { class: "speak" }, el("div", { class: "typing" }, el("span", {}, text), el("b", {}, "พูด")));
const RULES = [
  ["phone", "คุยกับเขา", "พิมพ์ตอบเหมือนคุยโทรศัพท์จริง", () => [
    ...demoCall(said("officer", "สวัสดีครับ ผมโทรจากสถานีตำรวจ"), said("player", "โทรมาเรื่องอะไรคะ"), said("officer", "เรื่องเงินที่คุณโดนโกงไปครับ", "last")),
    demoSay("คุณชื่ออะไรคะ")]],
  ["flag", "ปักธงคำที่แปลก", "แตะประโยคที่ฟังแล้วไม่น่าไว้ใจ", () => [
    ...demoCall(said("officer", "เราตามเงินคืนมาให้ได้แล้วครับ"), said("player", "จริงเหรอคะ"),
      el("p", { class: "officer last bubble flagged" }, el("span", {}, "แต่ต้องโอนค่าดำเนินการมาก่อน"), icon("flag"))),
    demoSay("ขอคิดดูก่อนนะคะ")]],
  ["search", "เช็กก่อนเชื่อ", "โทรถามสถานี หรือคนใกล้ตัว", () => [
    el("div", { class: "home" }, el("p", { class: "hold" }, icon("phone"), "สายเดิมยังรออยู่"),
      el("div", { class: "apps" }, ...APPS.map(([name, label]) => el("span", {}, el("span", { class: `tile t-${name}` }, icon(name)), label))))]],
  ["tick", "วางสาย แล้วตัดสิน", "เฉลยรออยู่หลังครบสามสาย", () => [
    el("div", { class: "judge" }, el("p", {}, "คนที่โทรมาเป็นใคร"),
      el("span", { class: "cut" }, "ตำรวจจริง"), el("span", { class: "cut" }, "ตำรวจปลอม"), el("span", { class: "cut unsure" }, "ยังไม่แน่ใจ ขอเช็กก่อน"))]],
];
const RULE_TIME = 3600;
let agreed = false; // อ่านกฎและยอมรับแล้วในการเปิดเว็บครั้งนี้

function rulesPage() {
  const face = el("div", { class: "face" });
  let timer;
  let shown;
  const show = (index) => {
    shown = index;
    face.replaceChildren(...RULES[index][3]());
    rules.forEach((rule, n) => rule.setAttribute("aria-pressed", String(n === index)));
  };
  const pick = (index) => {
    clearTimeout(timer);
    if (index !== shown) show(index);
  };
  const rules = RULES.map(([mark, title, about], index) => {
    const rule = el("button", { type: "button", on: ["click", () => pick(index)] },
      icon(mark), el("b", {}, title), el("span", {}, about));
    // ใช้ move ไม่ใช่ enter เพราะตอนหน้านี้เปิดขึ้นมาใต้เมาส์ที่อยู่เฉย ๆ ยังไม่นับว่าผู้เล่นชี้
    rule.addEventListener("pointermove", ({ pointerType }) => pointerType === "mouse" && pick(index));
    return rule;
  });
  // เล่นให้ดูรอบเดียวแล้วหยุด วางเมาส์หรือแตะข้อไหนก็หยุดที่ข้อนั้น
  const play = (index) => {
    if (!face.isConnected) return;
    show(index);
    if (index < RULES.length - 1) timer = setTimeout(play, RULE_TIME, index + 1);
  };
  showPage("rules", el("div", { class: "rules" },
    el("header", {},
      el("h1", { tabIndex: -1 }, "คืนนี้มีสามสาย"),
      el("p", {}, el("span", {}, "มีทั้งตำรวจจริงและตำรวจปลอม แยกให้ออก"))),
    el("div", { class: "demo", ariaHidden: "true", inert: true }, el("div", { class: "phone" },
      el("div", { class: "status" }, el("span", {}, "18:42"), icon("bars"), icon("wifi"), icon("battery")), face)),
    el("ul", {}, ...rules.map((rule) => el("li", {}, rule))),
    el("footer", {},
      el("p", {}, el("span", {}, "คนในสายคือ AI สิ่งที่คุณพิมพ์จะถูกส่งให้ Google ซึ่งอาจมีคนอ่านและนำไปพัฒนาบริการ ", el("b", {}, "อย่าพิมพ์ข้อมูลจริงของคุณ"), " ในเกมมีบัตรสมมติให้ใช้ เราเก็บแค่ยอดรวมการเล่น ไม่เก็บแชต")),
      el("button", { type: "button", class: "red ring", on: ["click", (event) => { agreed = true; start(event); }] },
        icon("phone"), el("b", {}, "เข้าใจแล้ว"), el("span", {}, "ฉันอายุ 18 ปีขึ้นไป")))));
  if (calm.matches) show(0);
  else play(0);
  page.querySelector("h1").focus({ preventScroll: true });
}

/** เครื่องนี้เคยเล่นหรือยัง จำแค่นี้เพื่อไม่ให้นับคนเดิมซ้ำ เบราว์เซอร์ที่ไม่ให้จำจะถือว่าเคยเล่นแล้ว */
function played(now) {
  try {
    if (now) localStorage.setItem("played", "yes");
    return localStorage.getItem("played") === "yes";
  } catch {
    return true;
  }
}

function choosePage(cast) {
  const pick = (person) => ({ currentTarget: trigger }) =>
    waiting(trigger, trigger.querySelector(".about b"), async () => {
      state = initial(await post("/api/game", { character: person.id, first: !played() }));
      played(true);
      layDesk();
      showStory();
    });
  showPage("choose", el("div", { class: "choose" },
    el("header", {},
      el("h1", { tabIndex: -1 }, "คุณจะเป็นใคร"),
      el("p", {}, el("span", {}, "ทุกคนเพิ่งโดนโกงมา เลือกหนึ่งคนเพื่อเริ่ม"))),
    el("ul", {}, ...cast.map((person) => {
      const card = idCard(person);
      card.setAttribute("aria-hidden", "true");
      return el("li", {}, el("button", { type: "button", on: ["click", pick(person)] },
        place(person.id), card, el("span", { class: "about" },
          el("b", {}, `${person.nick} อายุ ${person.age}`), el("span", {}, person.job), el("span", { class: "line" }, person.line))));
    }))));
  page.querySelector("h1").focus({ preventScroll: true });
}

function goHome() {
  showIntro();
  document.querySelector(".intro .ring").focus({ preventScroll: true });
}

function showIntro() {
  showPage("intro", el("div", { class: "intro" },
    el("h1", { label: "ScamRound" }, el("span", {}, "Scam"), el("span", {}, "Round")),
    el("div", { class: "lead" },
      el("p", { class: "hook" }, el("span", {}, "มีคนโทรมา บอกว่าเป็นตำรวจ")),
      el("p", {}, el("span", {},
        "เขารู้ชื่อคุณ และรู้ว่าคุณเพิ่งแจ้งความ", el("br"),
        "คุยกับเขา เช็กมือถือ แล้วตัดสินว่าจริงหรือปลอม")),
      el("button", { type: "button", class: "red ring", on: ["click", (event) => (agreed ? start(event) : rulesPage())] },
        icon("phone"), el("b", {}, "เริ่มเกม"), el("span", {}, "สายเข้า เบอร์ที่ไม่รู้จัก")),
      agreed ? button("ดูกฎของเกม", rulesPage, "plain") : null,
      el("small", {}, "ใช้ข้อมูลสมมติในเกม ห้ามใส่ข้อมูลจริงของคุณ"))));
}

showIntro();
