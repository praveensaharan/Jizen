"""Live check of all 4 Nebius models. Run: .venv/bin/python -I scripts/smoke_nebius.py"""
import base64
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from itsumono.config import load_settings  # noqa: E402
from itsumono.llm import LLMError, NebiusLLM  # noqa: E402

# 64x64 JPEG with the text "OK"
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCABAAEADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD3+iiigAooooAKKKKACiiigAoorjLTVNV/sbSPEMmovImoT24fTzFGI40ndVCqQu/cm8EksQdrcDIwAdnRXG+AfEF94n0u2vrm4IENpBHNC0QR5ZmjR2lYYGFOflC4BGTzkY7KgAooooAKKKKACsqHw3pVvfLdx27h0kaVEM8hiR2zlljLbFJyeQAeT6mtWigDOsNC03THt3s7byWgtEs0w7H9yn3VOT82OxOSMnnk50aKKACiiigAooooAKKKKACiiigAooooAKKKKAP/2Q=="
)
# "properties" is required: with only "required", structured-output models return {} or loop on whitespace.
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def main() -> int:
    s = load_settings()
    if not s.nebius_api_key:
        print("NEBIUS_API_KEY missing (put it in .env)")
        return 2
    llm = NebiusLLM(s)
    checks = [
        ("reader_a", s.reader_a, lambda: llm.vision_json(s.reader_a, JPEG, "Reply JSON.", 'Return {"ok": true}', SCHEMA, 60)),
        ("reader_b", s.reader_b, lambda: llm.vision_json(s.reader_b, JPEG, "Reply JSON.", 'Return {"ok": true}', SCHEMA, 60)),
        ("text", s.text_model, lambda: llm.chat_json(s.text_model, "Reply JSON.", 'Return {"ok": true}', SCHEMA, 30)),
        ("embed", s.embed_model, lambda: len(llm.embed(["白菜"])[0])),
    ]
    bad = 0
    for name, model, fn in checks:
        t0 = time.perf_counter()
        try:
            out = fn()
            ms = (time.perf_counter() - t0) * 1000
            extra = f" dim={out}" if name == "embed" else ""
            print(f"OK   {name:9s} {model} {ms:.0f}ms{extra}")
        except LLMError as exc:
            bad += 1
            print(f"FAIL {name:9s} {model} {(time.perf_counter() - t0) * 1000:.0f}ms {exc}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
