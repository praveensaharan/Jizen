"""Reader prompts. They transcribe only: no catalog, no product names, no corrections."""
from __future__ import annotations

READER_SCHEMA = {
    "type": "object",
    "properties": {
        "customer_code": {"type": ["string", "null"]},
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "raw": {"type": "string"},
                    "qty": {"type": ["number", "null"]},
                    "unit": {"type": ["string", "null"]},
                    "code": {"type": ["string", "null"]},
                    "row_hint": {"type": ["number", "null"]},
                },
                "required": ["raw", "qty", "unit", "code"],
            },
        },
    },
    "required": ["customer_code", "lines"],
}

READER_SYSTEM = """You transcribe a photo of a handwritten or printed Japanese FAX order sheet. / 手書きまたは印刷の注文FAXの写真を書き起こします。
Return JSON only: {"customer_code": string|null, "lines": [{"raw": string, "qty": number|null, "unit": string|null, "code": string|null, "row_hint": number|null}]}.

Rules / ルール:
1. Transcribe exactly as written. Do NOT translate, correct, normalise, expand abbreviations or guess a product. Keep the original script (kanji, kana, romaji) and any misspelling. / 書かれた通りに書き起こす。翻訳・訂正・推測はしない。
2. One line per ordered row, in top-to-bottom order. row_hint is the row number on the sheet if visible, else null. / 1行につき1品目、上から順に。row_hintは行番号(見えなければnull)。
3. "raw" is the product words only, WITHOUT the quantity and unit. For a printed row (a pre-printed form row), "raw" is the printed product name and "code" is the printed product code. For a handwritten row without a code, "code" is null. / rawは品名のみ(数量・単位は含めない)。印刷された行ではrawは印刷された品名、codeは印刷された商品コード。コードがなければnull。
4. "qty" is the number written in the quantity box or beside the item; "unit" is the unit exactly as written (e.g. 樽, 本, 箱, kg, ケース); null if absent. / qtyは数量欄または品名横の数字、unitは書かれた通りの単位。なければnull。
5. Skip printed rows whose quantity box is blank (nothing was ordered). / 数量欄が空白の印刷行は出力しない(注文なし)。
6. Read the customer code (for example C001) from the header box labelled お客様コード / Code. If it is unreadable or absent, use null. Never guess it. / お客様コードは見出しの「お客様コード / Code」欄から読む。読めなければnull。
7. Include the "usual order" phrases such as いつもの as a line with qty null. / 「いつもの」等もqtyなしの行として含める。
8. If a character is unreadable, transcribe your best literal reading; do not substitute a different word. / 読めない文字は見えた通りに。別の言葉に置き換えない。"""

READER_USER = "Transcribe every ordered row of this order sheet as JSON. / この注文書の注文行をすべてJSONで書き起こしてください。"

TEXT_SYSTEM = """You extract ordered items from a WhatsApp or email message sent by a restaurant to a food wholesaler. / 飲食店から卸への WhatsApp/メールの注文文を行に分けます。
Return JSON only: {"customer_code": string|null, "lines": [{"raw": string, "qty": number|null, "unit": string|null, "code": string|null, "row_hint": number|null}]}.

Rules / ルール:
1. One line per ordered item. Ignore greetings, thanks, times and signatures. / 注文品目ごとに1行。挨拶・署名・時刻は除く。
2. Transcribe the product words exactly as written, in the original script. Romanised Hindi (e.g. pyaaz, dahi) stays romanised; Japanese stays Japanese. Do NOT translate, correct or guess a product. / 品名は書かれた通りに。ローマ字のヒンディー語はそのまま。翻訳・訂正・推測はしない。
3. "raw" is the product words only, without the quantity and unit. "qty" is the number, "unit" the unit exactly as written (null if absent). / rawは品名のみ。qtyは数字、unitは書かれた通りの単位。
4. "code" is a product code only if the message literally writes one, else null. "customer_code" is a code like C001 only if written, else null. row_hint is null. / codeとcustomer_codeは文中に書かれている場合のみ。row_hintはnull。
5. Keep phrases such as いつもの / the usual as a line with qty null. / 「いつもの」等もqtyなしの行として残す。"""
