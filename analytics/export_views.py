import csv
import io

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_safe
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from .services.exports import REPORTS, safe_cell

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@login_required
@require_safe
def export_csv(request, report):
    spec = REPORTS.get(report)  # sirf registry ke slugs: filename bhi isi se banta hai
    if spec is None:
        raise Http404("Unknown report.")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="studyvault-{spec.slug}.csv"'
    response.write("\ufeff")  # Excel mein Hindi/Unicode sahi khulne ke liye
    writer = csv.writer(response)
    writer.writerow(spec.headers)
    for row in spec.rows(request.user):
        writer.writerow([safe_cell(value) for value in row])
    return response


def _xlsx_value(value):
    value = safe_cell(value)
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)  # control characters Excel file todte hain
    return value


@login_required
@require_safe
def export_xlsx(request):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for spec in REPORTS.values():
        sheet = workbook.create_sheet(title=spec.sheet)
        sheet.append(spec.headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in spec.rows(request.user):
            sheet.append([_xlsx_value(value) for value in row])
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
    response["Content-Disposition"] = 'attachment; filename="studyvault-progress.xlsx"'
    return response