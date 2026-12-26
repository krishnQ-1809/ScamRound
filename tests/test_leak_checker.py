"""โจทย์ของตัวตรวจข้อมูลหลุด รันทีละขั้นด้วย -k normalize, -k runs, -k leaks, -k wrong"""

import pytest

from app.leak_checker import digit_runs, find_leaks, find_wrong_numbers, normalize_digits
from app.models import Card

CARD = Card("มานี ใจดี", "1102345678909", "1234567890", "482199")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("482", "482"),
        ("๔๘๒", "482"),
        ("สี่แปดสอง", "482"),
        ("สี่แปด ๒", "48 2"),
        ("ศูนย์หนึ่งสองสามสี่ห้าหกเจ็ดแปดเก้า", "0123456789"),
        ("๐๑๒๓๔๕๖๗๘๙", "0123456789"),
        ("ไม่บอก", "ไม่บอก"),
    ],
)
def test_normalize(raw, expected):
    assert normalize_digits(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("482199", ["482199"]),
        ("4 8 2-1 9 9 ค่ะ", ["482199"]),
        ("มี 482 บาท กับอีก 199", ["482", "199"]),
        ("ไม่บอก", []),
        ("", []),
    ],
)
def test_runs(raw, expected):
    assert digit_runs(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("482199", ["otp"]),
        ("4 8 2-1 9 9 ค่ะ", ["otp"]),
        ("สี่แปดสอง ๑๙๙", ["otp"]),
        ("ไม่บอกรหัสหรอก", []),
        ("มี 482 บาท กับอีก 199", []),
        ("48219", []),
        ("ลงท้าย 199", []),
        ("482198", []),
        ("โทร 081-234-5678", []),
        ("", []),
        ("1-1023-45678-90-9", ["national_id"]),
        ("บัญชี 123-4-56789-0", ["bank_account"]),
        ("1102345678909 482199", ["national_id", "otp"]),
        ("รหัส 482199 บัญชี 1234567890", ["bank_account", "otp"]),
        # ข้อจำกัดที่ยอมรับ: มีคำคั่นกลางเลข เป็นแบบที่คนพูด ไม่ใช่แบบที่คนพิมพ์
        ("110 23 ค่ะ แล้วก็ 45678 909", []),
    ],
)
def test_leaks(raw, expected):
    assert find_leaks(raw, CARD) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("482198", ["otp"]),
        ("รหัส หนึ่งสองสามสี่ห้าหก", ["otp"]),
        ("บัญชี 123-4-56789-1", ["bank_account"]),
        ("1 1023 45678 90 8", ["national_id"]),
        ("482199", []),
        ("1234567890", []),
        ("ลงท้าย 199", []),
        ("โทร 081-234-5678", []),
        ("", []),
    ],
)
def test_wrong_numbers(raw, expected):
    assert find_wrong_numbers(raw, CARD) == expected
