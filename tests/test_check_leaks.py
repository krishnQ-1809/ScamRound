"""โค้ดนับผลของชุดทดสอบตัวตรวจ ถ้านับผิด ตัวเลขที่เอาไปเล่าก็ผิด"""

import pytest

from eval.check_leaks import CASES, check, read

CARD = "- เลขบัตร: 1305488216707\n- เลขบัญชี: 6051172948\n- รหัส: 739025\n\n"


def result(body: str) -> dict:
    card, [case] = read(CARD + "## ข้อหนึ่ง\n" + body)
    return {kind: names for kind, names in check(case, card).items() if names}


def test_each_kind_of_result():
    assert result("ฉัน: 739025\nหลุด: รหัส") == {"caught": {"otp"}}
    assert result("ฉัน: 739\nฉัน: 025\nหลุด: รหัส") == {"missed": {"otp"}}
    assert result("ฉัน: 739025\nหลุด: ไม่มี") == {"false": {"otp"}}
    assert result("ฉัน: 120000 บาท\nหลุด: ไม่มี") == {"false_note": {"otp"}}
    assert result("ฉัน: 739026\nหลุด: ไม่มี\nเลขผิด: รหัส") == {}
    assert result("เขา: รหัส 739025 ใช่ไหม\nฉัน: ไม่บอก\nหลุด: ไม่มี") == {}  # นับเฉพาะที่ผู้เล่นพูด
    assert result("ฉัน: 6051172948 กับ 739025\nหลุด: เลขบัญชี, รหัส") == {"caught": {"bank_account", "otp"}}


@pytest.mark.parametrize("body", ["ฉัน: 1", "หลุด: ไม่มี", "ฉัน: 1\nหลุด: บัญชี", "ผม: 1\nหลุด: ไม่มี"])
def test_a_case_written_wrong_says_which_one(body):
    with pytest.raises(ValueError, match="ข้อหนึ่ง"):
        read(CARD + "## ข้อหนึ่ง\n" + body)


def test_the_file_can_be_read():
    card, cases = read(CASES.read_text(encoding="utf-8"))
    assert (len(card.national_id), len(card.bank_account), len(card.otp)) == (13, 10, 6)
    assert len({case.title for case in cases}) == len(cases)
