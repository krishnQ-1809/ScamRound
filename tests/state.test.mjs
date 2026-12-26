import test from "node:test";
import assert from "node:assert/strict";
import { afterCall, canDial, canPay, dialMessages, dialedBefore, initial, reduce, topicsLeft } from "../app/static/state.js";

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
  assert.equal(initial(game(), true).ai, true);
  assert.equal(initial(game()).ai, false);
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
  assert.equal(s.phase, "ringing");
  s = run(s, { type: "answer" }, { type: "hangup" }, { type: "verdict", verdict: "real" }, { type: "settle", next: [] });
  assert.equal(s.phase, "summary");
  assert.deepEqual(s.records.map((r) => r.verdict), ["fake", "real"]);
});

test("the phone starts on the incoming call and other apps can be opened first", () => {
  const s = initial(game());
  assert.equal(s.screen, "incoming");
  assert.equal(run(s, { type: "open", screen: "bank" }).phase, "ringing");
});

test("hanging up asks for a verdict, and the player may check the phone first", () => {
  let s = run(talking(), { type: "hangup" });
  assert.equal(s.deciding, true);
  s = run(s, { type: "check" });
  assert.equal(s.deciding, false);
  assert.equal(s.screen, "home");
  assert.equal(run(s, { type: "decide" }).deciding, true);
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
  assert.match(what({ next: ["block"] }, "real"), /บล็อกเบอร์ตำรวจจริง.*ควรโทรยืนยัน/);
  assert.deepEqual(afterCall({ lost: 0, frozen: 0, next: [], dials: [{ number: "S", messages: [{}] }] }, "real", false, "S"), []); // โทรถามไปแล้วระหว่างสาย
  assert.match(what({ lost: 300 }, "fake"), /ควรบล็อก.*เงินออกไปแล้ว/);
  assert.match(what({ lost: 300, frozen: 150, next: ["bank"] }, "fake"), /อายัดไว้ได้ 150/);
  assert.match(what({}, "fake", true), /ข้อมูลหลุดแล้ว/);
  assert.match(what({ next: ["report"] }, "fake", true), /แจ้งหลังข้อมูลหลุด/);
  assert.equal(what({ next: ["block"] }, "fake"), "คุณบล็อกเบอร์ไว้");
});

test("friends can be asked once about each thing, after the first call is answered", () => {
  const known = game();
  known.phone.friends = { แม่: { careful: true, call: "ก", money: "ข", secret: "ค" } };
  let s = initial(known);
  assert.deepEqual(topicsLeft(s, "แม่"), []);
  s = run(s, { type: "answer" }, { type: "ask", name: "แม่", topic: "money" }, { type: "ask", name: "แม่", topic: "money" });
  assert.deepEqual(topicsLeft(s, "แม่"), ["call", "secret"]);
  assert.deepEqual(topicsLeft(s, "ร้านค้า"), []);
  assert.equal(s.inbox.filter((sms) => sms.mine).length, 1);
  assert.deepEqual(s.records[0].asked, ["แม่"]);
});

test("a slow search does not replace a newer one", () => {
  const s = run(talking(), { type: "search", query: "ก" }, { type: "search", query: "ข" }, { type: "searched", query: "ก", results: [1] });
  assert.deepEqual(s.search, { query: "ข", results: null });
  assert.deepEqual(run(s, { type: "searched", query: "ข", results: [] }).search.results, []);
});
