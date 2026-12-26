"""เลือกคำตอบของคนที่โทรมา และคนที่รับสายตอนผู้เล่นโทรเช็ก ตอนนี้ใช้บทที่เขียนไว้อย่างเดียว"""

from app.models import Game, Message, Reply

MAX_PLAYER_MESSAGES = 6
MAX_MESSAGE_LENGTH = 300


def reply(game: Game, call_index: int, messages: list[Message]) -> Reply:
    script = game.calls[call_index].script
    turn = sum(message.role == "player" for message in messages)

    text = script.fallback[turn - 1]
    if turn in script.key_lines:
        text = f"{text} {script.key_lines[turn]}"

    ended = turn == MAX_PLAYER_MESSAGES
    asks = script.transfer and turn == script.transfer.after
    return Reply(
        text=text,
        source="script",
        sms=script.sms.get(turn, []),
        transfer=script.transfer if asks else None,
        ended=ended,
    )


def dial(game: Game, call_index: int, number: str) -> str | None:
    """คำตอบจากเบอร์ที่ผู้เล่นโทรไปเช็ก คืน None ถ้าไม่มีเบอร์นี้ในเกม"""
    if number == game.persona.station.phone:
        return game.calls[call_index].script.dial["official"]
    if number == game.callback:  # เบอร์นี้เป็นของโจรคนเดิม แม้จะโทรตอนสายอื่น
        for call in game.calls:
            if "callback" in call.script.dial:
                return call.script.dial["callback"]
    return None
