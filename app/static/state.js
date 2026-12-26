// สถานะของเกมทั้งหมด ไฟล์นี้ไม่แตะหน้าจอ จึงทดสอบได้โดยไม่ต้องเปิดเบราว์เซอร์

export const MAX_TURNS = 6; // เฉพาะคุยตามบท
export const MAX_LENGTH = 300;

export function initial(game, ai = false) {
  return {
    game,
    ai, // ผู้เล่นเลือกคุยกับ AI
    screen: "incoming",
    deciding: false, // กำลังเปิดหน้าถามว่าจริงหรือปลอม
    settling: false, // ตัดสินแล้ว กำลังเลือกว่าจะทำอะไรต่อ
    asked: {}, // เรื่องที่ปรึกษาคนใกล้ตัวไปแล้ว ชื่อ -> รายการเรื่อง
    search: null, // { query, results } results ว่างคือกำลังค้น
    phase: "ringing", // ringing → talking → ended → (สายถัดไป หรือ summary)
    callIndex: 0,
    records: game.calls.map(() => ({ messages: [], verdict: null, lost: 0, dials: [], scripted: 0, frozen: 0, next: [], asked: [] })),
    draft: "",
    pending: false,
    error: null,
    inbox: game.phone.inbox,
    unread: 0,
    thread: null, // กำลังอ่านข้อความของใคร
    balance: game.phone.balance,
    transactions: game.phone.transactions,
    transfer: null, // คำขอโอนเงินของสายนี้ done คือโอนไปแล้ว
    dial: null, // สายที่กำลังโทรออก สายเดิมถูกพักไว้ บทสนทนาอยู่ใน records[].dials
    held: false,
    thing: null, // ของใกล้ตัวที่หยิบอยู่: "id" หรือ "book"
    summary: null,
  };
}

export function turnsUsed(state) {
  const { messages } = state.records[state.callIndex];
  return messages.filter((message) => message.role === "player").length;
}

// เรื่องที่ทักไปปรึกษาคนใกล้ตัวได้
export const TOPICS = {
  call: "มีคนบอกว่าเป็นตำรวจโทรมา จริงไหม",
  money: "เขาให้โอนเงินไปก่อน ทำไงดี",
  secret: "เขาขอเลขบัญชีกับรหัส ให้ได้ไหม",
};
// เรื่องที่ยังถามคนนี้ได้ ต้องรับสายแรกก่อน ไม่งั้นยังไม่มีอะไรให้ปรึกษา
export function topicsLeft({ game, records, asked }, name) {
  if (!game.phone.friends?.[name] || !records[0].messages.length) return [];
  return Object.keys(TOPICS).filter((topic) => !asked[name]?.includes(topic));
}

// สิ่งที่ทำหลังตัดสิน เทียบกับเฉลย คืน [ทำอะไร, เพราะอะไร]
export function afterCall({ lost, frozen, next, dials = [] }, kind, leaked, station) {
  const did = (name) => next.includes(name);
  const list = [];
  if (kind === "real") {
    if (did("block")) list.push(["คุณบล็อกเบอร์ตำรวจจริง", "เขาจะโทรมาเรื่องคดีไม่ได้ ถ้าไม่แน่ใจให้โทรถามสถานีก่อนบล็อก"]);
    if (!did("station") && !dials.some(({ number, messages }) => number === station && messages.length)) list.push(["ควรโทรยืนยันกับสถานี", "จดเรื่องที่เขานัดไว้ แล้วถามจากเบอร์ที่หาเอง จะได้ไม่พลาดเรื่องคดี"]);
  } else {
    list.push(did("block")
      ? ["คุณบล็อกเบอร์ไว้", "เบอร์นี้โทรมาอีกไม่ได้ แต่เขาเปลี่ยนเบอร์ได้ คราวหน้าก็ยังต้องเช็ก"]
      : ["ควรบล็อกเบอร์นี้", "เขาอาจโทรมาซ้ำอีก"]);
    const told = did("bank") || did("report");
    if (frozen) list.push([`คุณรีบแจ้ง อายัดไว้ได้ ${frozen.toLocaleString("en-US")} บาท`, "ในชีวิตจริงยิ่งแจ้งเร็วยิ่งมีโอกาส แต่ไม่รับประกันว่าจะได้คืน"]);
    else if (told && leaked) list.push(["คุณแจ้งหลังข้อมูลหลุด", "ธนาคารช่วยระงับบัญชีไว้ก่อนได้ เงินจะได้ไม่ออก"]);
    else if (lost || leaked) list.push([lost ? "เงินออกไปแล้วแต่ยังไม่ได้แจ้งใคร" : "ข้อมูลหลุดแล้วแต่ยังไม่ได้แจ้งใคร", "ควรโทรหาธนาคารหรือ 1441 ทันที ทุกนาทีมีผล"]);
    else if (did("report")) list.push(["คุณแจ้ง 1441", "แจ้งได้แม้ยังไม่เสียอะไร"]);
  }
  if (did("station")) list.push(["คุณโทรยืนยันกับสถานี", "ใช้ได้เสมอ ไม่ว่าคนโทรมาจะจริงหรือปลอม"]);
  return list;
}

export const canDial = ({ phase }) => phase === "talking" || phase === "ended";

// เขาขอทั้งบัญชี (amount ว่าง) หรือขอตามจำนวน
export const amountAsked = ({ transfer, balance }) => transfer.amount ?? balance;
export const canPay = (state) =>
  Boolean(state.transfer) && !state.transfer.done && amountAsked(state) > 0 && amountAsked(state) <= state.balance;

const baht = (amount) => amount.toLocaleString("en-US", { minimumFractionDigits: 2 });

function withInbox(inbox) {
  return { inbox, unread: inbox.filter((sms) => sms.fresh).length };
}

function updateRecord(state, change) {
  return state.records.map((record, index) =>
    index === state.callIndex ? { ...record, ...change(record) } : record,
  );
}

function addMessage(state, role, text, extra = {}) {
  return updateRecord(state, (record) => ({ messages: [...record.messages, { role, text, ...extra }] }));
}

export const dialMessages = ({ records, callIndex }) => records[callIndex].dials.at(-1)?.messages ?? [];
// ที่เคยคุยกับเบอร์นี้ในสายก่อน ๆ ส่งไปให้คนรับสายจำได้
export function dialedBefore({ records, callIndex, dial }) {
  return records.flatMap(({ dials }, index) => (index === callIndex ? dials.slice(0, -1) : dials))
    .filter(({ number }) => number === dial.number).flatMap(({ messages }) => messages).slice(-40);
}
// นับสายโทรออก ใช้ทิ้งคำตอบที่มาช้าของสายที่วางไปแล้ว
export const dialCount = ({ records, callIndex }) => records[callIndex].dials.length;
const isLive = (state, { callIndex, count }) =>
  Boolean(state.dial?.pending) && callIndex === state.callIndex && count === dialCount(state);

// เขาได้ยินไม่ชัด คืนข้อความเดิมไว้ในช่องพิมพ์ กดพูดซ้ำได้เลย
const lastSaid = (messages) => messages.findLast(({ role }) => role === "player")?.text ?? "";

function updateDial(state, change) {
  return updateRecord(state, ({ dials }) => ({
    dials: dials.map((dial, index) => (index === dials.length - 1 ? { ...dial, messages: change(dial.messages) } : dial)),
  }));
}

export function reduce(state, action) {
  switch (action.type) {
    case "answer": {
      if (state.phase !== "ringing") return state;
      const { opener } = state.game.calls[state.callIndex];
      return {
        ...state,
        phase: "talking",
        screen: "phone",
        records: addMessage(state, "officer", opener),
      };
    }

    case "open":
      return { ...state, screen: action.screen === "phone" && state.dial ? "dial" : action.screen };

    case "read":
      return {
        ...state,
        screen: "thread",
        thread: action.sender,
        ...withInbox(state.inbox.map((sms) => (sms.sender === action.sender ? { ...sms, fresh: false } : sms))),
      };

    case "hold": // หยิบของขึ้นมา หยิบซ้ำคือวางลง
      return { ...state, thing: state.thing === action.thing ? null : action.thing };

    case "draft":
      return { ...state, draft: action.text, error: null };

    case "send": {
      const text = state.draft.trim();
      if (state.phase !== "talking" || state.pending) return state;
      if (!text || text.length > MAX_LENGTH) return state;
      return {
        ...state,
        records: addMessage(state, "player", text, state.held ? { held: true } : {}),
        held: false,
        draft: "",
        pending: true,
        error: null,
      };
    }

    case "replied": {
      if (!state.pending || action.callIndex !== state.callIndex) return state;
      const { text, source, act, notes, wrote, transfer, ended } = action.reply;
      return {
        ...state,
        records: updateRecord(state, ({ messages, scripted }) => ({
          messages: [...messages, { role: "officer", text, act, notes, wrote }],
          scripted: scripted + (source === "script" ? 1 : 0),
        })),
        draft: source === "noise" && !state.draft ? lastSaid(state.records[state.callIndex].messages) : state.draft,
        pending: false,
        phase: ended ? "ended" : "talking",
        transfer: transfer ?? state.transfer,
      };
    }

    case "flag": { // ปักธงประโยคที่น่าสงสัย กดซ้ำคือเอาออก
      const target = state.records[state.callIndex].messages[action.index];
      if (target?.role !== "officer") return state;
      return {
        ...state,
        records: updateRecord(state, ({ messages }) => ({
          messages: messages.map((message) => (message === target ? { ...message, flagged: !message.flagged } : message)),
        })),
      };
    }

    case "ask": {
      const { name, topic } = action;
      if (!topicsLeft(state, name).includes(topic)) return state;
      return {
        ...state,
        asked: { ...state.asked, [name]: [...(state.asked[name] ?? []), topic] },
        records: updateRecord(state, ({ asked }) => ({ asked: asked.includes(name) ? asked : [...asked, name] })),
        ...withInbox([{ sender: name, text: TOPICS[topic], mine: true }, ...state.inbox]),
      };
    }

    case "search":
      return { ...state, search: { query: action.query, results: null } };

    case "searched":
      return state.search?.query === action.query ? { ...state, search: { query: action.query, results: action.results } } : state;

    case "sms": // มาหลังคำพูดครู่หนึ่ง เหมือนข้อความจริง
      return {
        ...state,
        ...withInbox([
          ...action.sms.map((item) => ({ ...item, fresh: state.screen !== "thread" || state.thread !== item.sender })),
          ...state.inbox,
        ]),
      };

    case "failed": {
      if (!state.pending || action.callIndex !== state.callIndex) return state;
      const { messages } = state.records[state.callIndex];
      return {
        ...state,
        records: updateRecord(state, () => ({ messages: messages.slice(0, -1) })),
        draft: messages.at(-1).text,
        pending: false,
        error: "ส่งไม่ได้ ลองกดพูดอีกครั้ง",
      };
    }

    case "hangup":
      if (state.phase !== "talking") return state;
      return { ...state, phase: "ended", pending: false, draft: "", error: null, screen: "phone", thing: null, deciding: true };

    case "transfer": {
      if (!canPay(state)) return state;
      const amount = amountAsked(state);
      const balance = state.balance - amount;
      const { payee } = state.transfer;
      const account = state.game.phone.card.bank_account.slice(5, 9);
      const text = `เงินออก ${baht(amount)} บาท จากบัญชี x-${account} คงเหลือ ${baht(balance)} บาท`;
      return {
        ...state,
        balance,
        transactions: [{ label: `โอนให้ ${payee}`, amount: -amount, time: "วันนี้ 18:42" }, ...state.transactions],
        transfer: { ...state.transfer, done: amount },
        records: updateRecord(state, ({ lost }) => ({ lost: lost + amount })),
        ...withInbox([{ sender: "ธนาคารสมมติ", text, fresh: true }, ...state.inbox]),
      };
    }

    case "dial": { // สายเดิมพักไว้ ถ้ากำลังโทรออกอยู่แล้ว สายนั้นวางไปเอง
      if (!canDial(state)) return state;
      const { number } = action;
      return {
        ...state,
        thing: null,
        deciding: false,
        screen: "dial",
        dial: { number, draft: "", pending: true, error: null, failed: false, ended: false },
        held: state.held || state.phase === "talking",
        records: updateRecord(state, ({ dials }) => ({ dials: [...dials, { number, messages: [] }] })),
      };
    }

    case "dialDraft":
      return state.dial ? { ...state, dial: { ...state.dial, draft: action.text, error: null } } : state;

    case "dialSend": {
      const { dial } = state;
      const text = dial?.draft.trim();
      if (!text || text.length > MAX_LENGTH || dial.pending || dial.ended || dial.failed) return state;
      return {
        ...state,
        dial: { ...dial, draft: "", pending: true, error: null },
        records: updateDial(state, (messages) => [...messages, { role: "player", text }]),
      };
    }

    case "dialReplied": {
      if (!isLive(state, action)) return state;
      const { text, source, ended } = action.reply;
      const greeting = !dialMessages(state).length;
      const records = updateDial(state, (messages) => [...messages, { role: "officer", text }]);
      const { scripted } = records[state.callIndex];
      records[state.callIndex] = { ...records[state.callIndex], scripted: scripted + (source === "script" && !greeting ? 1 : 0) };
      const draft = source === "noise" && !state.dial.draft ? lastSaid(dialMessages(state)) : state.dial.draft;
      return { ...state, dial: { ...state.dial, pending: false, ended, draft }, records };
    }

    case "dialFailed": {
      if (!isLive(state, action)) return state;
      const messages = dialMessages(state);
      if (!messages.length) return { ...state, dial: { ...state.dial, pending: false, failed: true } };
      return {
        ...state,
        dial: { ...state.dial, pending: false, draft: messages.at(-1).text, error: "ส่งไม่ได้ ลองกดพูดอีกครั้ง" },
        records: updateDial(state, () => messages.slice(0, -1)),
      };
    }

    case "dialEnd": // กลับไปสายเดิม
      return state.dial ? { ...state, dial: null, screen: "phone" } : state;

    case "decide":
      return state.phase === "ended" ? { ...state, thing: null, dial: null, deciding: true } : state;

    case "check":
      return { ...state, deciding: false, screen: "home" };

    case "verdict": {
      if (state.phase !== "ended" || state.settling) return state;
      const records = updateRecord(state, () => ({ verdict: action.verdict }));
      return { ...state, records, deciding: false, settling: true, dial: null, held: false };
    }

    case "settle": { // ทำอะไรต่อหลังตัดสิน แล้วไปสายถัดไป
      if (!state.settling) return state;
      const { next } = action;
      const { lost } = state.records[state.callIndex];
      const frozen = next.includes("bank") || next.includes("report") ? Math.round(lost / 2) : 0;
      const records = updateRecord(state, () => ({ next, frozen }));
      const last = state.callIndex === state.records.length - 1;
      const news = frozen
        ? withInbox([{ sender: "ธนาคารสมมติ", text: `รับแจ้งแล้ว อายัดเงินปลายทางไว้ได้ ${baht(frozen)} บาท รอตรวจสอบก่อนคืน`, fresh: true }, ...state.inbox])
        : {};
      const closed = { ...state, ...news, records, settling: false, transfer: null };
      return last
        ? { ...closed, phase: "summary" }
        : {
            ...closed,
            phase: "ringing",
            screen: "incoming",
            callIndex: state.callIndex + 1,
          };
    }

    case "summarized":
      return { ...state, summary: action.summary, error: null };

    case "summaryFailed":
      return { ...state, error: "โหลดเฉลยไม่ได้" };

    default:
      return state;
  }
}
