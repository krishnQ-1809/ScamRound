"""รวมผลทั้งเกมเป็นหน้าเฉลย"""

import re

from app import notebook
from app.leak_checker import find_leaks, find_wrong_numbers
from app.models import CallRecord, CallResult, Card, Clue, Game, Jotted, Message, Script, Slip, Summary, Told
from app.officer import NOISES, heard_only


def find_slips(messages: list[Message], card: Card) -> list[Slip]:
    """ข้อความของผู้เล่นที่ให้เลขสำคัญไป ไม่ว่าถูกหรือผิด

    ถ้าเลขจริงหลุดในสายเดียวกันแล้ว ไม่ต้องบอกว่าเคยให้เลขผิด เพราะสุดท้ายเขาได้เลขจริงไป
    """
    said = [message for message in messages if message.role == "player"]
    lost = {name for message in said for name in find_leaks(message.text, card)}
    # เลขที่แบ่งบอกหลายข้อความ AI จดว่าได้ครบ และโค้ดต่อแล้วตรงกับบัตร
    split = {name: found for name in ("national_id", "bank_account", "otp") if name not in lost and (found := notebook.pieces(name, messages, card))}
    parts = {text for texts in split.values() for text in texts}
    lost |= set(split)
    slips = [Slip(text=" … ".join(texts), leaked=[name], wrong=[]) for name, texts in split.items()]
    for message in said:
        leaked = find_leaks(message.text, card)
        wrong = [name for name in find_wrong_numbers(message.text, card) if name not in lost and message.text not in parts]
        if leaked or wrong:
            slips.append(Slip(text=message.text, leaked=leaked, wrong=wrong))
    return slips


def open_notebook(messages: list[Message], card: Card) -> list[Jotted]:
    """สมุดจดของคนโทรทั้งสาย เลขเดิมที่จดหลายครั้งเหลือบรรทัดเดียว เลขที่ AI ลืมจดแต่โค้ดเห็น เติมไว้ท้ายสุด"""
    lines = {}
    for gain in (gain for message in messages for gain in message.got):
        number = gain.kind in notebook.NAMES
        lines[gain.detail if gain.kind == "other" else gain.kind] = Jotted(
            **gain.model_dump(), usable=number and notebook.usable(gain.kind, messages, card)
        )
    for text in notebook.said_by_player(messages):
        for name in find_leaks(text, card):
            lines.setdefault(name, Jotted(kind=name, detail="", usable=True))
    return list(lines.values())


def case_file(messages: list[Message], script: Script) -> list[Told]:
    """เรื่องคดีที่ตำรวจจริงถาม และคำตอบล่าสุดที่เขาจดได้"""
    details = {gain.kind: gain.detail for message in messages for gain in message.got}
    return [Told(name=name, detail=details.get(name, "")) for name in script.brief.asks]


def lines_of(clue: Clue, number: int, heard: list[Message]) -> list[Message]:
    """ประโยคที่มีจุดสังเกตข้อนี้ ประโยคที่ตรงที่สุดอยู่หน้าสุด

    หาจากคำในประโยคก่อน ข้อที่ไม่มีคำให้หา หรือหาไม่เจอ ค่อยเชื่อที่ AI จด
    """
    if written := [message for message in heard if clue.quote in message.text]:
        return written
    noted = [message for message in heard if number in message.notes]
    matched = [message for message in heard if clue.words and re.search(clue.words, message.text)]
    both = [message for message in matched if message in noted]
    return [*both, *(message for message in matched if message not in both)] or noted


def review(messages: list[Message], script: Script) -> tuple[list[Clue], list[str]]:
    """จุดสังเกตที่ผู้เล่นได้ยินจริง และประโยคอื่นที่ปักธงไว้ ถ้า AI เป็นคนพูด ใช้คำพูดของ AI แทนประโยคในบท"""
    said = [message for message in messages if message.role == "officer" and message.text not in NOISES]
    clues, explained = [], []
    for number, clue in enumerate(script.clues, 1):
        if lines := lines_of(clue, number, said[1:]):  # ไม่นับประโยคเปิด
            quote = clue.quote if clue.quote in lines[0].text else lines[0].text
            flagged = any(message.flagged for message in lines)
            clues.append(clue.model_copy(update={"quote": quote, "flagged": flagged}))
            explained += lines
    return clues, [message.text for message in said if message.flagged and message not in explained]


def find_clues(messages: list[Message], script: Script) -> list[Clue]:
    return review(messages, script)[0]


def heard_by_scammer(game: Game, record: CallRecord) -> list[Message]:
    """คำพูดในสาย รวมที่พูดกับพวกเดียวกันตอนโทรไปเช็ก ไม่รวมที่พูดกับสถานีจริงและที่เขาได้ยินไม่ชัด"""
    calls = [record.messages, *(dialed.messages for dialed in record.dials if dialed.number == game.callback)]
    return [message for messages in calls for message in heard_only(messages)]


def tally(game: Game, result: Summary) -> list[str]:
    """ชื่อยอดที่ต้องบวกเมื่อเล่นจบ เป็นยอดรวมล้วน ๆ ไม่มีข้อความหรืออะไรที่บอกว่าใครเล่น

    ข้อมูลที่หลุดนับเกมละครั้ง จะได้เทียบกับจำนวนเกมที่จบได้
    """
    guesses = [f"{call.script.id}:{'right' if one.correct else 'wrong'}" for call, one in zip(game.calls, result.calls, strict=True)]
    leaked = sorted({name for one in result.calls for slip in one.slips for name in slip.leaked})
    return ["finished", *guesses, *([f"leak:{name}" for name in leaked] or ["leak:none"])]


def build(game: Game, records: list[CallRecord]) -> Summary:
    results = []
    for call, record in zip(game.calls, records, strict=True):
        clues, doubted = review(record.messages, call.script)
        results.append(
            CallResult(
                kind=call.script.kind,
                correct=record.verdict == call.script.kind,
                clues=clues,
                doubted=doubted,
                slips=find_slips(heard_by_scammer(game, record), game.persona.card),
                notebook=open_notebook(heard_only(record.messages), game.persona.card),
                told=case_file(record.messages, call.script),
                station_says=call.script.dial["official"],
            )
        )
    return Summary(
        correct=sum(result.correct for result in results),
        calls=results,
    )
