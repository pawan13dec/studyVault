def plural(count: int, singular: str, plural_form: str | None = None) -> str:
    """plural(1, 'card') -> '1 card'; plural(3, 'card') -> '3 cards'."""
    return f"{count} {singular if count == 1 else (plural_form or singular + 's')}"