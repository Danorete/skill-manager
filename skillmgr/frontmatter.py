from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

NO_DESCRIPTION = "(no description)"


@dataclass(frozen=True)
class SkillMeta:
    name: str
    description: str


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> dict:
    """Parse the minimal YAML subset used in SKILL.md frontmatter."""
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return {}
    body = lines[1:end]
    result: dict = {}
    i = 0
    while i < len(body):
        line = body[i]
        if not line.strip() or line.startswith((" ", "\t", "#")) or ":" not in line:
            i += 1
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if value[:1] in (">", "|"):
            block = []
            i += 1
            while i < len(body) and (body[i].startswith((" ", "\t")) or not body[i].strip()):
                if body[i].strip():
                    block.append(body[i].strip())
                i += 1
            result[key] = " ".join(block)
            continue
        i += 1
        cont = []
        while i < len(body) and body[i].startswith((" ", "\t")) and body[i].strip():
            cont.append(body[i].strip())
            i += 1
        result[key] = _unquote(" ".join([value] + cont) if cont else value)
    return result


def parse_skill_md(path: Path, fallback_name: str) -> SkillMeta:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    fm = parse_frontmatter(text)
    name = str(fm.get("name") or "").strip() or fallback_name
    desc = " ".join(str(fm.get("description") or "").split()) or NO_DESCRIPTION
    return SkillMeta(name, desc)
