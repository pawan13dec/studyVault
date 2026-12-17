import csv
import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from analytics.models import StudySession
from analytics.services.exports import REPORTS, safe_cell
from assessments.models import QuizAttempt
from interview.models import InterviewQuestion, PracticeRecord
from learning.models import Subject
from planner.models import StudyTask
from revision.models import Flashcard, ReviewRecord

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def read_csv(response):
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))


class ExportTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.python = Subject.objects.create(owner=self.alice, name="Python")
        self.client.force_login(self.alice)

    def seed(self):
        StudySession.objects.create(owner=self.alice, studied_on=self.today, minutes=45, subject=self.python, note="Chapter 1")
        StudySession.objects.create(owner=self.bob, studied_on=self.today, minutes=999, note="BOB SECRET")
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Django quiz", status="submitted", subject=self.python,
                                   submitted_at=timezone.now(), score_percent=Decimal("80.00"), passed=True,
                                   correct_count=8, wrong_count=2, total_questions=10)
        card = Flashcard.objects.create(owner=self.alice, front="What is ORM?", back="x")
        ReviewRecord.objects.create(owner=self.alice, card=card, rating="easy", interval_before=0, interval_after=3,
                                    ease_after="2.65", due_after=self.today + timedelta(days=3))
        StudyTask.objects.create(owner=self.alice, title="Read docs", status="done", subject=self.python)
        question = InterviewQuestion.objects.create(owner=self.alice, text="What is a closure?", category="javascript")
        PracticeRecord.objects.create(owner=self.alice, question=question, result="mastered")


class SafeCellTests(TestCase):
    def test_formula_like_text_is_neutralised(self):
        for dangerous in ("=1+1", "+cmd", "-2+3", "@SUM(A1)", "\tTab", "=HYPERLINK(\"http://evil\")"):
            self.assertEqual(safe_cell(dangerous), "'" + dangerous)

    def test_normal_values_are_unchanged(self):
        for value in ("Hello", "a=b", "", 5, 3.5, None):
            self.assertEqual(safe_cell(value), value)


class CsvExportTests(ExportTestCase):
    def test_every_report_downloads_as_an_attachment_with_a_header(self):
        self.seed()
        for slug, report in REPORTS.items():
            response = self.client.get(reverse("analytics:export_csv", args=[slug]))
            self.assertEqual(response.status_code, 200, slug)
            self.assertTrue(response["Content-Type"].startswith("text/csv"), slug)
            self.assertIn(f'filename="studyvault-{slug}.csv"', response["Content-Disposition"], slug)
            self.assertEqual(read_csv(response)[0], report.headers, slug)

    def test_session_rows_contain_only_the_users_own_data(self):
        self.seed()
        rows = read_csv(self.client.get(reverse("analytics:export_csv", args=["study-sessions"])))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1], [self.today.isoformat(), "45", "Manual entry", "Python", "", "", "Chapter 1"])
        everything = "".join(
            self.client.get(reverse("analytics:export_csv", args=[slug])).content.decode("utf-8-sig") for slug in REPORTS
        )
        self.assertNotIn("BOB SECRET", everything)
        self.assertNotIn("999", everything)

    def test_other_reports_have_the_expected_rows(self):
        self.seed()
        quiz = read_csv(self.client.get(reverse("analytics:export_csv", args=["quiz-attempts"])))[1]
        self.assertEqual((quiz[1], quiz[2], quiz[4], quiz[5], quiz[6], quiz[7]), ("Django quiz", "Python", "80.0", "Yes", "8", "2"))
        review = read_csv(self.client.get(reverse("analytics:export_csv", args=["flashcard-reviews"])))[1]
        self.assertEqual((review[1], review[2], review[3]), ("What is ORM?", "Easy", "3"))
        task = read_csv(self.client.get(reverse("analytics:export_csv", args=["tasks"])))[1]
        self.assertEqual((task[0], task[1], task[6]), ("Read docs", "Done", "Python"))
        practice = read_csv(self.client.get(reverse("analytics:export_csv", args=["interview-practice"])))[1]
        self.assertEqual((practice[1], practice[2], practice[3]), ("What is a closure?", "JavaScript", "Mastered"))
        progress = read_csv(self.client.get(reverse("analytics:export_csv", args=["subject-progress"])))[1]
        self.assertEqual((progress[0], progress[6]), ("Python", "45"))

    def test_formula_injection_is_neutralised_in_csv(self):
        StudySession.objects.create(owner=self.alice, studied_on=self.today, minutes=10, note='=HYPERLINK("http://evil","x")')
        rows = read_csv(self.client.get(reverse("analytics:export_csv", args=["study-sessions"])))
        self.assertTrue(rows[1][6].startswith("'="))

    def test_empty_report_has_only_the_header(self):
        rows = read_csv(self.client.get(reverse("analytics:export_csv", args=["tasks"])))
        self.assertEqual(len(rows), 1)

    def test_unknown_reports_return_404(self):
        for slug in ("all", "users", "study_sessions", "nonsense"):
            self.assertEqual(self.client.get(reverse("analytics:export_csv", args=[slug])).status_code, 404, slug)

    def test_exports_require_login_and_get(self):
        url = reverse("analytics:export_csv", args=["tasks"])
        self.assertEqual(self.client.post(url).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class ExcelExportTests(ExportTestCase):
    def workbook(self):
        response = self.client.get(reverse("analytics:export_xlsx"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml.sheet", response["Content-Type"])
        self.assertIn('filename="studyvault-progress.xlsx"', response["Content-Disposition"])
        return load_workbook(io.BytesIO(response.content))

    def test_workbook_has_one_sheet_per_report_with_own_data(self):
        self.seed()
        book = self.workbook()
        self.assertEqual(book.sheetnames, [report.sheet for report in REPORTS.values()])
        sheet = book["Study sessions"]
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual([cell.value for cell in sheet[1]], REPORTS["study-sessions"].headers)
        self.assertEqual((sheet["B2"].value, sheet["D2"].value, sheet["G2"].value), (45, "Python", "Chapter 1"))
        texts = [cell.value for sheet in book.worksheets for row in sheet.iter_rows() for cell in row]
        self.assertNotIn("BOB SECRET", texts)

    def test_formula_text_is_stored_as_text_not_as_a_formula(self):
        StudySession.objects.create(owner=self.alice, studied_on=self.today, minutes=10, note="=1+1")
        cell = self.workbook()["Study sessions"]["G2"]
        self.assertEqual(cell.value, "'=1+1")
        self.assertEqual(cell.data_type, "s")

    def test_control_characters_do_not_break_the_file(self):
        StudySession.objects.create(owner=self.alice, studied_on=self.today, minutes=10, note="bad\x00char\x07")
        self.assertEqual(self.workbook()["Study sessions"]["G2"].value, "badchar")

    def test_excel_export_requires_login_and_get(self):
        url = reverse("analytics:export_xlsx")
        self.assertEqual(self.client.post(url).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")