from datetime import timedelta
from decimal import Decimal

from django.test import TestCase

from assessments.models import Quiz, QuizAttempt
from assessments.tests.test_quizzes import add_question
from guidance.models import MLRecommendation
from guidance.services.next_steps import area_steps, area_suggestions, next_topics
from guidance.tests.helpers import WorldMixin
from interview.models import InterviewQuestion
from learning.models import Course, Subject, Topic
from resources.models import StudyMaterial


def make_rec(owner, topic=None, subject=None, kind="weak_topic", score=70.0):
    area_kind = "topic" if topic else "subject"
    identifier = topic.pk if topic else subject.pk
    return MLRecommendation.objects.create(
        owner=owner, kind=kind, area_key=f"{area_kind}:{identifier}", area_kind=area_kind,
        area_name=(topic.title if topic else subject.name), topic=topic, subject=subject or topic.course.subject,
        score=score, confidence="high", reasons=["reason"], algorithm_version="rules-1",
    )


class NextTopicTests(WorldMixin, TestCase):
    def course_with(self, title, done, total, completed_days_ago=None):
        course = Course.objects.create(owner=self.alice, subject=self.python, title=title)
        for order in range(1, total + 1):
            is_done = order <= done
            Topic.objects.create(
                owner=self.alice, course=course, title=f"{title} topic {order}", order=order, is_completed=is_done,
                completed_at=(self.now - timedelta(days=completed_days_ago)) if is_done else None,
            )
        return course

    def test_started_courses_come_first_most_recent_progress_first(self):
        self.course_with("Flask", done=0, total=2)
        self.course_with("SQL", done=1, total=2, completed_days_ago=5)
        self.course_with("React", done=1, total=3, completed_days_ago=1)
        self.course_with("Finished", done=2, total=2, completed_days_ago=1)
        entries = next_topics(self.alice)
        self.assertEqual([entry["topic"].title for entry in entries], ["React topic 2", "SQL topic 2"])
        self.assertEqual(entries[0]["reason"], "Next in React (1 of 3 topics done)")
        self.assertEqual((entries[0]["done"], entries[0]["total"], entries[0]["subject"]), (1, 3, "Python"))

    def test_the_limit_is_respected(self):
        self.course_with("A", done=1, total=2, completed_days_ago=1)
        self.course_with("B", done=1, total=2, completed_days_ago=2)
        self.assertEqual(len(next_topics(self.alice, limit=1)), 1)

    def test_if_nothing_is_started_suggest_the_first_topic_of_the_oldest_course(self):
        self.course_with("Flask", done=0, total=2)
        self.course_with("SQL", done=0, total=2)
        [entry] = next_topics(self.alice)
        self.assertEqual(entry["topic"].title, "Django topic 1" if False else "Flask topic 1")
        self.assertEqual(entry["reason"], "Start with the first topic of Flask")

    def test_other_users_courses_are_never_suggested(self):
        bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        bob_course = Course.objects.create(owner=self.bob, subject=bob_subject, title="Spring")
        Topic.objects.create(owner=self.bob, course=bob_course, title="Beans", order=1)
        self.assertEqual(next_topics(self.alice), [])
        self.assertEqual(len(next_topics(self.bob)), 1)


class AreaSuggestionTests(WorldMixin, TestCase):
    def make_quiz(self, title, with_questions=True, **extra):
        quiz = Quiz.objects.create(owner=self.alice, title=title, **{**self.link(), **extra})
        if with_questions:
            add_question(quiz)
        return quiz

    def test_practice_quiz_prefers_the_one_not_attempted_recently(self):
        attempted = self.make_quiz("Attempted")
        fresh = self.make_quiz("Fresh")
        self.make_quiz("No questions", with_questions=False)
        self.make_quiz("Archived", is_archived=True)
        QuizAttempt.objects.create(owner=self.alice, quiz=attempted, quiz_title="Attempted", status="submitted",
                                   submitted_at=self.now - timedelta(days=1), score_percent=Decimal(50))
        suggestions = area_suggestions(self.alice, make_rec(self.alice, topic=self.topic))
        self.assertEqual(suggestions["quiz"], fresh)
        self.assertEqual(suggestions["quiz"].question_count, 1)

    def test_when_every_quiz_was_attempted_the_oldest_attempt_wins(self):
        recent, old = self.make_quiz("Recent"), self.make_quiz("Old")
        for quiz, days in ((recent, 1), (old, 9)):
            QuizAttempt.objects.create(owner=self.alice, quiz=quiz, quiz_title=quiz.title, status="submitted",
                                       submitted_at=self.now - timedelta(days=days), score_percent=Decimal(50))
        self.assertEqual(area_suggestions(self.alice, make_rec(self.alice, topic=self.topic))["quiz"], old)

    def test_materials_and_interview_questions(self):
        for index in range(3):
            StudyMaterial.objects.create(owner=self.alice, kind="website", title=f"Guide {index}",
                                         source_url="https://example.com/", **self.link())
        StudyMaterial.objects.create(owner=self.alice, kind="website", title="Hidden", source_url="https://example.com/",
                                     is_archived=True, **self.link())
        for status in ("needs_revision", "new", "mastered"):
            InterviewQuestion.objects.create(owner=self.alice, text=f"Question {status}", status=status, **self.link())
        suggestions = area_suggestions(self.alice, make_rec(self.alice, topic=self.topic))
        self.assertEqual([material.title for material in suggestions["materials"]], ["Guide 2", "Guide 1"])  # sabse naye 2
        self.assertEqual(suggestions["interview"], {"total": 3, "needs_revision": 1, "new": 1})
        self.assertIsNone(suggestions["quiz"])

    def test_subject_areas_use_the_subject_link(self):
        quiz = Quiz.objects.create(owner=self.alice, title="Subject quiz", subject=self.python)
        add_question(quiz)
        suggestions = area_suggestions(self.alice, make_rec(self.alice, subject=self.python))
        self.assertEqual(suggestions["quiz"], quiz)

    def test_a_recommendation_whose_topic_was_deleted_gets_no_suggestions(self):
        rec = make_rec(self.alice, topic=self.topic)
        self.topic.delete()
        rec.refresh_from_db()
        self.assertEqual(area_suggestions(self.alice, rec), {"quiz": None, "materials": [], "interview": None})

    def test_other_users_items_are_never_suggested(self):
        bob_quiz = Quiz.objects.create(owner=self.bob, title="Bob quiz", topic=self.topic, subject=self.python)
        add_question(bob_quiz)
        StudyMaterial.objects.create(owner=self.bob, kind="website", title="Bob guide", source_url="https://example.com/",
                                     **self.link())
        suggestions = area_suggestions(self.alice, make_rec(self.alice, topic=self.topic))
        self.assertEqual((suggestions["quiz"], suggestions["materials"], suggestions["interview"]), (None, [], None))

    def test_area_steps_dedupes_areas_and_skips_empty_ones(self):
        self.make_quiz("Quiz")
        other = Topic.objects.create(owner=self.alice, course=self.course, title="Empty topic")
        recs = [
            make_rec(self.alice, topic=self.topic),
            make_rec(self.alice, topic=self.topic, kind="revise"),  # wahi area dobara
            make_rec(self.alice, topic=other),                       # kuch suggest karne ko nahi
        ]
        steps = area_steps(self.alice, recs)
        self.assertEqual([step["rec"].area_name for step in steps], ["Models"])