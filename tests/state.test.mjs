import test from "node:test";
import assert from "node:assert/strict";
import { canDial, canPay, initial, reduce } from "../app/static/state.js";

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
  let s = run(talking(), ...say("ค่ะ"), replied({ sms: [{ sender: "ธนาคาร", text: "รหัส" }] }));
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
    replied({ sms: [{ sender: "ธนาคาร", text: "รหัส" }] }));
  assert.equal(s.unread, 0);
});

test("things on the desk can be picked up during a call, one at a time", () => {
  let s = run(talking(), { type: "hold", thing: "id" });
  assert.equal(s.held, "id");
  assert.equal(s.phase, "talking");
  s = run(s, { type: "hold", thing: "book" });
  assert.equal(s.held, "book");
  assert.equal(run(s, { type: "hold", thing: "book" }).held, null);
  assert.equal(run(s, { type: "hangup" }).held, null);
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
  let s = run(talking(2), { type: "hangup" }, { type: "verdict", verdict: "fake" });
  assert.equal(s.callIndex, 1);
  assert.equal(s.phase, "ringing");
  s = run(s, { type: "answer" }, { type: "hangup" }, { type: "verdict", verdict: "real" });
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
  const s = run(asked(300, 2), { type: "transfer" }, { type: "hangup" }, { type: "verdict", verdict: "fake" });
  assert.equal(s.balance, 700);
  assert.equal(s.transfer, null);
  assert.deepEqual(s.records.map((r) => r.lost), [300, 0]);
});

test("dialing out hangs up the call and remembers each number once", () => {
  let s = run(talking(), ...say("ค่ะ"), { type: "dial", number: "A" });
  assert.equal(s.phase, "ended");
  assert.equal(s.screen, "dial");
  assert.equal(s.pending, false);
  assert.equal(reduce(s, replied()), s);
  s = run(s, { type: "dialed", number: "A", text: "ไม่มีชื่อนี้" }, { type: "dial", number: "A" });
  assert.equal(s.dial.text, null);
  assert.deepEqual(s.records[0].dialed, ["A"]);
});

test("an answer from another number is ignored, and no answer can be retried", () => {
  let s = run(talking(), { type: "dial", number: "A" });
  assert.equal(reduce(s, { type: "dialed", number: "B", text: "ครับ" }), s);
  s = run(s, { type: "dialed", number: "A", text: null });
  assert.equal(s.dial.failed, true);
  assert.equal(canDial(s), true);
});

test("the player cannot dial out before answering", () => {
  const s = initial(game());
  assert.equal(canDial(s), false);
  assert.equal(run(s, { type: "dial", number: "A" }), s);
});
