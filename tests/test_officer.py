from app.games import ALL_GAMES
from app.models import Message
from app.officer import reply

GAME = next(iter(ALL_GAMES.values()))
SCRIPT = GAME.calls[0].script


def talk(count: int) -> list[Message]:
    messages = [Message(role="officer", text=SCRIPT.opener)]
    for n in range(count):
        messages.append(Message(role="player", text=f"ข้อความ {n + 1}"))
        if n < count - 1:
            messages.append(Message(role="officer", text="..."))
    return messages


def test_reply_follows_script_order():
    for n in range(1, 7):
        answer = reply(GAME, 0, talk(n))
        assert answer.source == "script"
        assert answer.text.startswith(SCRIPT.fallback[n - 1])


def test_key_lines_end_replies_one_and_three():
    for n in (1, 3):
        assert reply(GAME, 0, talk(n)).text.endswith(SCRIPT.key_lines[n])


def test_only_sixth_reply_ends_call():
    assert [reply(GAME, 0, talk(n)).ended for n in range(1, 7)] == [False] * 5 + [True]


def test_otp_sms_uses_card_number():
    texts = [sms.text for n in range(1, 7) for sms in reply(GAME, 0, talk(n)).sms]
    assert any(GAME.persona.card.otp in text for text in texts)
    assert not any("{" in text for text in texts)


def test_script_is_complete():
    assert len(SCRIPT.fallback) == 6
    for clue in SCRIPT.clues:
        assert clue.quote in SCRIPT.key_lines[clue.reply]


def test_card_id_has_wrong_check_digit():
    nid = GAME.persona.card.national_id
    check = (11 - sum(int(d) * (13 - i) for i, d in enumerate(nid[:12])) % 11) % 10
    assert len(nid) == 13 and check != int(nid[12])
