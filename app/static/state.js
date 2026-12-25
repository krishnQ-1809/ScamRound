// สถานะของเกมทั้งหมด ไฟล์นี้ไม่แตะหน้าจอ จึงทดสอบได้โดยไม่ต้องเปิดเบราว์เซอร์

export const MAX_TURNS = 6;
export const MAX_LENGTH = 300;

export function initial(game) {
  return {
    game,
    screen: "incoming",
    deciding: false, // กำลังเปิดหน้าถามว่าจริงหรือปลอม
    phase: "ringing", // ringing → talking → ended → (สายถัดไป หรือ summary)
    callIndex: 0,
    records: game.calls.map(() => ({ messages: [], verdict: null })),
    draft: "",
    pending: false,
    error: null,
    inbox: game.phone.inbox,
    unread: 0,
    thread: null, // กำลังอ่านข้อความของใคร
    held: null, // ของใกล้ตัวที่หยิบอยู่: "id" หรือ "book"
    summary: null,
  };
}

export function turnsUsed(state) {
  const { messages } = state.records[state.callIndex];
  return messages.filter((message) => message.role === "player").length;
}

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
      const { text, sms, ended } = action.reply;
      return {
        ...state,
        records: addMessage(state, "officer", text),
        pending: false,
        phase: ended ? "ended" : "talking",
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

    case "decide":
      return state.phase === "ended" ? { ...state, held: null, deciding: true } : state;

    case "check":
      return { ...state, deciding: false, screen: "home" };

    case "verdict": {
      if (state.phase !== "ended") return state;
      const records = updateRecord(state, () => ({ verdict: action.verdict }));
      const last = state.callIndex === state.records.length - 1;
      return last
        ? { ...state, records, deciding: false, phase: "summary" }
        : {
            ...state,
            records,
            deciding: false,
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
