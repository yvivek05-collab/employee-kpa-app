import io
import zipfile
from uuid import uuid4
from xml.sax.saxutils import escape
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from app.services.hierarchy import snapshot, validate
from app.schemas.hierarchy import PersonInput

EMPLOYEE_COLUMNS = ['SAIL Personal Number', 'Manager SAIL Personal Number', 'Position', 'Department Code', 'Designation Code', 'Unit Code', 'Project Codes', 'Reporting Officer 2 SAIL Personal Number', 'Remarks / Area']
AOR_COLUMNS = ['SAIL Personal Number', 'Responsibility ID', 'Responsibility', 'KPA Codes', 'Order']


def workbook(data, nodes, template=False):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Employees'
    sheet.append(EMPLOYEE_COLUMNS)
    aor = book.create_sheet('Responsibilities')
    aor.append(AOR_COLUMNS)
    directory = data['directory']
    employee = {e['id']: e for e in directory['employees']}
    codes = {kind: {r['id']: r.get('code', '') for r in directory[kind]} for kind in ['departments', 'designations', 'projects', 'kpas']}
    units = {n['id']: n['code'] for n in nodes}
    if not template:
        for p in data['people']:
            number = p['employee_number']
            sheet.append([number, employee.get(p['manager_id'], {}).get('employee_number', ''), p['position'], codes['departments'].get(p['department_id'], ''), codes['designations'].get(p['designation_id'], ''), units.get(p['node_id'], ''), ';'.join(codes['projects'].get(i, '') for i in p['project_ids']), employee.get(p.get('secondary_manager_id'), {}).get('employee_number', ''), p.get('remarks') or ''])
            for index, r in enumerate(p['responsibilities']):
                aor.append([number, r['id'], r['text'], ';'.join(codes['kpas'].get(k, '') for k in r['kpa_ids']), index + 1])
    for kind in ['employees', 'departments', 'designations', 'projects', 'kpas']:
        reference = book.create_sheet(kind.title() + ' Lookup')
        reference.append(['SAIL Personal Number' if kind == 'employees' else 'Code', 'Name'])
        for item in directory[kind]:
            reference.append([item.get('employee_number', item.get('code')), item['name']])
    reference = book.create_sheet('Units Lookup')
    reference.append(['Code', 'Name'])
    for n in nodes:
        reference.append([n['code'], n['name']])
    note = book.create_sheet('Instructions')
    for line in ['Use existing SAIL Personal Numbers; this workbook does not create employee master records.', 'Employees updates matching members; omitted employees are preserved. Remove positions in the chart.', 'Separate project and KPA codes with semicolons. Leave manager blank only for the selected head. A second reporting officer is optional.', 'Each responsibility is a separate row. Keep IDs from exports; leave ID blank for a new responsibility.', 'Responsibility rows replace the bullets for listed employees only; use the detail panel to clear every bullet.', 'Upload previews changes only. Click Save Structure and confirm to persist the staged chart.', 'Project links here are structure-version assignments; existing allocation and performance history are unchanged.']:
        note.append([line])
    for ws in book:
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.fill = PatternFill('solid', fgColor='152C4A')
            cell.font = Font(color='FFFFFF', bold=True)
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if cell.data_type == 'f' or (isinstance(cell.value, str) and cell.value.startswith(('=', '+', '-', '@'))):
                    cell.value = "'" + str(cell.value)
                cell.alignment = Alignment(vertical='top', wrap_text=True)
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 28 if ws.title != 'Instructions' else 110
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def parse_import(db, user, key, content):
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(413, 'Workbook must be smaller than 2 MB.')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 20 * 1024 * 1024:
                raise ValueError('Expanded workbook is too large')
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        if 'Employees' not in book or 'Responsibilities' not in book:
            raise ValueError('Use the downloaded template with Employees and Responsibilities sheets')
        def read(name, expected):
            ws = book[name]
            if ws.max_row and ws.max_row > 5001:
                raise ValueError('Maximum 5,000 rows per sheet')
            iterator = ws.iter_rows()
            header = [c.value for c in next(iterator)]
            if header[:len(expected)] != expected and not (name == 'Employees' and header == expected[:7]):
                raise ValueError('Unexpected columns in ' + name)
            result = []
            for row in iterator:
                if any(c.data_type == 'f' for c in row):
                    raise ValueError('Formulas are not accepted in upload data')
                values = [str(c.value).strip() if c.value is not None else '' for c in row[:len(expected)]]
                if any(values):
                    result.append(dict(zip(expected, values)))
            return result
        employee_rows = read('Employees', EMPLOYEE_COLUMNS)
        responsibility_rows = read('Responsibilities', AOR_COLUMNS)
        book.close()
    except (Exception,) as exc:
        raise HTTPException(422, f'Invalid Excel workbook: {exc}') from exc
    data = snapshot(db, user, key)
    directory = data['directory']
    numbers = {e['employee_number']: e['id'] for e in directory['employees']}
    lookups = {kind: {r['code']: r['id'] for r in directory[kind]} for kind in ['departments', 'designations', 'projects', 'kpas']}
    from app.models import NodeVersion
    from app.services.structure import rows
    lookups['units'] = {n.code: n.id for n in rows(db, NodeVersion, key)}
    def lookup(kind, code):
        if not code:
            return None
        if code not in lookups[kind]:
            raise HTTPException(422, f'Unknown {kind} code: {code}')
        return lookups[kind][code]
    def employee(number):
        if number not in numbers:
            raise HTTPException(422, 'Unknown SAIL Personal Number: ' + number)
        return numbers[number]
    def many(kind, text):
        return [lookup(kind, value.strip()) for value in text.split(';') if value.strip()]
    people = {p['employee_id']: PersonInput.model_validate({k: v for k, v in p.items() if k in PersonInput.model_fields}).model_dump() for p in data['people']}
    seen = set()
    for row in employee_rows:
        eid = employee(row['SAIL Personal Number'])
        if eid in seen:
            raise HTTPException(422, 'Duplicate SAIL Personal Number: ' + row['SAIL Personal Number'])
        seen.add(eid)
        people[eid] = {'employee_id': eid, 'manager_id': employee(row['Manager SAIL Personal Number']) if row['Manager SAIL Personal Number'] else None,
                       'secondary_manager_id': employee(row['Reporting Officer 2 SAIL Personal Number']) if row.get('Reporting Officer 2 SAIL Personal Number') else people.get(eid, {}).get('secondary_manager_id') if 'Reporting Officer 2 SAIL Personal Number' not in row else None,
                       'remarks': row.get('Remarks / Area', people.get(eid, {}).get('remarks')), 'position': row['Position'], 'department_id': lookup('departments', row['Department Code']), 'designation_id': lookup('designations', row['Designation Code']),
                       'node_id': lookup('units', row['Unit Code']), 'project_ids': many('projects', row['Project Codes']), 'responsibilities': people.get(eid, {}).get('responsibilities', [])}
    grouped = {}
    for row in responsibility_rows:
        eid = employee(row['SAIL Personal Number'])
        if eid not in people:
            raise HTTPException(422, 'Add the employee to the hierarchy before assigning responsibilities.')
        try:
            order = int(row['Order'] or 0)
        except ValueError:
            raise HTTPException(422, 'Responsibility order must be an integer.')
        grouped.setdefault(eid, []).append((order, {'id': row['Responsibility ID'] or str(uuid4()), 'text': row['Responsibility'], 'kpa_ids': many('kpas', row['KPA Codes'])}))
    for eid, items in grouped.items():
        people[eid]['responsibilities'] = [a for _, a in sorted(items, key=lambda x: x[0])]
    try:
        parsed = [PersonInput.model_validate(p) for p in people.values()]
    except ValueError as exc:
        raise HTTPException(422, 'Missing or invalid position / responsibility data.') from exc
    validate(db, user, key, parsed)
    return {'people': [p.model_dump() for p in parsed], 'updated': len(seen), 'responsibilities': len(responsibility_rows), 'version': data['version']}


def card_lines(p, names):
    """Text on one chart card. Reporting officer 2 is shown by name (no dotted line)."""
    lines = [p['name'], p['position'], p['employee_number'], names['departments'].get(p['department_id'], '')]
    if p.get('secondary_manager_name'):
        lines.append('RO-2: ' + p['secondary_manager_name'])
    return lines


def export(data, nodes, format, user):
    if format == 'xlsx':
        return workbook(data, nodes), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    if format in ('docx', 'pptx'):
        return office_export(data, nodes, format, user)
    from app.services.structure_export import layout
    directory = data['directory']
    names = {kind: {r['id']: r['name'] for r in directory[kind]} for kind in ['departments', 'projects']}
    people = data['people']
    chart_nodes = [{'id': p['employee_id'], 'parent_id': p['manager_id'], 'display_order': i, 'name': p.get('name', p['employee_id'])} for i, p in enumerate(people)]
    points, width, height = layout(chart_nodes)
    title = 'Organisation Structure'
    if format == 'png':
        from PIL import Image, ImageDraw, ImageFont
        if width * height > 40_000_000:
            raise HTTPException(422, 'Chart is too large for PNG. Download PDF or Excel.')
        image = Image.new('RGB', (int(width), int(height)), '#fffdf8')
        draw = ImageDraw.Draw(image)
        draw.text((20, 20), title, fill='#152c4a')
        for p in people:
            x, y = points[p['employee_id']]
            if p['manager_id'] in points:
                px, py = points[p['manager_id']]
                draw.line([(px, py + 45), (px, y - 55), (x, y - 55), (x, y - 35)], fill='#94a8c2', width=2)
            draw.rounded_rectangle((x - 110, y - 35, x + 110, y + 45), radius=8, fill='#f2f6fc', outline='#254d7f')
            for index, text in enumerate(card_lines(p, names)):
                draw.text((x - 100, y - 29 + index * 15), text[:32], fill='#152c4a')
        stream = io.BytesIO()
        image.save(stream, format='PNG')
        return stream.getvalue(), 'image/png'
    if format == 'pdf':
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A3, landscape
        from reportlab.lib.utils import simpleSplit
        stream = io.BytesIO()
        page_w, page_h = landscape(A3)
        pdf = canvas.Canvas(stream, pagesize=(page_w, page_h))
        pdf.setTitle(title)
        scale = min((page_w - 50) / width, (page_h - 80) / height, 1)
        pdf.setFont('Helvetica-Bold', 18)
        pdf.drawString(25, page_h - 30, title)
        pdf.saveState()
        pdf.translate(25, page_h - 55)
        pdf.scale(scale, -scale)
        for p in people:
            x, y = points[p['employee_id']]
            pdf.setStrokeColorRGB(.55, .65, .76)
            if p['manager_id'] in points:
                px, py = points[p['manager_id']]
                path = pdf.beginPath(); path.moveTo(px, py + 45); path.lineTo(px, y - 55); path.lineTo(x, y - 55); path.lineTo(x, y - 35); pdf.drawPath(path)
            pdf.setFillColorRGB(.95, .97, 1)
            pdf.roundRect(x - 110, y - 35, 220, 80, 8, fill=1)
            pdf.saveState(); pdf.translate(x - 100, y - 22); pdf.scale(1, -1)
            pdf.setFillColorRGB(.08, .16, .28); pdf.setFont('Helvetica', 9)
            for i, text in enumerate(card_lines(p, names)):
                pdf.drawString(0, -i * 13, text[:38])
            pdf.restoreState()
        pdf.restoreState()
        # Readable employee/AOR appendix remains useful when a large chart is scaled.
        y = 0
        for p in people:
            lines = [p['name'] + ' | ' + p['employee_number'] + ' | ' + p['position'],
                     'Projects: ' + ', '.join(names['projects'].get(i, '') for i in p['project_ids'])]
            kpas = {k['id']: k['code'] for k in directory['kpas']}
            lines += ['- ' + a['text'] + (' [KPA: ' + ', '.join(kpas.get(i, '') for i in a['kpa_ids']) + ']' if a['kpa_ids'] else '') for a in p['responsibilities']]
            for line in lines:
                for text in simpleSplit(line, 'Helvetica', 10, page_w - 60):
                    if y < 40:
                        pdf.showPage(); y = page_h - 40; pdf.setFont('Helvetica', 10)
                    pdf.drawString(30, y, text); y -= 15
            y -= 15
        pdf.save()
        return stream.getvalue(), 'application/pdf'
    raise HTTPException(422, 'Choose PDF, PNG, Excel, Word or PowerPoint.')


def office_export(data, nodes, format, user):
    """Produce editable employee text plus a full hierarchy overview."""
    from app.services.structure_export import layout
    people = data['people']
    by_id = {p['employee_id']: p for p in people}
    lookup = {kind: {r['id']: r['name'] for r in rows} for kind, rows in data['directory'].items()}
    metadata = data.get('structure', {})
    subtitle = f"Saved version {metadata.get('number', '')} · Effective {metadata.get('effective_from', '')}"
    def details(p):
        return [f"SAIL Personal Number: {p['employee_number']}", f"Position: {p['position']}",
                'Reports to: ' + by_id.get(p['manager_id'], {}).get('name', p.get('manager_name') or 'Head'),
                'Reporting officer 2: ' + by_id.get(p.get('secondary_manager_id'), {}).get('name', 'None'),
                'Remarks / Area: ' + (p.get('remarks') or ''),
                'Department: ' + lookup['departments'].get(p['department_id'], 'Not assigned'),
                'Projects: ' + (', '.join(lookup['projects'].get(i, '') for i in p['project_ids']) or 'None')]
    def responsibility(a):
        return a['text'] + (' — KPA: ' + ', '.join(lookup['kpas'].get(i, '') for i in a['kpa_ids']) if a['kpa_ids'] else '')
    stream = io.BytesIO()
    if format == 'docx':
        from docx import Document
        from docx.shared import Inches, Pt
        doc = Document()
        section = doc.sections[0]
        section.top_margin = section.bottom_margin = Inches(.7)
        doc.styles['Normal'].font.name = 'Calibri'
        doc.styles['Normal'].font.size = Pt(10)
        doc.add_heading('Organisation Structure', 0)
        doc.add_paragraph(subtitle)
        doc.add_paragraph('Reporting hierarchy and employee responsibilities for the selected saved structure version.')
        # The overview may be small for broad charts; every person has readable text below.
        try:
            chart, _ = export(data, nodes, 'png', user)
            doc.add_picture(io.BytesIO(chart), width=Inches(6))
        except HTTPException:
            doc.add_paragraph('The complete reporting hierarchy is listed in the employee details below.')
        for p in people:
            doc.add_heading(p['name'], level=1)
            for line in details(p):
                doc.add_paragraph(line)
            doc.add_heading('Areas of Responsibility', level=2)
            for a in p['responsibilities']:
                doc.add_paragraph(responsibility(a), style='List Bullet')
            if not p['responsibilities']:
                doc.add_paragraph('No responsibilities defined.')
        doc.save(stream)
        return stream.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
    import textwrap
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    navy, blue, ivory = RGBColor(23, 51, 84), RGBColor(54, 99, 155), RGBColor(250, 249, 245)
    def textbox(slide, x, y, w, h, text, size=16, bold=False):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        box.text_frame.word_wrap = True
        for index, line in enumerate(text.split('\n')):
            paragraph = box.text_frame.paragraphs[0] if not index else box.text_frame.add_paragraph()
            paragraph.text = line
            paragraph.font.size = Pt(size)
            paragraph.font.bold = bold
            paragraph.font.color.rgb = navy
        return box
    def slide(title):
        item = deck.slides.add_slide(deck.slide_layouts[6])
        item.background.fill.solid(); item.background.fill.fore_color.rgb = ivory
        textbox(item, .45, .25, 12.4, .55, title, 25, True)
        textbox(item, .45, 7.05, 12, .25, subtitle, 9)
        return item
    overview = slide('Organisation Structure')
    chart_nodes = [{'id': p['employee_id'], 'parent_id': p['manager_id'], 'display_order': i, 'name': p['name']} for i, p in enumerate(people)]
    points, width, height = layout(chart_nodes)
    scale = min(12.3 / width, 5.9 / height)
    for p in people:
        x, y = points[p['employee_id']]
        if p['manager_id'] in points:
            px, py = points[p['manager_id']]
            connector = overview.shapes.add_connector(MSO_CONNECTOR.ELBOW, Inches(.5 + px * scale), Inches(.9 + (py + 45) * scale), Inches(.5 + x * scale), Inches(.9 + (y - 35) * scale))
            connector.line.color.rgb = blue
    for p in people:
        x, y = points[p['employee_id']]
        shape = overview.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(.5 + (x - 110) * scale), Inches(.9 + (y - 35) * scale), Inches(220 * scale), Inches(80 * scale))
        shape.fill.solid(); shape.fill.fore_color.rgb = RGBColor(255, 255, 255); shape.line.color.rgb = blue
        shape.text_frame.margin_left = shape.text_frame.margin_right = Inches(.03)
        shape.text_frame.margin_top = shape.text_frame.margin_bottom = Inches(.02)
        shape.text_frame.word_wrap = True
        shape.text = p['name'] + '\n' + p['position'] + '\n' + p['employee_number'] + (('\nRO-2: ' + p['secondary_manager_name']) if p.get('secondary_manager_name') else '')
        for paragraph in shape.text_frame.paragraphs:
            paragraph.font.size = Pt(max(2, min(13, 900 * scale)))
            paragraph.font.color.rgb = navy
    # Paginate long AORs by wrapped lines so text stays legible and is never clipped.
    for p in people:
        lines = details(p) + ['Areas of Responsibility']
        lines += ['• ' + responsibility(a) for a in p['responsibilities']] or ['No responsibilities defined.']
        wrapped = [part for line in lines for part in (textwrap.wrap(line, width=105, replace_whitespace=False) or [''])]
        for start in range(0, len(wrapped), 16):
            item = slide(p['name'] + (' — continued' if start else ''))
            textbox(item, .6, 1.05, 12, 5.75, '\n'.join(wrapped[start:start + 16]), 17)
    deck.save(stream)
    return stream.getvalue(), 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
