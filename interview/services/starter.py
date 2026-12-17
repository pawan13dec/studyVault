from ..models import InterviewQuestion
from ..starter_data import STARTER_QUESTIONS


def normalize_text(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def import_starter_questions(user) -> tuple[int, int]:
    """Starter questions user ke apne bank mein copy karo. (naye, pehle se maujood) return karta hai.
    Duplicate check question text se hota hai (capital/small aur extra spaces ignore)."""
    existing = {
        normalize_text(text) for text in InterviewQuestion.objects.filter(owner=user).values_list("text", flat=True)
    }
    to_create, skipped = [], 0
    for item in STARTER_QUESTIONS:
        key = normalize_text(item["text"])
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        to_create.append(
            InterviewQuestion(
                owner=user,
                text=item["text"],
                category=item["category"],
                difficulty=item["difficulty"],
                explanation=item["explanation"],
                origin=InterviewQuestion.Origin.STARTER,
            )
        )
    InterviewQuestion.objects.bulk_create(to_create)
    return len(to_create), skipped