import re
from pathlib import Path

import pytest

from app.games import ALL_GAMES
from app.models import Message
from app.officer import reply

STATIC = Path(__file__).parent.parent / "app/static"
FACES = (STATIC / "faces.svg").read_text(encoding="utf-8")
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


@pytest.mark.parametrize("game", ALL_GAMES.values(), ids=ALL_GAMES)
def test_script_is_complete(game):
    script = game.calls[0].script
    assert len(script.fallback) == 6
    for clue in script.clues:
        assert clue.quote in script.key_lines[clue.reply]
    assert "{" not in "".join([script.opener, *script.fallback, *script.key_lines.values()])
    assert game.persona.call_name in script.opener
    assert f"{game.persona.lost:,}" in script.key_lines[1]


@pytest.mark.parametrize("game", ALL_GAMES.values(), ids=ALL_GAMES)
def test_card_id_has_wrong_check_digit(game):
    nid = game.persona.card.national_id
    check = (11 - sum(int(d) * (13 - i) for i, d in enumerate(nid[:12])) % 11) % 10
    assert len(nid) == 13 and nid.isdigit() and check != int(nid[12])


@pytest.mark.parametrize("game", ALL_GAMES.values(), ids=ALL_GAMES)
def test_character_details_agree(game):
    person = game.persona
    amount = f"{person.lost:,}"
    assert len(person.card.bank_account) == 10 and len(person.card.otp) == 6
    assert person.transactions[0].amount == -person.lost
    assert amount in person.case.title and amount in "".join(person.story)
    assert any(f"{person.balance:,}.00" in sms.text for sms in person.inbox)
    assert person.fee <= person.balance  # มีเงินพอให้โดนหลอกซ้ำ
    otp_sms = game.calls[0].script.sms[2][0].text
    assert f"โอนเงินออก {person.balance:,} บาท" in otp_sms  # รหัสนี้กวาดหมดบัญชี
    left = person.balance
    for item in person.transactions:
        left -= item.amount
        assert left >= 0, item.label
    assert f'id="{person.id}"' in FACES
    assert (STATIC / "places" / f"{person.id}.webp").is_file()
    assert not re.search(r"0\d[\d-]{7,}", person.model_dump_json(exclude={"card"}))


def test_there_are_ten_characters():
    cards = [game.persona.card for game in ALL_GAMES.values()]
    assert len(cards) == 10
    for field in ("name", "national_id", "bank_account", "otp"):
        assert len({getattr(card, field) for card in cards}) == 10


@pytest.mark.parametrize("page", ["intro", "choose", "story", "summary", "stage"])
def test_every_page_has_its_layout(page):
    assert f"\n.{page} " in (STATIC / "style.css").read_text(encoding="utf-8")


def test_svg_files_carry_their_own_colors():
    """Safari ignores <style> in an SVG file used through <use>, so icons turned solid black."""
    for file in STATIC.glob("*.svg"):
        assert "<style" not in file.read_text(encoding="utf-8"), file.name
    for symbol in re.findall(r"<symbol [^>]+>", (STATIC / "icons.svg").read_text(encoding="utf-8")):
        assert 'fill="none" stroke="currentColor"' in symbol
