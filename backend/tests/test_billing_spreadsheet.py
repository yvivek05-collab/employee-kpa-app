from io import BytesIO
from openpyxl import load_workbook
from test_performance import post


def test_billing_excel_round_trip_and_stale_protection(admin):
    project = post(admin, '/api/v1/monitoring/projects/quick', {'name':'Billing Excel project', 'cost':50})
    path = '/api/v1/monitoring/projects/' + project['id'] + '/billing'
    response = admin.get(path + '/spreadsheet')
    assert response.status_code == 200
    book = load_workbook(BytesIO(response.content))
    sheet = book['Billing Schedule']
    sheet.append([1, 'Engineering', 'A-10', 'Detailed engineering', 'No', None, 2, 500, 1000])
    out = BytesIO()
    book.save(out)
    result = admin.post(path + '/spreadsheet', content=out.getvalue())
    assert result.status_code == 200, result.text
    row = result.json()['data']['milestones'][0]
    assert (row['name'], row['billing_code'], row['quantity'], row['line_value']) == ('Engineering', 'A-10', 2, 1000)
    assert admin.post(path + '/spreadsheet', content=out.getvalue()).status_code == 409
    filled = load_workbook(BytesIO(admin.get(path + '/spreadsheet').content))
    assert filled['Billing Schedule']['B3'].value == 'Engineering'
    assert filled['Billing Schedule']['I3'].value == 1000
