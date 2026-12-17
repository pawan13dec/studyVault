def learning_link_errors(instance) -> dict:
    """subject/course/topic ke liye model-level checks. Errors ka dict return karta hai (khaali = sab theek)."""
    errors = {}
    # 1) Teeno links user ke apne hone chahiye.
    for field_name in ("subject", "course", "topic"):
        related = getattr(instance, field_name)
        if related is not None and related.owner_id != instance.owner_id:
            errors[field_name] = "You can only link items that you own."
    # 2) Links aapas mein consistent hone chahiye.
    if not errors:
        if instance.course_id and instance.subject_id and instance.course.subject_id != instance.subject_id:
            errors["course"] = "This course does not belong to the selected subject."
        if instance.topic_id and instance.course_id and instance.topic.course_id != instance.course_id:
            errors["topic"] = "This topic does not belong to the selected course."
    return errors