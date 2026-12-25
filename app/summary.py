"""รวมผลทั้งเกมเป็นหน้าเฉลย"""

from app.models import CallRecord, CallResult, Game, Summary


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
            )
        )
    return Summary(
        correct=sum(result.correct for result in results),
        calls=results,
        leaks_checked=False,
    )
