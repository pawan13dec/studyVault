from django.test import SimpleTestCase

from assessments.forms import parse_option_lines
from assessments.models import AttemptAnswer
from assessments.services.attempts import is_answer_correct, normalize_answer


def choice_answer(question_type, correct_ids, all_ids, selected):
    return AttemptAnswer(
        question_type=question_type,
        options_snapshot=[{"id": i, "text": f"opt{i}", "is_correct": i in correct_ids} for i in all_ids],
        selected_option_ids=selected,
    )


def short_answer(accepted, given):
    return AttemptAnswer(
        question_type="short",
        options_snapshot=[{"id": i, "text": text, "is_correct": True} for i, text in enumerate(accepted, start=1)],
        text_answer=given,
    )


class ChoiceGradingTests(SimpleTestCase):
    def test_single_correct(self):
        self.assertTrue(is_answer_correct(choice_answer("single", {2}, [1, 2, 3], [2])))
        self.assertFalse(is_answer_correct(choice_answer("single", {2}, [1, 2, 3], [1])))
        self.assertFalse(is_answer_correct(choice_answer("single", {2}, [1, 2, 3], [])))

    def test_true_false(self):
        self.assertTrue(is_answer_correct(choice_answer("true_false", {1}, [1, 2], [1])))
        self.assertFalse(is_answer_correct(choice_answer("true_false", {1}, [1, 2], [2])))

    def test_multiple_needs_exact_set(self):
        correct, options = {1, 3}, [1, 2, 3, 4]
        self.assertTrue(is_answer_correct(choice_answer("multiple", correct, options, [3, 1])))  # order se farak nahi
        self.assertFalse(is_answer_correct(choice_answer("multiple", correct, options, [1])))  # subset
        self.assertFalse(is_answer_correct(choice_answer("multiple", correct, options, [1, 2, 3])))  # superset
        self.assertFalse(is_answer_correct(choice_answer("multiple", correct, options, [])))


class ShortAnswerGradingTests(SimpleTestCase):
    def test_matching_ignores_case_and_extra_spaces(self):
        self.assertTrue(is_answer_correct(short_answer(["Jupiter"], "  jupiter ")))
        self.assertTrue(is_answer_correct(short_answer(["New Delhi"], "new   DELHI")))

    def test_any_accepted_variant_works(self):
        self.assertTrue(is_answer_correct(short_answer(["Jupiter", "Jove"], "jove")))

    def test_wrong_and_empty_answers(self):
        self.assertFalse(is_answer_correct(short_answer(["Jupiter"], "Saturn")))
        self.assertFalse(is_answer_correct(short_answer(["Jupiter"], "")))
        self.assertFalse(is_answer_correct(short_answer(["Jupiter"], "   ")))


class HelperTests(SimpleTestCase):
    def test_normalize_answer(self):
        self.assertEqual(normalize_answer("  Hello   WORLD "), "hello world")

    def test_parse_option_lines(self):
        self.assertEqual(
            parse_option_lines("*Paris\n  London \n\n* Berlin\n*"),
            [("Paris", True), ("London", False), ("Berlin", True)],
        )