import test from "node:test";
import assert from "node:assert/strict";
import { afterCall, asksForInfo, canDial, canPay, checks, clock, dialMessages, dialedBefore, forgedSms, friendFirst, happened, hasChecked, initial, missed, openBeats, reduce, suggestions } from "../app/static/state.js";

const game = (calls = 1) => ({
  game_id: "g",
  phone: {
    inbox: [{ sender: "ร้านค้า", text: "ลดราคา" }],
    balance: 1000, transactions: [], card: { bank_account: "1234567890" },
  },
  calls: Array.from({ length: calls }, () => ({ caller: "เบอร์แปลก", opener: "สวัสดี" })),
});
const run = (state, ...actions) => actions.reduce(reduce, state);
const talking = (calls) => run(initial(game(calls)), { type: "answer" });
const say = (text) => [{ type: "draft", text }, { type: "send" }];
const replied = (extra = {}) => ({
  type: "replied", callIndex: 0, reply: { text: "ครับ", sms: [], ended: false, ...extra },
});

test("answering starts the call with the opener", () => {
  const s = talking();
  assert.equal(s.phase, "talking");
  assert.equal(s.screen, "phone");
  assert.deepEqual(s.records[0].messages, [{ role: "officer", text: "สวัสดี" }]);
});

test("answers that came from the script are counted", () => {
  const s = run(talking(), ...say("ใครคะ"), replied({ source: "ai" }), ...say("จริงไหม"), replied({ source: "script" }));
  assert.equal(s.records[0].scripted, 1);
  assert.equal(s.records[0].messages.length, 5);
});

test("a second send while waiting does nothing", () => {
  const s = run(talking(), ...say("ใครคะ"));
  assert.equal(s.pending, true);
  assert.equal(reduce(s, { type: "send" }), s);
});

test("empty and overlong text is not sent", () => {
  for (const text of ["", "   ", "ก".repeat(301)]) {
    assert.equal(run(talking(), ...say(text)).pending, false);
  }
});

test("a failed send returns the text and does not use a turn", () => {
  const s = run(talking(), ...say("ใครคะ"), { type: "failed", callIndex: 0 });
  assert.equal(s.draft, "ใครคะ");
  assert.equal(s.records[0].messages.length, 1);
  assert.equal(s.pending, false);
  assert.ok(s.error);
});

test("opening an app keeps the call going", () => {
  const s = run(talking(), { type: "open", screen: "bank" });
  assert.equal(s.phase, "talking");
  assert.equal(s.screen, "bank");
});

test("sms stays unread until its thread is opened", () => {
  let s = run(talking(), ...say("ค่ะ"), replied(), { type: "sms", sms: [{ sender: "ธนาคาร", text: "รหัส" }] });
  assert.equal(s.unread, 1);
  assert.equal(s.inbox[0].sender, "ธนาคาร");
  s = run(s, { type: "open", screen: "messages" });
  assert.equal(s.unread, 1);
  s = run(s, { type: "read", sender: "ร้านค้า" });
  assert.equal(s.unread, 1);
  s = run(s, { type: "read", sender: "ธนาคาร" });
  assert.equal(s.unread, 0);
  assert.equal(s.screen, "thread");
});

test("sms for the thread on screen counts as read", () => {
  const s = run(talking(), ...say("ค่ะ"), { type: "read", sender: "ธนาคาร" },
    replied(), { type: "sms", sms: [{ sender: "ธนาคาร", text: "รหัส" }] });
  assert.equal(s.unread, 0);
});

test("things on the desk can be picked up during a call, one at a time", () => {
  let s = run(talking(), { type: "hold", thing: "id" });
  assert.equal(s.thing, "id");
  assert.equal(s.phase, "talking");
  s = run(s, { type: "hold", thing: "book" });
  assert.equal(s.thing, "book");
  assert.equal(run(s, { type: "hold", thing: "book" }).thing, null);
  assert.equal(run(s, { type: "hangup" }).thing, null);
});

test("a reply after hanging up is ignored", () => {
  const s = run(talking(), ...say("ค่ะ"), { type: "hangup" });
  assert.equal(reduce(s, replied()), s);
});

test("the last reply ends the call", () => {
  const s = run(talking(), ...say("ค่ะ"), replied({ ended: true }));
  assert.equal(s.phase, "ended");
});

test("verdict only counts after the call ends", () => {
  const s = talking();
  assert.equal(reduce(s, { type: "verdict", verdict: "fake" }), s);
});

test("verdict moves to the next call, then to the summary", () => {
  let s = run(talking(2), { type: "hangup" }, { type: "verdict", verdict: "fake" }, { type: "settle", next: [] });
  assert.equal(s.callIndex, 1);
  assert.equal(s.phase, "between"); // เวลาผ่านไปก่อนสายถัดไป
  assert.equal(reduce(s, { type: "answer" }), s);
  assert.equal(clock(s), "19:26");
  s = run(s, { type: "resume" });
  assert.equal(s.phase, "ringing");
  assert.equal(reduce(s, { type: "resume" }), s);
  s = run(s, { type: "answer" }, { type: "hangup" }, { type: "verdict", verdict: "real" }, { type: "settle", next: [] });
  assert.equal(s.phase, "summary");
  assert.deepEqual(s.records.map((r) => r.verdict), ["fake", "real"]);
});

test("the phone starts on the incoming call and other apps can be opened first", () => {
  const s = initial(game());
  assert.equal(s.screen, "incoming");
  assert.equal(run(s, { type: "open", screen: "bank" }).phase, "ringing");
});

test("hanging up shows what can be checked, and the verdict waits until asked for", () => {
  let s = run(talking(), { type: "hangup" });
  assert.equal(s.deciding, false);
  assert.equal(s.screen, "ended");
  s = run(s, { type: "open", screen: "case" }, { type: "decide" });
  assert.equal(s.deciding, true);
  s = run(s, { type: "check" });
  assert.equal(s.deciding, false);
  assert.equal(s.screen, "ended");
});

test("the last reply stays readable before the verdict question", () => {
  const s = run(talking(), ...say("ค่ะ"), replied({ ended: true }));
  assert.equal(s.deciding, false);
  assert.equal(s.screen, "phone");
});

test("the verdict question cannot open during a call", () => {
  const s = talking();
  assert.equal(reduce(s, { type: "decide" }), s);
});

const asked = (amount, calls) => run(talking(calls), ...say("ค่ะ"), replied({ transfer: { after: 3, amount, payee: "นาย ก" } }));

test("a transfer takes the money once and keeps the call going", () => {
  let s = run(asked(300), { type: "transfer" });
  assert.equal(s.phase, "talking");
  assert.equal(s.balance, 700);
  assert.equal(s.records[0].lost, 300);
  assert.equal(s.transactions[0].amount, -300);
  assert.match(s.inbox[0].text, /300\.00.*x-6789.*700\.00/);
  assert.equal(run(s, { type: "transfer" }), s);
});

test("no amount means the whole account", () => {
  const s = run(asked(null), { type: "transfer" });
  assert.equal(s.balance, 0);
  assert.equal(s.records[0].lost, 1000);
});

test("nothing is transferred when nobody asked or the money is not there", () => {
  assert.equal(run(talking(), { type: "transfer" }).balance, 1000);
  const poor = asked(1001);
  assert.equal(canPay(poor), false);
  assert.equal(run(poor, { type: "transfer" }), poor);
});

test("money lost in one call stays lost in the next, and the request is gone", () => {
  const s = run(asked(300, 2), { type: "transfer" }, { type: "hangup" }, { type: "verdict", verdict: "fake" }, { type: "settle", next: [] });
  assert.equal(s.balance, 700);
  assert.equal(s.transfer, null);
  assert.deepEqual(s.records.map((r) => r.lost), [300, 0]);
});

const desk = (text, count = 1, extra = {}) => ({ type: "dialReplied", callIndex: 0, count, reply: { text, source: "ai", ended: false, ...extra } });
const askDesk = (text) => [{ type: "dialDraft", text }, { type: "dialSend" }];

test("dialing out puts the caller on hold and comes back to the same call", () => {
  let s = run(talking(), { type: "draft", text: "ยังพิมพ์ไม่จบ" }, { type: "dial", number: "A" });
  assert.equal(s.phase, "talking");
  assert.equal(s.screen, "dial");
  s = run(s, desk("สวัสดีค่ะ"), ...askDesk("มีชื่อนี้ไหม"), desk("ไม่มีค่ะ"));
  assert.deepEqual(dialMessages(s).map((m) => m.text), ["สวัสดีค่ะ", "มีชื่อนี้ไหม", "ไม่มีค่ะ"]);
  assert.equal(s.records[0].messages.length, 1); // ไม่ปนกับสายหลัก
  s = run(s, { type: "dialEnd" });
  assert.equal(s.screen, "phone");
  assert.equal(s.draft, "ยังพิมพ์ไม่จบ");
  s = run(s, ...say("กลับมาแล้ว"), replied(), ...say("ค่ะ"));
  assert.deepEqual(s.records[0].messages.map((m) => Boolean(m.held)), [false, true, false, false]);
});

test("the caller's answer still arrives while on hold", () => {
  const s = run(talking(), ...say("ค่ะ"), { type: "dial", number: "A" }, replied({ ended: true }));
  assert.equal(s.records[0].messages.length, 3);
  assert.equal(s.phase, "ended");
  assert.equal(s.screen, "dial");
});

test("opening the phone app during a check call shows the check call", () => {
  const s = run(talking(), { type: "dial", number: "A" }, { type: "open", screen: "home" }, { type: "open", screen: "phone" });
  assert.equal(s.screen, "dial");
});

test("a late answer from a check call that was hung up is ignored", () => {
  let s = run(talking(), { type: "dial", number: "A" }, { type: "dialEnd" });
  assert.equal(reduce(s, desk("สวัสดีค่ะ")), s);
  s = run(s, { type: "dial", number: "A" });
  assert.equal(reduce(s, desk("สวัสดีค่ะ", 1)), s);
  assert.equal(dialMessages(run(s, desk("สวัสดีค่ะ", 2))).length, 1);
});

test("a check call that does not connect can be dialed again, and a lost question comes back", () => {
  let s = run(talking(), { type: "dial", number: "A" }, { type: "dialFailed", callIndex: 0, count: 1 });
  assert.equal(s.dial.failed, true);
  assert.equal(canDial(s), true);
  s = run(s, { type: "dial", number: "A" }, desk("สวัสดีค่ะ", 2), ...askDesk("มีไหม"), { type: "dialFailed", callIndex: 0, count: 2 });
  assert.equal(s.dial.draft, "มีไหม");
  assert.equal(dialMessages(s).length, 1);
});

test("the verdict closes the check call", () => {
  const s = run(talking(2), { type: "hangup" }, { type: "check" }, { type: "dial", number: "A" }, { type: "decide" }, { type: "verdict", verdict: "fake" }, { type: "settle", next: [] });
  assert.equal(s.dial, null);
  assert.equal(s.held, false);
  assert.equal(s.callIndex, 1);
});

test("the player cannot dial out before answering", () => {
  const s = initial(game());
  assert.equal(canDial(s), false);
  assert.equal(run(s, { type: "dial", number: "A" }), s);
});

test("words the caller could not hear go back into the box", () => {
  const noise = { type: "replied", callIndex: 0, reply: { text: "ไม่ชัดค่ะ", sms: [], ended: false, source: "noise" } };
  const s = run(talking(), ...say("ใครคะ"), noise);
  assert.equal(s.draft, "ใครคะ");
  assert.equal(s.pending, false);
  assert.equal(s.records[0].scripted, 0);
  assert.equal(run(s, { type: "send" }).draft, "");
  const answered = { type: "dialReplied", callIndex: 0, count: 1 };
  const d = run(talking(), { type: "dial", number: "A" }, desk("สวัสดีค่ะ"), ...askDesk("มีชื่อนี้ไหม"),
    { ...answered, reply: { text: "ไม่ชัดค่ะ", ended: false, source: "noise" } });
  assert.equal(d.dial.draft, "มีชื่อนี้ไหม");
  assert.equal(d.records[0].scripted, 0);
});

test("a second check call carries what was said to that number, and the first call can be read meanwhile", () => {
  let s = run(talking(), { type: "dial", number: "A" }, desk("สวัสดีค่ะ"), ...askDesk("มีชื่อนี้ไหม"), desk("มีค่ะ"));
  assert.deepEqual(dialedBefore(s), []);
  s = run(s, { type: "dialDraft", text: "ชื่ออะไรนะ" }, { type: "open", screen: "past" });
  assert.equal(s.screen, "past");
  s = run(s, { type: "open", screen: "dial" });
  assert.equal(s.dial.draft, "ชื่ออะไรนะ");
  s = run(s, { type: "dialEnd" }, { type: "dial", number: "B" }, { type: "dialEnd" }, { type: "dial", number: "A" });
  assert.deepEqual(dialedBefore(s).map((m) => m.text), ["สวัสดีค่ะ", "มีชื่อนี้ไหม", "มีค่ะ"]);
});

test("suspicious lines can be flagged and unflagged, also while waiting", () => {
  let s = run(talking(), ...say("ใครคะ"), { type: "flag", index: 0 }, { type: "flag", index: 1 });
  assert.deepEqual(s.records[0].messages.map((m) => Boolean(m.flagged)), [true, false]);
  s = run(s, replied(), { type: "flag", index: 0 }, { type: "flag", index: 2 }, { type: "flag", index: 9 });
  assert.deepEqual(s.records[0].messages.map((m) => Boolean(m.flagged)), [false, false, true]);
});

test("after the verdict the player chooses what to do, and quick reports freeze half", () => {
  let s = run(asked(300, 2), { type: "transfer" }, { type: "hangup" }, { type: "verdict", verdict: "real" });
  assert.equal(s.settling, true);
  assert.equal(s.callIndex, 0);
  assert.equal(reduce(s, { type: "verdict", verdict: "fake" }), s); // ตัดสินแล้วเปลี่ยนไม่ได้
  const late = run(s, { type: "settle", next: ["block"] });
  assert.equal(late.records[0].frozen, 0);
  s = run(s, { type: "settle", next: ["bank", "report"] });
  assert.equal(s.records[0].frozen, 150);
  assert.equal(s.balance, late.balance); // อายัดไว้ ยังไม่ได้คืน
  assert.match(s.inbox[0].text, /150\.00/);
  assert.equal(s.callIndex, 1);
});

test("advice after a call fits what happened", () => {
  const what = (extra, kind, leaked = false) => afterCall({ lost: 0, frozen: 0, next: [], ...extra }, kind, leaked).map(([title]) => title).join("|");
  assert.match(what({ next: ["block"] }, "real"), /บล็อกเบอร์ตำรวจจริง/);
  assert.deepEqual(afterCall({ lost: 0, frozen: 0, next: [], dials: [{ number: "S", messages: [{}] }] }, "real", false, "S"), []); // โทรถามไปแล้วระหว่างสาย
  assert.match(what({ lost: 300 }, "fake"), /ควรบล็อก.*เงินออกไปแล้ว/);
  assert.match(what({ lost: 300, frozen: 150, next: ["bank"] }, "fake"), /อายัดไว้ได้ 150/);
  assert.match(what({}, "fake", true), /ข้อมูลหลุดแล้ว/);
  assert.match(what({ next: ["report"] }, "fake", true), /แจ้งหลังข้อมูลหลุด/);
  assert.equal(what({ next: ["block"] }, "fake"), "คุณบล็อกเบอร์ไว้");
  const tones = (extra, kind) => afterCall({ lost: 0, frozen: 0, next: [], ...extra }, kind, false).map(([, , tone]) => tone);
  assert.deepEqual(tones({ next: ["block", "report", "station"] }, "fake"), ["good", "good", "good"]);
  assert.deepEqual(tones({ lost: 300 }, "fake"), ["care", "bad"]);
  assert.deepEqual(tones({ next: ["block"] }, "real"), ["bad"]);
});

const beat = (id, when, after = "", say = id) => ({ id, when, after, say, reply: ["ตอบ"] });
const withFriends = (calls = 1) => {
  const known = game(calls);
  known.phone.station = { phone: "S" };
  const beats = [
    beat("call", "talked"), beat("call_1", "", "call"), beat("call_2", "", "call"), beat("again", "again"),
    beat("money", "money"), beat("money_1", "", "money"), beat("secret", "secret"),
  ];
  known.phone.friends = {
    แม่: { careful: true, beats: [...beats, beat("paid", "paid")] },
    แฟน: { careful: true, beats: [...beats, beat("paid", "paid", "", ""), beat("paid_1", "", "paid")] },
  };
  return run(initial(known), { type: "answer" });
};
const ids = (s, name = "แม่") => openBeats(s, name).map(({ id }) => id);
const ask = (id, name = "แม่") => ({ type: "ask", name, id });
const answered = (text = "ตอบ", name = "แม่") => ({ type: "sms", sms: [{ sender: name, text }], done: name });
const hear = (text, extra = {}) => [...say("ค่ะ"), replied({ text, ...extra })];
const nextCall = [{ type: "hangup" }, { type: "verdict", verdict: "fake" }, { type: "settle", next: [] }, { type: "resume" }, { type: "answer" }];

test("there is nothing to tell a friend before talking to the caller", () => {
  assert.deepEqual(ids(withFriends()), []);
  assert.deepEqual(ids(run(withFriends(), ...say("ใครคะ"))), []); // เขายังไม่ตอบ
  assert.deepEqual(ids(run(withFriends(), ...hear("ครับ"))), ["call"]);
  assert.deepEqual(ids(run(withFriends(), ...hear("ครับ")), "ร้านค้า"), []);
});

test("a chat with a friend goes one step at a time", () => {
  let s = run(withFriends(), ...hear("โอนมาก่อนนะครับ"), ask("money"));
  assert.deepEqual(s.chats, {}); // ข้ามไปเรื่องเงินไม่ได้ ต้องเล่าก่อนว่ามีคนโทรมา
  s = run(s, ask("call"));
  assert.deepEqual(ids(s), []); // แม่กำลังพิมพ์
  s = run(s, { type: "sms", sms: [{ sender: "แม่", text: "ยังพิมพ์อยู่" }] });
  assert.deepEqual(ids(s), []);
  s = run(s, answered());
  assert.deepEqual(ids(s), ["call_1", "call_2"]);
  s = run(s, ask("call_2"), answered());
  assert.deepEqual(ids(s), ["money"]);
  assert.equal(run(s, ask("call_1")), s);
  s = run(s, ask("money"), answered(), ask("money_1"), answered());
  assert.deepEqual(ids(s), []);
  assert.deepEqual(s.records[0].asked, ["แม่"]);
  assert.equal(s.inbox.filter((sms) => sms.mine).length, 4);
});

test("only what the caller really asked for can be told", () => {
  const after = (text, extra) => happened(run(withFriends(), ...hear(text, extra)));
  for (const text of ["ค่าดำเนินการ 300 บาท โอนมาก่อน", "โอนเงินในบัญชีมาให้ตรวจสอบก่อน"]) assert.equal(after(text).money, true, text);
  for (const text of ["ไม่ต้องโอนเงินมานะครับ", "คุณโอนไปวันไหนครับ", "ไม่มีค่าธรรมเนียมครับ"]) assert.equal(after(text).money, false, text);
  assert.equal(after("ครับ", { transfer: { amount: 300, payee: "นาย ก" } }).money, true);
  for (const text of ["บอกเลขบัตรประชาชนมา", "มีรหัส 6 หลักส่งไป อ่านให้ผมฟัง", "ขอเลขบัญชีด้วยครับ"]) assert.equal(after(text).secret, true, text);
  for (const text of ["ไม่ต้องบอกเลขบัตรทางโทรศัพท์", "ไม่ขอ OTP ครับ", "มีเลขบัญชีคนขายไหมครับ"]) assert.equal(after(text).secret, false, text);
  assert.equal(after("บัญชีคุณไปพัวพันคดีฟอกเงิน").accused, true);
});

test("a dial counts once the person who picked up has answered a question", () => {
  const dialed = (number, ...more) => happened(run(withFriends(), { type: "dial", number },
    { type: "dialReplied", callIndex: 0, count: 1, reply: { text: "สวัสดีค่ะ" } }, ...more));
  const talk = [{ type: "dialDraft", text: "มีคนนี้ไหม" }, { type: "dialSend" }, { type: "dialReplied", callIndex: 0, count: 1, reply: { text: "มีค่ะ" } }];
  assert.equal(dialed("S").asked_station, false);
  assert.equal(dialed("S", ...talk).asked_station, true);
  assert.equal(dialed("S", ...talk).their_number, false);
  assert.equal(dialed("X", ...talk).their_number, true);
});

test("in the next call the friend hears about the new caller first", () => {
  let s = run(withFriends(2), ...hear("ครับ"), ask("call"), answered());
  assert.deepEqual(ids(s), ["call_1", "call_2"]);
  s = run(s, ...nextCall);
  assert.deepEqual(ids(s), []); // คำตอบที่ค้างจากสายก่อนไม่ต้องตอบแล้ว
  s = run(s, ...say("ค่ะ"), { ...replied({ text: "โอนมาก่อน" }), callIndex: 1 });
  assert.deepEqual(ids(s), ["again"]);
  s = run(s, ask("again"), answered());
  assert.deepEqual(ids(s), ["money"]);
});

test("after paying, a friend is told, and one of them notices first", () => {
  const owed = { transfer: { amount: 300, payee: "นาย ก" } };
  let s = run(withFriends(2), ...hear("โอนมาก่อน", owed), ask("call"), answered(), ask("call_1"), answered(), ask("money"), answered());
  assert.equal(friendFirst(s), null);
  s = run(s, { type: "transfer" });
  assert.deepEqual(ids(s), ["paid"]); // เลิกเถียงเรื่องจะโอนดีไหม
  assert.deepEqual(friendFirst(s), { name: "แฟน", id: "paid" });
  const sent = s.inbox.length;
  s = run(s, ask("paid", "แฟน"));
  assert.equal(friendFirst(s), null);
  assert.equal(s.inbox.length, sent);
  assert.deepEqual(s.records[0].asked, ["แม่"]);
  s = run(s, answered("เงินไปไหน", "แฟน"));
  assert.deepEqual(ids(s, "แฟน"), ["paid_1"]);
  const secret = run(s, ...hear("ขอเลขบัญชีกับรหัสด้วย"));
  assert.deepEqual(ids(secret), ["paid", "secret"]); // เรื่องใหญ่มาก่อน
  s = run(s, ...nextCall);
  assert.deepEqual(ids(s), ["paid"]); // ยังเล่าทีหลังได้
});

test("a slow search does not replace a newer one", () => {
  const s = run(talking(), { type: "search", query: "ก" }, { type: "search", query: "ข" }, { type: "searched", query: "ก", results: [1] });
  assert.deepEqual(s.search, { query: "ข", results: null });
  assert.deepEqual(run(s, { type: "searched", query: "ข", results: [] }).search.results, []);
});

test("messages keep the time of the call they came in", () => {
  const sms = (text) => ({ type: "sms", sms: [{ sender: "สถานี", text }] });
  let s = run(talking(2), sms("หนึ่ง"), { type: "hangup" }, { type: "verdict", verdict: "fake" }, { type: "settle", next: [] });
  s = run(s, { type: "resume" }, { type: "answer" }, sms("สอง"));
  assert.deepEqual(s.inbox.slice(0, 2).map(({ time }) => time), ["วันนี้ 19:26", "วันนี้ 18:42"]);
});

test("someone close asks who is on the line, from the second call on, if the player has not looked away from it", () => {
  const known = withFriends(2);
  known.game.phone.friends.แม่.beats.unshift(beat("busy", "busy", "", ""));
  const chat = [...hear("ครับ"), ...hear("ครับผม"), ...hear("ได้ครับ")];
  assert.equal(friendFirst(run(known, ...chat)), null); // สายแรกไม่มีใครทัก
  const second = run(known, ...nextCall);
  const later = chat.map((action) => (action.type === "replied" ? { ...action, callIndex: 1 } : action));
  assert.equal(friendFirst(run(second, ...later.slice(0, -hear("").length))), null);
  let s = run(second, ...later);
  assert.deepEqual(friendFirst(s), { name: "แม่", id: "busy" });
  assert.equal(friendFirst(run(second, { type: "open", screen: "bank" }, { type: "open", screen: "phone" }, ...later)), null);
  const told = run(known, ...hear("ครับ"), ask("call"), answered("ตำรวจเหรอ"), ...nextCall, ...later);
  assert.equal(friendFirst(told), null); // แม่รู้เรื่องแล้วตั้งแต่สายแรก
  s = run(s, ask("busy"), answered("คุยกับใครอยู่"));
  assert.equal(friendFirst(s), null);
  assert.deepEqual(ids(s), ["call"]); // ตอบแม่ด้วยการเล่าว่ามีคนโทรมา
  assert.deepEqual(s.records[1].asked, []); // แม่ทักมา ไม่ใช่เราไปปรึกษา
});

test("the summary tells what a call to the station would have revealed", () => {
  const known = withFriends(2);
  const phone = { station: { phone: "S" }, case: { status: "รอนัด" } };
  const truth = { station_says: "ไม่มีชื่อนี้ค่ะ" };
  const about = (s) => missed(s.records[0], truth, phone);
  assert.deepEqual(about(known)[1].length, 2);
  assert.match(about(known)[1][0], /ไม่มีชื่อนี้ค่ะ/);
  assert.equal(hasChecked(known.records[0], "S"), false);
  const looked = run(known, { type: "open", screen: "case" });
  assert.deepEqual([hasChecked(looked.records[0], "S"), about(looked)[1].length], [true, 1]);
  const dialed = run(known, { type: "dial", number: "S" }, { type: "dialReplied", callIndex: 0, count: 1, reply: { text: "สวัสดีค่ะ" } });
  assert.equal(checks(dialed.records[0], "S").station, false); // โทรติดแต่ยังไม่ได้ถาม
  assert.equal(about(run(dialed, { type: "dialDraft", text: "มีชื่อนี้ไหม" }, { type: "dialSend" })), null);
});

test("web pages opened from the search app stack up and go back one at a time", () => {
  let s = run(talking(), { type: "open", screen: "search" }, { type: "search", query: "OTP" }, { type: "searched", query: "OTP", results: [{ title: "ก" }] });
  s = run(s, { type: "visit", page: { title: "ก" } }, { type: "visit", page: { title: "ข" } });
  assert.deepEqual(s.search.trail.map(({ title }) => title), ["ก", "ข"]);
  assert.equal(s.search.query, "OTP");
  assert.equal(run(s, { type: "open", screen: "phone" }, { type: "open", screen: "search" }).search.trail.length, 2);
  s = run(s, { type: "leave" }, { type: "leave" });
  assert.deepEqual(s.search.trail, []);
  assert.deepEqual(s.search.results, [{ title: "ก" }]);
  assert.equal(run(s, { type: "visit", page: {} }, { type: "search", query: "โอน" }).search.trail, undefined);
});

test("search suggestions follow what the caller said, without telling who he is", () => {
  const known = withFriends(2);
  known.game.phone.station.name = "สภ.เมือง";
  known.game.calls.forEach((call) => Object.assign(call, { caller: "0X-XXX-1111", officer: "ดาบตำรวจสมาน" }));
  const queries = (s) => suggestions(s).map(([, query]) => query);
  assert.deepEqual(queries({ ...known, records: initial(known.game).records }), ["0X-XXX-1111", "ตำรวจโทรมา จริงไหม"]); // ยังไม่รับสาย ไม่รู้ชื่อ
  assert.deepEqual(queries(known), ["0X-XXX-1111", "ดาบตำรวจสมาน", "ตำรวจโทรมา จริงไหม"]);
  const asks = queries(run(known, ...hear("ขอเลขบัตรด้วยครับ")));
  assert.deepEqual(asks, queries(run(known, ...hear("ไม่ต้องบอกเลขบัตรครับ"))));
  assert.equal(asks.at(-1), "บอกเลขบัตรได้ไหม");
  assert.deepEqual(queries(run(known, ...hear("เรื่องเงินคืน ขอเลขบัตร แล้วก็รหัส OTP"))).slice(2), ["บอก OTP ได้ไหม", "บอกเลขบัตรได้ไหม"]); // 2 เรื่องล่าสุด
  let s = run(known, { type: "search", query: "0X-XXX-1111" });
  assert.equal(queries(s)[0], ""); // กลับไปหน้าสถานีได้
  assert.equal(run(s, { type: "open", screen: "search", fresh: true }).search, null);
  assert.equal(run(s, ...nextCall).search, null);
});

test("asking when the money was sent is not asking for money", () => {
  const game = { calls: [{ caller: "0X-XXX-1111", officer: "นภา", opener: "สวัสดีค่ะ" }], phone: { station: { name: "สภ.", phone: "0" }, inbox: [], balance: 0, transactions: [] } };
  const heard = (text) => {
    const state = initial(game);
    state.records[0].messages = [{ role: "officer", text }];
    return { money: happened(state).money, chips: suggestions(state).map(([label]) => label) };
  };
  for (const text of ["โอนไปตอนกี่โมงคะ", "โอนเงินไปตอนกี่โมงคะ"]) {
    assert.equal(heard(text).money, false);
    assert.ok(!heard(text).chips.includes("ต้องโอนก่อนไหม"));
  }
  assert.ok(heard("โอนเงินมาก่อนครับ").chips.includes("ต้องโอนก่อนไหม"));
});

test("the ending explains fake SMS that used the station's name", () => {
  const sms = (text, sender = "สภ.ก") => [...say("ค่ะ"), replied({ sms: [{ sender, text }] })];
  const { records } = run(talking(3), ...sms("ของจริง"));
  const [real] = records;
  const [fake] = run(talking(), ...sms("โทรเบอร์นี้"), ...sms("รหัส", "ธนาคาร")).records;
  const quiet = records[1];
  const lines = (list, kinds, index) => forgedSms(list, kinds, index, "สภ.ก")?.[1].join("|") ?? null;

  assert.match(lines([real, fake], ["real", "fake"], 1), /โทรเบอร์นี้.*ห้องเดียวกับ SMS ของตำรวจจริง/);
  assert.doesNotMatch(lines([real, fake], ["real", "fake"], 1), /รหัส/); // SMS ธนาคารไม่ใช่ของปลอม
  assert.doesNotMatch(lines([quiet, fake], ["real", "fake"], 1), /ห้องเดียวกับ/);
  assert.equal(lines([real, fake], ["real", "fake"], 0), null);
  assert.equal(lines([real, quiet], ["real", "fake"], 1), null);
});

test("questions the phone can answer are noticed, from real and fake police alike", () => {
  for (const text of [
    "คุณโอนเงินไปตอนกี่โมงคะ", "คนขายใช้ชื่ออะไรครับ", "คนขายพูดอะไรไว้เป็นอย่างสุดท้ายคะ", "แล้วลุงไปเจอร้านขายปลากัดนี้จากที่ไหนมาล่ะ",
    "ตอนนี้ลุงมีหลักฐานอะไรเก็บไว้บ้างครับ", "ขอเลขบัญชีที่จะรับเงินคืนด้วยครับ", "บอกเลขบัตรประชาชนมา",
  ]) assert.ok(asksForInfo(text), text);
  for (const text of [
    "สวัสดีครับ ผมโทรจากสถานี", "สะดวกมาวันพุธกี่โมงคะ", "ถ้าใครโทรมาขอรหัส OTP อย่าให้นะคะ", "ไม่ต้องส่งเลขบัตรทางโทรศัพท์ค่ะ", "ขอเลื่อนเป็นช่วงบ่ายได้ไหมครับ",
  ]) assert.ok(!asksForInfo(text), text);
});

test("the arrow to the phone shows once, until the player reacts", () => {
  const question = replied({ text: "คนขายใช้ชื่ออะไรครับ" });
  const first = run(talking(2), ...say("ค่ะ"), question);
  assert.equal(talking().pointer, null);
  assert.equal(first.pointer, "on");
  assert.equal(run(first, { type: "sms", sms: [{ sender: "ก", text: "ข" }] }).pointer, "on");
  for (const reaction of [[{ type: "open", screen: "home" }], [{ type: "read", sender: "ร้านค้า" }], say("ไม่รู้"), nextCall]) {
    const after = run(first, ...reaction);
    assert.equal(after.pointer, "used");
    assert.equal(run(after, ...say("ค่ะ"), { ...question, callIndex: after.callIndex }).pointer, "used");
  }
  assert.equal(run(talking(), ...say("ค่ะ"), replied({ text: "คนขายใช้ชื่ออะไรครับ", ended: true })).pointer, null);
});
