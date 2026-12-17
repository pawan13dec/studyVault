MAX_TAGS_PER_NOTE = 10
MAX_TAG_LENGTH = 40

# URL mein aane wala action -> model field. Whitelist: koi aur field toggle nahi ho sakta.
TOGGLE_FIELDS = {
    "important": "is_important",
    "bookmark": "is_bookmarked",
    "archive": "is_archived",
}


def parse_tag_names(raw: str) -> list[str]:
    """'Django, ORM , django' -> ['django', 'orm'] (lowercase, duplicates hata ke, order same)."""
    seen: set[str] = set()
    names: list[str] = []
    for part in (raw or "").split(","):
        name = " ".join(part.split()).lower()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def set_object_tags(obj, names: list[str]) -> None:
    """Kisi bhi object (Note, StudyMaterial) ke tags set karo. Tags hamesha owner ke apne hote hain."""
    from resources.models import Tag

    tags = [Tag.objects.get_or_create(owner_id=obj.owner_id, name=name)[0] for name in names]
    obj.tags.set(tags)


def set_note_tags(note, names: list[str]) -> None:
    set_object_tags(note, names)


def toggle_note_flag(note, action: str) -> bool:
    """Important/bookmark/archive ulta karo. updated_at aur version nahi badalte (yeh edit nahi hai)."""
    field = TOGGLE_FIELDS[action]
    setattr(note, field, not getattr(note, field))
    note.save(update_fields=[field])
    return getattr(note, field)