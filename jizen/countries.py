"""Country profiles: the same HS6 and the same WTO valuation rules everywhere; what changes is the valuation basis
(CIF vs FOB), the national code length, the law to cite, and the filing system the broker's software feeds.
Sources: see ~/ideas/hackathon-playbooks/data/plus81/evidence/H_jizen_global.md ([V] = page opened)."""
from __future__ import annotations

import os

CIF_TERMS_MISSING_FREIGHT = ("FOB", "EXW", "FCA", "FAS")           # price stops before the main carriage
FOB_TERMS_INCLUDING_FREIGHT = ("CIF", "CFR", "CIP", "CPT", "DAP", "DPU", "DDP", "C&F", "CNF")

COUNTRIES: dict[str, dict] = {
    "JP": {"code": "JP", "name_ja": "日本", "name_en": "Japan", "basis": "CIF", "currency": "JPY",
           "national_digits": 9, "code_name_ja": "輸入統計品目番号 (9桁)", "code_name_en": "Japan statistical code (9 digits)",
           "filing": "NACCS", "authority_ja": "税関 (財務省)", "authority_en": "Japan Customs (MOF)",
           "law_ja": "関税定率法 第4条 (加算要素)", "law_en": "Customs Tariff Act Art. 4 (additions)",
           "case_ja": "財務省 輸入事後調査: 申告漏れの84%は「インボイスは正しいが申告が誤り」(2026-11-11)",
           "case_en": "MOF audits: 84% of under-declarations had a correct invoice and a wrong declaration (2026-11-11)",
           "note_ja": "", "note_en": "", "verified": True},
    "US": {"code": "US", "name_ja": "米国", "name_en": "United States", "basis": "FOB", "currency": "USD",
           "national_digits": 10, "code_name_ja": "HTSUS (10桁)", "code_name_en": "HTSUS (10 digits)",
           "filing": "ACE / ABI", "authority_ja": "米国税関・国境警備局 (CBP)", "authority_en": "U.S. Customs and Border Protection",
           "law_ja": "19 U.S.C. §1401a (assists・ロイヤルティ)", "law_en": "19 U.S.C. §1401a (assists, royalties)",
           "case_ja": "Echelon Fitness: 組立先へ供給した部品を申告せず $2.1M で和解 (2026-04)",
           "case_en": "Echelon Fitness settled for $2.1M (Apr 2026): parts it supplied to its assembler were not declared",
           "note_ja": "通関業免許を持つブローカーが判断に関与 (CBP HQ H350722)",
           "note_en": "A licensed customs broker stays in the loop (CBP ruling HQ H350722)", "verified": True},
    "EU": {"code": "EU", "name_ja": "EU", "name_en": "European Union", "basis": "CIF", "currency": "EUR",
           "national_digits": 10, "code_name_ja": "CN 8桁 / TARIC 10桁", "code_name_en": "CN 8 / TARIC 10 digits",
           "filing": "ATLAS (DE) · DMS (NL) · DELTA (FR) …", "authority_ja": "加盟国税関", "authority_en": "Member-state customs",
           "law_ja": "連合関税法典 第71条", "law_en": "Union Customs Code Art. 71",
           "case_ja": "OLAF: 2024年に €871.5M の回収を勧告 (関税以外を含む)",
           "case_en": "OLAF recommended €871.5M recovery in 2024 (not customs-only)",
           "note_ja": "27か国で申告システムが異なる", "note_en": "27 national filing systems", "verified": True},
    "UK": {"code": "UK", "name_ja": "英国", "name_en": "United Kingdom", "basis": "CIF", "currency": "GBP",
           "national_digits": 10, "code_name_ja": "UK商品コード (10桁)", "code_name_en": "UK commodity code (10 digits)",
           "filing": "CDS", "authority_ja": "歳入関税庁 (HMRC)", "authority_en": "HMRC",
           "law_ja": "HMRC 取引価格 (Method 1) ガイダンス", "law_en": "HMRC Method 1 (transaction value) guidance",
           "case_ja": "2024年の申告 8,460万件、輸入の74.3%は代理申告", "case_en": "84.6M declarations in 2024; 74.3% of imports filed by third parties",
           "note_ja": "", "note_en": "", "verified": True},
    "KR": {"code": "KR", "name_ja": "韓国", "name_en": "South Korea", "basis": "CIF", "currency": "KRW",
           "national_digits": 10, "code_name_ja": "HSK (10桁)", "code_name_en": "HSK (10 digits)",
           "filing": "UNI-PASS", "authority_ja": "関税庁", "authority_en": "Korea Customs Service",
           "law_ja": "関税法 第30条", "law_en": "Customs Act Art. 30",
           "case_ja": "多国籍企業のロイヤルティ追徴 (報道ベース)", "case_en": "Royalty additions assessed on multinationals (press reports)",
           "note_ja": "CIF基準は未検証", "note_en": "CIF basis not independently verified", "verified": False},
    "IN": {"code": "IN", "name_ja": "インド", "name_en": "India", "basis": "CIF", "currency": "INR",
           "national_digits": 8, "code_name_ja": "ITC-HS (8桁)", "code_name_en": "ITC-HS (8 digits)",
           "filing": "ICEGATE", "authority_ja": "間接税関税中央委員会 (CBIC)", "authority_en": "CBIC",
           "law_ja": "関税評価規則2007 第10条", "law_en": "Customs Valuation Rules 2007, Rule 10",
           "case_ja": "DRI: FY25 輸入不正 542件・₹2,606 crore (報道)", "case_en": "DRI: 542 import-fraud cases, ₹2,606 crore in FY25 (press)",
           "note_ja": "運賃・保険料が不明ならFOBの20%・1.125%とみなす", "note_en": "If unknown, freight and insurance are deemed 20% and 1.125% of FOB",
           "verified": False},
}


def default_country() -> str:
    c = os.getenv("JIZEN_COUNTRY", "JP").upper()
    return c if c in COUNTRIES else "JP"


def profile(code: str | None) -> dict:
    return COUNTRIES.get((code or "").upper()) or COUNTRIES[default_country()]


def public_list() -> list[dict]:
    return [dict(p) for p in COUNTRIES.values()]
