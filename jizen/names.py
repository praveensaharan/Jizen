"""English display names for the fictional brokers (the data keeps the Japanese names)."""
BROKERS_EN = {"田中": "Tanaka", "佐藤": "Sato", "鈴木": "Suzuki", "履歴": "History"}


def broker_en(name: str | None) -> str:
    return BROKERS_EN.get(name or "", name or "")
