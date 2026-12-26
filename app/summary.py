"""รวมผลทั้งเกมเป็นหน้าเฉลย"""

import re

from app.leak_checker import find_leaks, find_wrong_numbers
from app.models import CallRecord, CallResult, Card, Clue, Game, Message, Script, Slip, Summary
from app.officer import heard_only


def find_slips(messages: list[Message], card: Card) -> list[Slip]:
    """ข้อความของผู้เล่นที่ให้เลขสำคัญไป ไม่ว่าถูกหรือผิด"""
    slips = []
    for message in messages:
        if message.role != "player":
            continue
        leaked = find_leaks(message.text, card)
        wrong = find_wrong_numbers(message.text, card)
        if leaked or wrong:
            slips.append(Slip(text=message.text, leaked=leaked, wrong=wrong))
    return slips


def find_clues(messages: list[Message], script: Script) -> list[Clue]:
    """จุดสังเกตที่ผู้เล่นได้ยินจริง ถ้า AI เป็นคนพูด ใช้คำพูดของ AI แทนประโยคในบท

    หาจากคำในประโยคก่อน ข้อที่ไม่มีคำให้หา หรือหาไม่เจอ ค่อยเชื่อที่ AI จด
    """
    heard = [message for message in messages if message.role == "officer"][1:]  # ไม่นับประโยคเปิด
    clues = []
    for number, clue in enumerate(script.clues, 1):
        noted = [message.text for message in heard if number in message.notes]
        matched = [message.text for message in heard if clue.words and re.search(clue.words, message.text)]
        if any(clue.quote in message.text for message in heard):
            clues.append(clue)
        elif found := [text for text in matched if text in noted] or matched or noted:
            clues.append(clue.model_copy(update={"quote": found[0]}))
    return clues


def heard_by_scammer(game: Game, record: CallRecord) -> list[Message]:
    """คำพูดในสาย รวมที่พูดกับพวกเดียวกันตอนโทรไปเช็ก ไม่รวมที่พูดกับสถานีจริงและที่เขาได้ยินไม่ชัด"""
    calls = [record.messages, *(dialed.messages for dialed in record.dials if dialed.number == game.callback)]
    return [message for messages in calls for message in heard_only(messages)]


def build(game: Game, records: list[CallRecord]) -> Summary:
    results = []
    for call, record in zip(game.calls, records, strict=True):
        results.append(
            CallResult(
                kind=call.script.kind,
                correct=record.verdict == call.script.kind,
                clues=find_clues(record.messages, call.script),
                slips=find_slips(heard_by_scammer(game, record), game.persona.card),
            )
        )
    return Summary(
        correct=sum(result.correct for result in results),
        calls=results,
    )
