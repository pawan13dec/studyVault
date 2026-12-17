from ..models import InterviewAnswer


def set_answer(question, text):
    """Answer save/update karo. Khaali text = answer hata do."""
    cleaned = (text or "").strip()
    if not cleaned:
        InterviewAnswer.objects.filter(question=question).delete()
        return None
    answer, _ = InterviewAnswer.objects.update_or_create(
        question=question, defaults={"text": cleaned, "owner_id": question.owner_id}
    )
    return answer