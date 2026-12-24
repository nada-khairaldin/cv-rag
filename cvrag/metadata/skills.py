from __future__ import annotations


from .models import VerifiedField, VerifiedSkill

ALIASES = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "python": "Python",
    "c++": "C++",
    "c#": "C#",
    ".net": ".NET",
}


def normalize_skills(fields: list[VerifiedField]) -> list[VerifiedSkill]:
    skills: dict[str, VerifiedSkill] = {}
    for field in fields:
        name = " ".join(field.value.split())
        canonical = ALIASES.get(name.casefold(), name)
        key = canonical.casefold()
        skill = skills.setdefault(key, VerifiedSkill(canonical_name=canonical, key=key, mentions=[]))
        if field not in skill.mentions:
            skill.mentions.append(field)
    return list(skills.values())
