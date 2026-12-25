"""เลือกคำตอบของคนที่โทรมา ตอนนี้ใช้บทที่เขียนไว้อย่างเดียว"""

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
    return Reply(text=text, source="script", sms=script.sms.get(turn, []), ended=ended)
