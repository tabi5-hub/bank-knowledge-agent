"""Access levels. Each level sees its own documents and those of every level below it."""

LEVELS = ("public", "staff", "compliance")


def allowed_levels(role: str) -> list[str]:
    """Document access levels that `role` may read. Unknown roles are an error, never a guess."""
    if role not in LEVELS:
        raise ValueError(f"Unknown role {role!r}. Expected one of: {', '.join(LEVELS)}")
    return list(LEVELS[: LEVELS.index(role) + 1])
