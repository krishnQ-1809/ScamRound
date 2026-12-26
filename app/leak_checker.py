"""ตรวจว่าข้อความของผู้เล่นมีข้อมูลลับในบัตรหรือไม่"""

from app.models import Card

# สิ่งที่คนพิมพ์ -> เลขอารบิก
# fmt: off
NUMBERS = {
    "ศูนย์": "0", "๐": "0",
    "หนึ่ง": "1", "๑": "1",
    "สอง": "2", "๒": "2",
    "สาม": "3", "๓": "3",
    "สี่": "4", "๔": "4",
    "ห้า": "5", "๕": "5",
    "หก": "6", "๖": "6",
    "เจ็ด": "7", "๗": "7",
    "แปด": "8", "๘": "8",
    "เก้า": "9", "๙": "9",
}
# fmt: on


# ขั้น 1
def normalize_digits(text: str) -> str:
    """เปลี่ยนเลขไทยและคำอ่านเป็นเลขอารบิก เช่น "สี่แปด ๒" เป็น "48 2" """
    for word, digit in NUMBERS.items():
        text = text.replace(word, digit)
    return text


# ขั้น 2
def digit_runs(text: str) -> list[str]:
    """คืนเลขทีละชุด ช่องว่างกับขีดไม่ทำให้ชุดขาด เช่น "4 8-2 บาท 19" เป็น ["482", "19"] """
    runs = []
    current = ""
    for char in text:
        if char.isdigit():
            current += char
        elif char in " -":
            continue
        elif current:
                runs.append(current)
                current = ""
    if current:
        runs.append(current)
    return runs


# ขั้น 3
def find_leaks(message: str, card: Card) -> list[str]:
    """คืนรายการจาก "national_id", "bank_account", "otp" ตามลำดับนี้ ไม่ซ้ำ"""
    runs = digit_runs(normalize_digits(message))
    secrets = {
        "national_id": card.national_id,
        "bank_account": card.bank_account,
        "otp": card.otp,
    }
    leaks = []
    for name, secret in secrets.items():
        for run in runs:
            if secret in run and name not in leaks:
                leaks.append(name)
    return leaks

# ขั้น 4
def find_wrong_numbers(message: str, card: Card) -> list[str]:
    """คืนชื่อแบบเดียวกับขั้น 3 เมื่อให้เลขที่จำนวนหลักตรง แต่ไม่ใช่เลขจริง และไม่ใช่เบอร์มือถือ"""
    runs = digit_runs(normalize_digits(message))
    secrets = {
        "national_id": card.national_id,
        "bank_account": card.bank_account,
        "otp": card.otp,
    }
    wrong = []
    for name, secret in secrets.items():
        for run in runs:
            is_mobile = len(run) == 10 and run[:2] in ("06", "08", "09")
            same_length = len(run) == len(secret)
            if same_length and run != secret and not is_mobile and name not in wrong:
                wrong.append(name)
    return wrong