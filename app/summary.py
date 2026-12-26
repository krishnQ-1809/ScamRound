"""รวมผลทั้งเกมเป็นหน้าเฉลย"""

from app.leak_checker import find_leaks, find_wrong_numbers
from app.models import CallRecord, CallResult, Card, Game, Message, Slip, Summary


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


def build(game: Game, records: list[CallRecord]) -> Summary:
    results = []
    for call, record in zip(game.calls, records, strict=True):
        # ประโยคเปิดเป็นข้อความแรกของตำรวจ จึงไม่นับเป็นคำตอบ
        replies_seen = sum(message.role == "officer" for message in record.messages) - 1
        results.append(
            CallResult(
                kind=call.script.kind,
                correct=record.verdict == call.script.kind,
                clues=[clue for clue in call.script.clues if clue.reply <= replies_seen],
                slips=find_slips(record.messages, game.persona.card),
            )
        )
    return Summary(
        correct=sum(result.correct for result in results),
        calls=results,
    )
