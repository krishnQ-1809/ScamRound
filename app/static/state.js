// สถานะของเกมทั้งหมด ไฟล์นี้ไม่แตะหน้าจอ จึงทดสอบได้โดยไม่ต้องเปิดเบราว์เซอร์

export const MAX_LENGTH = 300;

// สามสายในวันเดียวกัน ห่างกันพอให้ตัวละครกลับไปใช้ชีวิต
const TIMES = ["18:42", "19:26", "20:31"];
export const clock = ({ callIndex }) => TIMES[callIndex] ?? TIMES.at(-1);
export const today = (state) => `วันนี้ ${clock(state)}`;

export function initial(game) {
  return {
    game,
    screen: "incoming",
    deciding: false, // กำลังเปิดหน้าถามว่าจริงหรือปลอม
    settling: false, // ตัดสินแล้ว กำลังเลือกว่าจะทำอะไรต่อ
    chats: {}, // ที่คุยกับคนใกล้ตัวไปแล้ว ชื่อ -> [{ id, call }]
    typing: {}, // ใครกำลังพิมพ์ตอบ
    search: null, // { query, results, trail } results ว่างคือกำลังค้น trail คือหน้าเว็บที่เปิดซ้อนกันอยู่
    phase: "ringing", // ringing → talking → ended → between → สายถัดไป หรือ summary
    callIndex: 0,
    // dials สายที่โทรออก, asked คนที่ไปปรึกษา, looked แอปที่เปิดดู ทั้งหมดนับแยกแต่ละสาย
    records: game.calls.map(() => ({ messages: [], verdict: null, lost: 0, dials: [], scripted: 0, frozen: 0, next: [], asked: [], looked: [], sent: [] })),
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
    pointer: null, // ลูกศรชี้ปุ่มเช็กมือถือ null ยังไม่เคยขึ้น, on กำลังขึ้น, used ขึ้นไปแล้ว ไม่ขึ้นอีก
    thing: null, // ของใกล้ตัวที่หยิบอยู่: "id" หรือ "book"
    summary: null,
  };
}

// ตัดส่วนที่เขาบอกว่าไม่ต้องทำออกก่อน เช่น "ไม่ต้องโอนเงินมา" แล้วค่อยดูว่าเขาขออะไร
const REFUSED = /(ไม่ต้อง|ไม่ขอ|ไม่ได้ขอ|ไม่ให้|ไม่มี|ไม่เคย|อย่า(?!ง)|ห้าม)\S*(\s?(OTP|รหัส)\S*)?/gi;
const SAID = {
  accused: /ฟอกเงิน|พัวพัน/,
  money: /โอน(เงิน)?(ก่อน|มา|\S{0,16}มา(ให้|ก่อน|ตรวจ))|ค่าดำเนินการ|เงินประกัน|ค่าธรรมเนียม/,
  secret: /เลขบัตร|OTP|รหัส(?!คดี|รับแจ้ง)|เลขบัญชี(?!คนขาย|ผู้ขาย|ร้าน|ปลายทาง|ของเขา|ของคนขาย|ที่(คุณ)?โอนไป)/i,
};

// เรื่องที่เกิดขึ้นจริงแล้วในสายนี้ คนใกล้ตัวจะคุยเรื่องไหนได้ขึ้นกับตรงนี้
// เขาถามเรื่องที่หาคำตอบได้ในมือถือ นับเลขสำคัญด้วย ถ้าชี้เฉพาะคำถามของตำรวจจริง ลูกศรจะใบ้คำตอบ
const IN_PHONE = /โอน.{0,30}(กี่โมง|ตอนไหน|เวลาไหน|เมื่อไ)|(ร้าน|เพจ|คนขาย|บัญชี).{0,15}ชื่ออะไร|ชื่อ(ร้าน|เพจ|คนขาย)|(พูด|บอก|ทัก|คุย|ตอบ|พิมพ์|ข้อความ).{0,25}สุดท้าย|หลักฐาน.{0,20}(อะไร|ไหม|บ้าง|หรือเปล่า)|(เจอ|รู้จัก).{0,6}(ร้าน|เพจ|คนขาย)|เปิดดู|ดูใน(มือถือ|แอป|แชต)/;
export function asksForInfo(text) {
  const wanted = text.replace(/(ถ้า|หาก)\S{0,6}ใคร.{0,40}/g, "").replace(REFUSED, ""); // "ถ้าใครขอรหัสอย่าให้" คือคำเตือน
  return IN_PHONE.test(wanted) || SAID.secret.test(wanted);
}
const pointed = ({ pointer }) => (pointer === "on" ? "used" : pointer);

export function happened({ game, records, callIndex, transfer, phase }) {
  const { messages, dials, looked } = records[callIndex];
  const heard = messages.filter(({ role }) => role === "officer").map(({ text }) => text.replace(REFUSED, " "));
  const asked = (name) => heard.some((text) => SAID[name].test(text));
  // คุยกับคนรับสายแล้วจริง ไม่ใช่แค่โทรติด
  const called = (match) => dials.some(({ number, messages: said }) => match(number) && said.some(({ role }) => role === "player") && said.at(-1).role === "officer");
  const station = game.phone.station?.phone;
  return {
    // คุยเพลินครบ 3 รอบ ยังไม่เปิดดูอะไรเลย คนใกล้ตัวจะทักมาให้รู้ว่าเปิดมือถือระหว่างสายได้ สายแรกปล่อยให้คุยไปก่อน
    busy: callIndex > 0 && phase === "talking" && messages.length >= 7 && !looked.length && !dials.length,
    talked: messages.length >= 3, // เขาเปิดสาย เราพูด เขาตอบ
    accused: asked("accused"),
    money: Boolean(transfer) || asked("money"),
    secret: asked("secret"),
    their_number: called((number) => number !== station),
    asked_station: called((number) => number === station),
    paid: records.some(({ lost }) => lost > 0), // เรื่องใหญ่ เล่าทีหลังก็ได้
  };
}

// เรื่องที่เขาเอ่ยถึงในสาย ไม่ว่าจะขอหรือบอกว่าไม่ต้องให้ คำค้นที่ขึ้นจึงไม่ใบ้ว่าเขาเป็นใคร
const TOPICS = [
  [/OTP|รหัส(?!คดี|รับแจ้ง)/gi, "บอก OTP ได้ไหม"],
  [/เลขบัตร|เลขบัญชี/g, "บอกเลขบัตรได้ไหม"],
  [/ฟอกเงิน|พัวพัน|หมาย(จับ|เรียก)|ออกหมาย/g, "พัวพันฟอกเงิน"],
  [/โอน(?!(เงิน)?(ไป|ตอน))|ค่าดำเนินการ|เงินประกัน|เงินคืน/g, "ต้องโอนก่อนไหม"],
];

// คำค้นที่แตะได้เลย คืน [ป้าย, คำค้น] คำค้นว่างคือกลับไปหน้าสถานี
export function suggestions({ game, records, callIndex, search }) {
  const { caller, officer } = game.calls[callIndex];
  const heard = records[callIndex].messages.filter(({ role }) => role === "officer").map(({ text }) => text).join(" ");
  const topics = TOPICS.map(([words, query]) => [[...heard.matchAll(words)].at(-1)?.index ?? -1, query])
    .filter(([at]) => at >= 0).sort(([a], [b]) => b - a).slice(0, 2).map(([, query]) => [query, query]); // 2 เรื่องล่าสุด
  return [
    ...(search ? [[game.phone.station.name, ""]] : []),
    [`เบอร์ ${caller}`, caller],
    ...(heard ? [[officer, officer]] : []),
    ...(topics.length ? topics : [["ตำรวจโทรมา จริงไหม", "ตำรวจโทรมา จริงไหม"]]),
  ];
}

// จังหวะที่ผู้เล่นพูดกับคนนี้ได้ตอนนี้ คุยเรื่องที่ค้างให้จบก่อน แล้วค่อยเล่าเรื่องใหม่
export function openBeats(state, name) {
  const friend = state.game.phone.friends?.[name];
  if (!friend || state.typing[name]) return [];
  const done = (state.chats[name] ?? []).filter(({ id }) => id !== "busy"); // แค่ทักมา ยังไม่รู้เรื่อง
  const last = done.at(-1);
  const now = happened(state);
  const isDone = (id) => done.some((beat) => beat.id === id);
  if (last?.call === state.callIndex && !(last.id === "money" && now.paid)) {
    const answers = friend.beats.filter(({ after }) => after === last.id);
    if (answers.length) return answers;
  }
  const told = (beat) => beat.say && !beat.after && !isDone(beat.id);
  if (!last) return now.talked ? friend.beats.filter(({ id }) => id === "call") : [];
  const later = last.call < state.callIndex && !isDone("again") && friend.beats.some(({ id }) => id === "again");
  const news = friend.beats.filter((beat) => {
    if (!told(beat) || beat.id === "call") return false;
    if (beat.when === "again") return later && now.talked;
    if (later && beat.when !== "paid") return false; // บอกก่อนว่ามีอีกสายโทรมา
    return now[beat.when] && !(beat.when === "money" && now.paid);
  });
  // เรื่องเสียเงินมาก่อน และเล่าทีละไม่เกินสองเรื่อง ที่เหลือค่อยโผล่มาหลังเล่าจบ
  return news.sort((a, b) => (b.when === "paid") - (a.when === "paid")).slice(0, 2);
}

// คนที่ทักมาก่อนเอง เพราะเห็นเรื่องที่เกิดขึ้น คืน { name, id }
export function friendFirst(state) {
  if (state.phase === "summary") return null;
  const now = happened(state);
  for (const [name, { beats }] of Object.entries(state.game.phone.friends ?? {})) {
    const done = state.chats[name] ?? [];
    const beat = beats.find(({ id, say, when }) => !say && now[when] && !done.some((past) => past.id === id)
      && !(when === "busy" && done.length)); // เล่าให้ฟังไปแล้ว ไม่ต้องถามว่าคุยกับใคร
    if (beat && !state.typing[name]) return { name, id: beat.id };
  }
  return null;
}

// สิ่งที่ผู้เล่นใช้เช็กในสายนั้น นอกจากฟังเขาพูด
export function checks({ dials, looked, asked }, station) {
  return {
    station: dials.some(({ number, messages }) => number === station && messages.some(({ role }) => role === "player")),
    case: looked.includes("case"),
    searched: looked.includes("searched"),
    friends: asked,
  };
}
export const hasChecked = (record, station) => {
  const { friends, ...rest } = checks(record, station);
  return friends.length > 0 || Object.values(rest).some(Boolean);
};

// สิ่งที่จะได้รู้ถ้าโทรถามสถานี คืน [อะไร, [เพราะอะไร], ดีไหม] หรือ null ถ้าโทรแล้ว
export function missed(record, { station_says }, { station, case: report }) {
  if (checks(record, station.phone).station || record.next.includes("station")) return null;
  const answer = `ถ้าโทรถามสถานี เขาจะบอกว่า "${station_says}"`;
  return hasChecked(record, station.phone)
    ? ["คุณยังไม่ได้โทรถามสถานี", [answer], "care"]
    : ["คุณตัดสินจากที่ฟังอย่างเดียว", [answer, `ส่วนแอปแจ้งความขึ้นว่า "${report.status}"`], "care"];
}

// SMS ที่ตำรวจปลอมส่งโดยใช้ชื่อสถานี kinds คือเฉลยของแต่ละสาย ไม่มีคืน null
export function forgedSms(records, kinds, index, station) {
  const from = (at) => records[at].sent.filter(({ sender }) => sender === station).map(({ text }) => text);
  const texts = kinds[index] === "fake" ? from(index) : [];
  if (!texts.length) return null;
  const shared = kinds.some((kind, at) => kind === "real" && from(at).length);
  return [`SMS จาก "${station}" ในสายนี้เป็นของปลอม`, [
    ...texts.map((text) => `"${text}"`),
    shared ? "อยู่ห้องเดียวกับ SMS ของตำรวจจริง เพราะมือถือจัดห้องตามชื่อผู้ส่ง และชื่อนี้ปลอมได้"
      : "มือถือจัดห้องข้อความตามชื่อผู้ส่ง แต่ชื่อนี้ปลอมได้ เห็นชื่อสถานีจึงยังไม่ได้แปลว่าจริง",
    "ถ้าไม่แน่ใจ ให้หาเบอร์สถานีเองแล้วโทรถาม อย่าโทรเบอร์ที่มากับ SMS",
  ], "care"];
}

// สิ่งที่ทำหลังตัดสิน เทียบกับเฉลย คืน [ทำอะไร, เพราะอะไร, ดีไหม] ดีไหมคือ good / care / bad
export function afterCall({ lost, frozen, next }, kind, leaked) {
  const did = (name) => next.includes(name);
  const list = [];
  if (kind === "real") {
    if (did("block")) list.push(["คุณบล็อกเบอร์ตำรวจจริง", "เขาจะโทรมาเรื่องคดีไม่ได้ ถ้าไม่แน่ใจให้โทรถามสถานีก่อนบล็อก", "bad"]);
  } else {
    list.push(did("block")
      ? ["คุณบล็อกเบอร์ไว้", "เบอร์นี้โทรมาอีกไม่ได้ แต่เขาเปลี่ยนเบอร์ได้ คราวหน้าก็ยังต้องเช็ก", "good"]
      : ["ควรบล็อกเบอร์นี้", "เขาอาจโทรมาซ้ำอีก", "care"]);
    const told = did("bank") || did("report");
    if (frozen) list.push([`คุณรีบแจ้ง อายัดไว้ได้ ${frozen.toLocaleString("en-US")} บาท`, "ในชีวิตจริงยิ่งแจ้งเร็วยิ่งมีโอกาส แต่ไม่รับประกันว่าจะได้คืน", "good"]);
    else if (told && leaked) list.push(["คุณแจ้งหลังข้อมูลหลุด", "ธนาคารช่วยระงับบัญชีไว้ก่อนได้ เงินจะได้ไม่ออก", "good"]);
    else if (lost || leaked) list.push([lost ? "เงินออกไปแล้วแต่ยังไม่ได้แจ้งใคร" : "ข้อมูลหลุดแล้วแต่ยังไม่ได้แจ้งใคร", "ควรโทรหาธนาคารหรือ 1441 ทันที ทุกนาทีมีผล", "bad"]);
    else if (did("report")) list.push(["คุณแจ้ง 1441", "แจ้งได้แม้ยังไม่เสียอะไร", "good"]);
  }
  if (did("station")) list.push(["คุณโทรยืนยันกับสถานี", "ใช้ได้เสมอ ไม่ว่าคนโทรมาจะจริงหรือปลอม", "good"]);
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

// จดว่าเปิดดูอะไรแล้วในสายนี้
const look = (state, name) => updateRecord(state, ({ looked }) => ({ looked: looked.includes(name) ? looked : [...looked, name] }));
const CALLING = ["phone", "incoming", "dial", "past", "ended"]; // หน้าของสาย ไม่ใช่แอปที่เปิดดู

export function reduce(state, action) {
  switch (action.type) {
    case "resume": // จบช่วงคั่น สายถัดไปเข้า
      return state.phase === "between" ? { ...state, phase: "ringing" } : state;

    case "answer": {
      if (state.phase !== "ringing") return state;
      const { opener } = state.game.calls[state.callIndex];
      return {
        ...state,
        phase: "talking",
        screen: "phone",
        pointer: pointed(state),
        records: addMessage(state, "officer", opener),
      };
    }

    case "open":
      return {
        ...state,
        screen: action.screen === "phone" && state.dial ? "dial" : action.screen,
        pointer: action.screen === "phone" ? state.pointer : pointed(state),
        search: action.fresh ? null : state.search, // กลับไปหน้าสถานี
        records: CALLING.includes(action.screen) ? state.records : look(state, action.screen),
      };

    case "read":
      return {
        ...state,
        screen: "thread",
        thread: action.sender,
        pointer: pointed(state),
        records: look(state, "messages"),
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
        pointer: pointed(state),
        records: addMessage(state, "player", text, state.held ? { held: true } : {}),
        held: false,
        draft: "",
        pending: true,
        error: null,
      };
    }

    case "replied": {
      if (!state.pending || action.callIndex !== state.callIndex) return state;
      const { text, source, act, notes, got, wrote, sms = [], transfer, ended } = action.reply;
      return {
        ...state,
        records: updateRecord(state, ({ messages, scripted, sent }) => ({
          messages: [...messages, { role: "officer", text, act, notes, got, wrote }],
          sent: [...sent, ...sms], // SMS ที่ส่งในสายนี้ ไว้เฉลยตอนจบว่าอันไหนปลอม
          scripted: scripted + (source === "script" ? 1 : 0),
        })),
        draft: source === "noise" && !state.draft ? lastSaid(state.records[state.callIndex].messages) : state.draft,
        pending: false,
        phase: ended ? "ended" : "talking",
        pointer: !state.pointer && !ended && asksForInfo(text) ? "on" : state.pointer,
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

    case "ask": { // เริ่มหนึ่งจังหวะในแชต คำตอบตามมาเป็น sms ทีละข้อความ
      const { name, id } = action;
      const first = friendFirst(state);
      const beat = openBeats(state, name).find((item) => item.id === id);
      if (!beat && !(first?.name === name && first.id === id)) return state;
      const started = {
        ...state,
        chats: { ...state.chats, [name]: [...(state.chats[name] ?? []), { id, call: state.callIndex }] },
        typing: { ...state.typing, [name]: true },
      };
      return beat ? {
        ...started,
        records: updateRecord(state, ({ asked }) => ({ asked: asked.includes(name) ? asked : [...asked, name] })),
        ...withInbox([{ sender: name, text: beat.say, mine: true, time: today(state) }, ...state.inbox]),
      } : started;
    }

    case "search":
      return { ...state, search: { query: action.query, results: null }, records: look(state, "searched") };

    case "visit": { // เปิดหน้าเว็บจากผลค้นหา หรือจากลิงก์ในหน้าเว็บ
      const search = state.search ?? { query: state.game.phone.station.name, results: [{ official: true }] };
      return { ...state, search: { ...search, trail: [...(search.trail ?? []), action.page] }, records: look(state, "read") };
    }

    case "leave":
      return { ...state, search: { ...state.search, trail: state.search.trail.slice(0, -1) } };

    case "searched":
      return state.search?.query === action.query ? { ...state, search: { query: action.query, results: action.results } } : state;

    case "sms": // มาหลังคำพูดครู่หนึ่ง เหมือนข้อความจริง done คือคนที่พิมพ์ครบแล้ว
      return {
        ...state,
        typing: action.done ? { ...state.typing, [action.done]: false } : state.typing,
        ...withInbox([
          ...action.sms.map((item) => ({ ...item, time: today(state), fresh: state.screen !== "thread" || state.thread !== item.sender })),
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
      return { ...state, phase: "ended", pending: false, draft: "", error: null, screen: "ended", thing: null };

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
        transactions: [{ label: `โอนให้ ${payee}`, amount: -amount, time: today(state) }, ...state.transactions],
        transfer: { ...state.transfer, done: amount },
        records: updateRecord(state, ({ lost }) => ({ lost: lost + amount })),
        ...withInbox([{ sender: "ธนาคารสมมติ", text, time: today(state), fresh: true }, ...state.inbox]),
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
      return state.dial ? { ...state, dial: null, screen: state.phase === "ended" ? "ended" : "phone" } : state;

    case "decide":
      return state.phase === "ended" ? { ...state, thing: null, dial: null, deciding: true } : state;

    case "check":
      return { ...state, deciding: false, screen: "ended" };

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
        ? withInbox([{ sender: "ธนาคารสมมติ", text: `รับแจ้งแล้ว อายัดเงินปลายทางไว้ได้ ${baht(frozen)} บาท รอตรวจสอบก่อนคืน`, time: today(state), fresh: true }, ...state.inbox])
        : {};
      const closed = { ...state, ...news, records, settling: false, transfer: null, search: null };
      return last
        ? { ...closed, phase: "summary" }
        : {
            ...closed,
            phase: "between",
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
