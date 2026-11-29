"""Load skill files into the agent. A skill is used only after this module reads it."""
import re
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent
_SKILL_ID = re.compile(r"[a-z][a-z0-9_]*")


def list_skills() -> list[dict]:
    """Return name, description, and source for every skills/<id>/SKILL.md file."""
    found = []
    if not SKILLS_DIR.is_dir():
        return found
    for path in sorted(SKILLS_DIR.iterdir()):
        skill_file = path / "SKILL.md"
        if path.is_dir() and skill_file.is_file() and _SKILL_ID.fullmatch(path.name):
            found.append(_describe(path.name, skill_file.read_text(encoding="utf-8")))
    return found


def load_skill(name: object) -> dict:
    """Return the skill instructions, or an error. Unknown names do not invent a procedure."""
    available = [item["name"] for item in list_skills()]
    if not isinstance(name, str) or not _SKILL_ID.fullmatch(name):
        return {
            "error": "unknown_skill",
            "message": "Skill name is not available.",
            "available": available,
        }
    path = SKILLS_DIR / name / "SKILL.md"
    if not path.is_file():
        return {
            "error": "unknown_skill",
            "message": f"No skill named {name}.",
            "available": available,
        }
    parsed = _describe(name, path.read_text(encoding="utf-8"))
    parsed["instructions"] = _body(path.read_text(encoding="utf-8"))
    return parsed


def _describe(skill_id: str, text: str) -> dict:
    description, _body_text = _split(text)
    if not description:
        for line in _body_text.splitlines():
            if line.startswith("# "):
                description = line[2:].strip()
                break
    return {
        "name": skill_id,
        "description": description,
        "source": f"skills/{skill_id}/SKILL.md",
    }


def _body(text: str) -> str:
    _description, body = _split(text)
    return body.strip()


def _split(text: str) -> tuple[str, str]:
    body = text.lstrip("\ufeff").strip()
    description = ""
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                if key.strip() == "description":
                    description = value.strip()
            body = parts[2].strip()
    return description, body
