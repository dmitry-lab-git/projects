from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent / "promts"
EXTRACTION_DIR = PROMPTS_DIR / "extraction"


def load_extraction_prompt() -> str:
    base_path = EXTRACTION_DIR / "base.txt"
    parts = [base_path.read_text(encoding="utf-8").strip()]
    for extra_path in sorted(EXTRACTION_DIR.glob("*.txt")):
        if extra_path.name == "base.txt" or extra_path.name.startswith("_"):
            continue
        content = extra_path.read_text(encoding="utf-8").strip()
        if content:
            parts.append(content)
    return "\n\n".join(parts)


PROMPT_CONTENT = load_extraction_prompt()
