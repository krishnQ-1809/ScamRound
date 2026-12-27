"""แอปค้นหา และธงที่ผู้เล่นปักไว้"""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.games import ORDERS, PERSONAS, find_game
from app.models import Message
from app.officer import RANK
from app.search import ARTICLES, STATION, find
from app.summary import review

client = TestClient(main.app)
STATIC = Path(__file__).parent.parent / "app/static"


def game_of(*scripts: str, character: str = "manee"):
    return find_game(f"{character}-{next(n for n, order in ORDERS.items() if order[:len(scripts)] == scripts)}")


def test_a_name_on_the_station_page_does_not_prove_the_caller():
    for number in ORDERS:
        game = find_game(f"manee-{number}")
        for call in game.calls:
            results = find(game, call.script.officer)
            exists = call.script.kind == "real" or call.script.id == "fake_callback"  # ตรงกับที่สถานีตอบตอนโทรเช็ก
            assert bool(results) == exists
            assert find(game, RANK.sub("", call.script.officer)) == results
            assert not results or "ไม่ได้บอกว่าเขาโทรหาใคร" in results[0].text
    assert find(game, "ร้อยตำรวจโทสมปอง") == []


def test_only_some_scammers_have_been_reported():
    reported = set()
    for number in ORDERS:
        game = find_game(f"manee-{number}")
        assert find(game, game.callback) == []
        for call in game.calls:
            results = find(game, call.script.caller)
            assert find(game, call.script.caller[-4:]) == results
            reported.add((call.script.id, bool(results)))
    assert {name for name, seen in reported if seen} == {"fake_laundering", "fake_refund"}
    assert ("fake_refund", False) in reported


@pytest.mark.parametrize(("query", "word"), [
    ("OTP คืออะไร", "OTP"), ("โทร 1441", "1441"), ("๑๔๔๑", "1441"), ("ฟอกเงิน", "หมายเรียก"),
    ("ต้องโอนก่อนไหม", "โอน"), ("ตำรวจโทรมา", "วางสาย"),
])
def test_topics_have_an_answer(query, word):
    first = find(game_of("fake_refund"), query)[0]
    assert word in first.title + first.text


def test_every_suggested_topic_has_an_answer():
    code = (STATIC / "state.js").read_text(encoding="utf-8")
    topics = re.findall(r'^  \[/.+/gi?, "(.+)"\],$', code, re.MULTILINE)
    assert len(topics) == 4
    titles = {find(game_of("fake_refund"), query)[0].title for query in [*topics, "ตำรวจโทรมา จริงไหม"]}
    assert len(titles) == 5  # แต่ละปุ่มได้บทความของตัวเอง


def test_every_result_opens_a_page_and_every_link_leads_somewhere():
    game = game_of("fake_refund")
    titles = [found.title for _, found in ARTICLES]
    for _, found in ARTICLES:
        page = found.page
        assert found.text and page.lead and len(page.parts) >= 3 and page.tips and page.related
        assert found.title not in page.related and set(page.related) <= set(titles)
        assert find(game, found.title) == [found]  # กดลิงก์แล้วต้องได้บทความนั้น ไม่ใช่เรื่องที่คำใกล้กัน
        assert len(found.title) <= 60
    assert {title for _, found in ARTICLES for title in found.page.related} == set(titles)
    assert STATION.station_call and client.post("/api/game", json={"character": "manee"}).json()["phone"]["website"]["parts"]


def test_the_page_about_an_officer_reads_the_same_for_real_and_stolen_names():
    pages = set()
    for number in ORDERS:
        game = find_game(f"manee-{number}")
        for call in game.calls:
            for found in find(game, call.script.officer):
                assert call.script.officer in found.page.lead and "{" not in found.page.model_dump_json().replace('{"', "")
                pages.add((call.script.id == "fake_callback", found.page.model_dump_json().replace(call.script.officer, "")))
    assert {stolen for stolen, _ in pages} == {True, False} and len({text for _, text in pages}) == 1


def test_station_and_nonsense():
    game = game_of("fake_refund")
    for query in (game.persona.station.name, game.persona.station.phone, "2222", "โรงพัก"):
        assert find(game, query)[0].official
    assert find(game, "กขค") == [] and find(game, "ก") == []


def test_search_api_never_says_who_is_fake():
    game = game_of("fake_callback")
    for query in [call.script.officer for call in game.calls] + [call.script.caller for call in game.calls]:
        response = client.post("/api/search", json={"game_id": game.id, "query": query})
        assert response.status_code == 200 and "fake" not in response.text and "ตัวปลอม" not in response.text
    assert client.post("/api/search", json={"game_id": "nope", "query": "ก"}).status_code == 404
    assert client.post("/api/search", json={"game_id": game.id, "query": "ก" * 61}).status_code == 422


def test_flags_are_matched_with_the_clues():
    script = game_of("fake_laundering").calls[0].script

    def said(text, flagged=False, notes=()):
        return Message(role="officer", text=text, flagged=flagged, notes=list(notes))

    messages = [said("สวัสดีครับ", True), said("ชื่อคุณไปอยู่ในคดีฟอกเงิน", True), said("รีบหน่อยครับ", True), said("โอนมาเลย", notes=[len(script.clues)])]
    clues, doubted = review(messages, script)
    assert [clue.flagged for clue in clues] == [True, False]
    assert doubted == ["สวัสดีครับ", "รีบหน่อยครับ"]


def test_everyone_who_sends_a_message_has_a_picture():
    code = (STATIC / "app.js").read_text(encoding="utf-8")
    for person in PERSONAS.values():
        assert (STATIC / "photos" / f"{person.id}-shop.svg").exists()
        for index in range(len(person.contacts)):
            assert (STATIC / "photos" / f"{person.id}-{index}.svg").exists()
        for sender in {sms.sender for sms in person.inbox} - {*person.contacts, person.seller}:
            logo = re.search(f'{sender}: "(\\w+)"', code)
            assert logo and (STATIC / "photos" / f"org-{logo[1]}.svg").exists(), sender


def test_only_pictures_use_the_scenery_class():
    """กล่องสถานีเคยใช้คลาส place ด้วย ปุ่มโทรสถานีเลยไปอยู่หลังมือถือ มองไม่เห็นและกดไม่ได้"""
    code = (STATIC / "app.js").read_text(encoding="utf-8")
    used = re.findall(r'el\("(\w+)", \{ class: "[^"]*\bplace\b[^"]*"', code)
    assert used == ["img"]


def test_every_character_has_someone_to_ask():
    for person in PERSONAS.values():
        assert person.friends and set(person.friends) <= set(person.contacts)
        for name, friend in person.friends.items():  # แม่ของผู้เล่นคนหนึ่งงงว่าคนที่ทักมาเป็นใคร
            assert name in "".join(person.story) and person.nick in friend.who
        for friend in person.friends.values():  # คำตอบส่งไปหน้าเว็บตั้งแต่ต้น จึงต้องไม่รู้ว่าสายไหนปลอม
            beats = {beat.id: beat for beat in friend.beats}
            assert len(beats) == len(friend.beats)
            assert {"call", "call_1", "call_2", "again", "paid"} <= set(beats) and friend.hint
            for beat in friend.beats:
                assert beat.reply and all(beat.reply)
                assert bool(beat.when) != bool(beat.after)  # เกิดจากเรื่องในสาย หรือเป็นคำตอบของจังหวะก่อน
                assert not beat.after or (beat.after in beats and beat.say)
                assert beat.say or beat.when in ("paid", "busy")
        assert sum("busy" in {beat.id for beat in friend.beats} for friend in person.friends.values()) == 1  # ทักมาคนเดียวพอ
        assert person.pause and "ปลอม" not in person.pause
    assert {friend.careful for person in PERSONAS.values() for friend in person.friends.values()} == {True, False}
    assert "careful" in json.dumps(client.post("/api/game", json={"character": "manee"}).json())
