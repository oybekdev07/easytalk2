"""Imo tilida eng kerakli kundalik so'zlar (video yozish uchun tayyor ro'yxat)."""
from typing import Dict, List

WORDS: Dict[str, List[str]] = {
    "Salomlashuv": ["salom", "xayr", "rahmat", "iltimos", "kechirasiz", "xush kelibsiz", "yaxshi qoling"],
    "Asosiy": ["ha", "yo'q", "yaxshi", "yomon", "tushundim", "tushunmadim", "yordam", "sevaman", "kerak", "bilmayman"],
    "Kishilar": ["men", "sen", "siz", "biz", "ular", "oila", "ona", "ota", "aka", "opa", "uka", "do'st"],
    "Savollar": ["nima", "kim", "qayer", "qachon", "nega", "qanday", "qancha"],
    "Tibbiyot": ["shifokor", "kasalxona", "og'riq", "dori", "kasal", "tez yordam"],
    "Kundalik": ["uy", "maktab", "ish", "suv", "non", "ovqat", "pul", "bugun", "ertaga", "kecha"],
    "Raqamlar": ["bir", "ikki", "uch", "to'rt", "besh", "olti", "yetti", "sakkiz", "to'qqiz", "o'n"],
}


def all_words() -> List[dict]:
    return [{"word": w, "category": cat} for cat, ws in WORDS.items() for w in ws]
