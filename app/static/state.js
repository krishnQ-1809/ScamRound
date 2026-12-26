// สถานะของเกมทั้งหมด ไฟล์นี้ไม่แตะหน้าจอ จึงทดสอบได้โดยไม่ต้องเปิดเบราว์เซอร์

export const MAX_TURNS = 6; // เฉพาะคุยตามบท
export const MAX_LENGTH = 300;

export function initial(game, ai = false) {
  return {
    game,
    ai, // ผู้เล่นเลือกคุยกับ AI
    screen: "incoming",
    deciding: false, // กำลังเปิดหน้าถามว่าจริงหรือปลอม
    phase: "ringing", // ringing → talking → ended → (สายถัดไป หรือ summary)
    callIndex: 0,
    records: game.calls.map(() => ({ messages: [], verdict: null, lost: 0, dialed: [], scripted: 0 })),
    draft: "",
    pending: false,
    error: null,
    inbox: game.phone.inbox,
    unread: 0,
    thread: null, // กำลังอ่านข้อความของใคร
    balance: game.phone.balance,
    transactions: game.phone.transactions,
    transfer: null, // คำขอโอนเงินของสายนี้ done คือโอนไปแล้ว
    dial: null, // เบอร์ที่กำลังโทรเช็ก และคำตอบ
    held: null, // ของใกล้ตัวที่หยิบอยู่: "id" หรือ "book"
    summary: null,
  };
}

export function turnsUsed(state) {
  const { messages } = state.records[state.callIndex];
  return messages.filter((message) => message.role === "player").length;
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

function addMessage(state, role, text) {
  return updateRecord(state, (record) => ({ messages: [...record.messages, { role, text }] }));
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
      return { ...state, screen: action.screen };

    case "read":
      return {
        ...state,
        screen: "thread",
        thread: action.sender,
        ...withInbox(state.inbox.map((sms) => (sms.sender === action.sender ? { ...sms, fresh: false } : sms))),
      };

    case "hold": // หยิบของขึ้นมา หยิบซ้ำคือวางลง
      return { ...state, held: state.held === action.thing ? null : action.thing };

    case "draft":
      return { ...state, draft: action.text, error: null };

    case "send": {
      const text = state.draft.trim();
      if (state.phase !== "talking" || state.pending) return state;
      if (!text || text.length > MAX_LENGTH) return state;
      return {
        ...state,
        records: addMessage(state, "player", text),
        draft: "",
        pending: true,
        error: null,
      };
    }

    case "replied": {
      if (!state.pending || action.callIndex !== state.callIndex) return state;
      const { text, source, act, notes, sms, transfer, ended } = action.reply;
      return {
        ...state,
        records: updateRecord(state, ({ messages, scripted }) => ({
          messages: [...messages, { role: "officer", text, act, notes }],
          scripted: scripted + (source === "script" ? 1 : 0),
        })),
        pending: false,
        phase: ended ? "ended" : "talking",
        transfer: transfer ?? state.transfer,
        ...withInbox([
          ...sms.map((item) => ({ ...item, fresh: state.screen !== "thread" || state.thread !== item.sender })),
          ...state.inbox,
        ]),
      };
    }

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
      return { ...state, phase: "ended", pending: false, draft: "", error: null, screen: "phone", held: null, deciding: true };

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

    case "dial": { // โทรออกได้ทีละสาย สายเดิมจึงวางไปเอง
      if (!canDial(state)) return state;
      const { number } = action;
      return {
        ...state,
        phase: "ended",
        pending: false,
        draft: "",
        error: null,
        held: null,
        deciding: false,
        screen: "dial",
        dial: { number, text: null, failed: false },
        records: updateRecord(state, ({ dialed }) => ({ dialed: [...new Set([...dialed, number])] })),
      };
    }

    case "dialed": // text ว่าง = โทรไม่ติด
      if (!state.dial || state.dial.number !== action.number) return state;
      return { ...state, dial: { ...state.dial, text: action.text, failed: !action.text } };

    case "decide":
      return state.phase === "ended" ? { ...state, held: null, deciding: true } : state;

    case "check":
      return { ...state, deciding: false, screen: "home" };

    case "verdict": {
      if (state.phase !== "ended") return state;
      const records = updateRecord(state, () => ({ verdict: action.verdict }));
      const last = state.callIndex === state.records.length - 1;
      const closed = { ...state, records, deciding: false, transfer: null, dial: null };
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
