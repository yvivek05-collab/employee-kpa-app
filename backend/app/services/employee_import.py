"""Bounded employee list parsing and transactional preview/import."""

import csv
import hashlib
import io
import zipfile
from datetime import date, datetime, timedelta

import jwt
from fastapi import HTTPException
from openpyxl import load_workbook, Workbook
from pydantic import ValidationError
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.base import utcnow
from app.models import OrganizationNode, Employee
from app.schemas.foundation import EmployeeDetailsInput
from app.services.foundation import save_employee, simple_employee_input

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
COLUMNS = [
    "employee_number",
    "plant_employee_id",
    "full_name",
    "department_name",
    "designation_name",
    "mobile",
    "email",
]
HEADINGS = ["SAIL PL NO", "RSP PL NO", "NAME", "DEPARTMENT", "DESIGNATION", "MOBILE NO"]
HEADER_ALIASES = dict(zip([h.lower() for h in HEADINGS], COLUMNS))
HEADER_ALIASES.update(
    {
        "sail_personal_id": "employee_number",
        "employee_name": "full_name",
        "plant_id": "plant_employee_id",
        "mobile_number": "mobile",
        "email id": "email",
        "email_id": "email",
    }
)
REQUIRED = {"employee_number", "full_name"}
TABLE_HEADINGS = ["SAIL Personal Number", "Employee Name", "DEPARTMENT", "DESIGNATION", "Email ID", "MOBILE NO"]
HEADER_ALIASES.update({"sail personal number": "employee_number", "employee name": "full_name"})


def template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Employees"
    sheet.append(TABLE_HEADINGS)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:F1"
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="173A4E")
        sheet.column_dimensions[get_column_letter(cell.column)].width = 28
    # Text formatting preserves employee numbers and phone numbers with leading zeros.
    for row in sheet.iter_rows(min_row=2, max_row=501, max_col=len(TABLE_HEADINGS)):
        for cell in row:
            cell.number_format = "@"
    instructions = workbook.create_sheet("Instructions")
    for line in [
        "Columns match Employee Master: SAIL Personal Number, Employee Name, DEPARTMENT, DESIGNATION, Email ID, MOBILE NO.",
        "Required: SAIL Personal Number and Employee Name. Department, designation, email ID and mobile may be blank.",
        "Keep SAIL Personal Numbers and mobile numbers as text to preserve leading zeros.",
        "DEPARTMENT and DESIGNATION must match an existing active master code or unique name. Plant is inferred from department.",
        "Assign Reporting and Reviewing Officers separately through Organization Structure / Reporting Hierarchy.",
        "New employees only. Duplicate SAIL Personal Numbers are rejected.",
        "Maximum 500 employees and 2 MB per file. XLSX and UTF-8 CSV supported. No formulas.",
        "Preview saves nothing; confirmation saves all rows together only if every row is valid.",
        "Login accounts are provisioned separately. Employees sign in with SAIL PL NO; email is not required.",
    ]:
        instructions.append([line])
    instructions.column_dimensions["A"].width = 120
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def clean(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip() if value is not None else ""


def parse(content, filename):
    extension = filename.lower().rsplit(".", 1)[-1]
    if extension not in ("csv", "xlsx"):
        raise HTTPException(422, "Upload an .xlsx or UTF-8 .csv file")
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(422, "File must be non-empty and no larger than 2 MB")
    workbook = None
    try:
        if extension == "xlsx":
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if (
                    sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024
                    or len(archive.infolist()) > 200
                ):
                    raise HTTPException(422, "Workbook expands beyond the allowed size")
            workbook = load_workbook(
                io.BytesIO(content), read_only=True, data_only=False, keep_links=False
            )
            sheet = (
                workbook["Employees"]
                if "Employees" in workbook.sheetnames
                else workbook.active
            )
            sheet.reset_dimensions()
            source = sheet.iter_rows(values_only=True)
        else:
            source = csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        headers = [
            HEADER_ALIASES.get(clean(v).lower(), clean(v).lower())
            for v in next(source, [])
        ]
        while headers and not headers[-1]:
            headers.pop()
        if (
            not REQUIRED.issubset(headers)
            or len(headers) != len(set(headers))
            or any(h not in COLUMNS for h in headers)
        ):
            raise HTTPException(
                422,
                "Invalid column headings. Download the latest template; SAIL Personal Number and Employee Name are required",
            )
        rows = []
        for line_number, values in enumerate(source, start=2):
            if line_number > 2001:
                raise HTTPException(
                    422, "Worksheet contains too many rows, including blank rows"
                )
            cells = [clean(v) for v in values]
            if not any(cells):
                continue
            if len(rows) >= MAX_ROWS:
                raise HTTPException(422, "Import a maximum of 500 employees per file")
            if any(cells[len(headers) :]):
                raise HTTPException(
                    422, f"Row {line_number}: data found outside the template columns"
                )
            if any(len(v) > 2000 for v in cells):
                raise HTTPException(
                    422, f"Row {line_number}: a cell exceeds 2,000 characters"
                )
            row = dict(zip(headers, cells))
            rows.append((line_number, row))
        if not rows:
            raise HTTPException(
                422, "No employee rows found. Fill in the template before uploading"
            )
        return rows
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            422, "Unable to read file. Use an unencrypted XLSX or UTF-8 CSV template"
        )
    finally:
        if workbook:
            workbook.close()


def employee_input(db, user, raw, request=None, create_masters=False, plant_name="", created=None):
    if any(v.startswith("=") for v in raw.values()):
        raise HTTPException(422, "Formulas are not allowed; paste values instead")
    if not raw.get("full_name"):
        raise HTTPException(422, "NAME is required")
    values = {
        k: v
        for k, v in raw.items()
        if v and k not in ("department_name", "designation_name")
    }
    for kind in ["department", "designation"]:
        value = raw.get(kind + "_name", "").strip()
        if not value:
            continue
        base = select(OrganizationNode).where(
            OrganizationNode.organization_id == user.organization_id,
            OrganizationNode.kind == kind,
            OrganizationNode.is_active.is_(True),
        )
        match = db.scalar(base.where(func.lower(OrganizationNode.code) == value.lower()))
        if not match:
            matches = db.scalars(base.where(func.lower(OrganizationNode.name) == value.lower())).all()
            if not matches and create_masters:
                from app.core.permissions import scopes
                from app.schemas.foundation import NodeInput
                from app.services.foundation import save_node
                if 'organization' not in scopes(user, 'organization.edit'):
                    raise HTTPException(403, 'Creating missing masters requires organisation edit permission')
                def add(kind, name, parent_id=None):
                    code = 'IMP-' + hashlib.sha256((kind + ':' + name.casefold()).encode()).hexdigest()[:20]
                    row = save_node(db, request, user, NodeInput(kind=kind, code=code, name=name, parent_id=parent_id))
                    created.append({'kind': kind, 'name': name})
                    return row
                parent_id = None
                if kind == 'department':
                    plants = list(db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == user.organization_id, OrganizationNode.kind == 'plant', OrganizationNode.is_active.is_(True))))
                    matching = [p for p in plants if p.name.casefold() == plant_name.strip().casefold() or p.code.casefold() == plant_name.strip().casefold()]
                    if matching:
                        parent_id = matching[0].id
                    elif len(plants) == 1 and not plant_name.strip():
                        parent_id = plants[0].id
                    elif plant_name.strip():
                        parent_id = add('plant', plant_name.strip()).id
                    else:
                        raise HTTPException(422, 'Enter the plant name for new departments')
                matches = [add(kind, value, parent_id)]
            if len(matches) != 1:
                raise HTTPException(
                    422,
                    f"{kind.upper()} must match an active master code or unique name",
                )
            match = matches[0]
        values[kind + "_id"] = match.id
    return simple_employee_input(db, user, EmployeeDetailsInput.model_validate(values))


def validate_and_save(db, request, user, rows, commit=False, create_masters=False, plant_name=""):
    created = []
    # One outer savepoint contains employee/history/audit writes. Preview always rolls it back.
    batch = db.begin_nested()
    results = []
    seen_numbers, seen_plant_ids = set(), set()
    try:
        # Resolve references before writes: row order must not change officer validation.
        inputs = []
        for line, raw in rows:
            try:
                number = raw.get("employee_number", "")
                if (
                    number in seen_numbers
                    or (raw.get("plant_employee_id") and raw.get("plant_employee_id") in seen_plant_ids)
                ):
                    raise HTTPException(
                        422,
                        "Duplicate SAIL PL NO or RSP PL NO within this file",
                    )
                seen_plant_ids.add(raw.get("plant_employee_id"))
                seen_numbers.add(number)
                inputs.append(employee_input(db, user, raw, request, create_masters, plant_name, created))
            except (HTTPException, ValidationError) as exc:
                inputs.append(exc)
        for (line, raw), data in zip(rows, inputs):
            result = {
                "row": line,
                "employee_number": raw.get("employee_number", ""),
                "full_name": raw.get("full_name", ""),
                "plant_employee_id": raw.get("plant_employee_id", ""),
                "mobile": raw.get("mobile", ""),
                "email": raw.get("email", ""),
                "department_name": raw.get("department_name", ""),
                "designation_name": raw.get("designation_name", ""),
                "errors": [],
            }
            try:
                if isinstance(data, Exception):
                    raise data
                with db.begin_nested():
                    save_employee(db, request, user, data)
                    db.flush()
            except ValidationError as exc:
                result["errors"] = [
                    f'{".".join(map(str,e["loc"]))}: {e["msg"]}' for e in exc.errors()
                ]
            except HTTPException as exc:
                result["errors"] = [str(exc.detail)]
            except IntegrityError:
                result["errors"] = [
                    "SAIL PL NO or RSP PL NO already exists, or a reference is invalid"
                ]
            results.append(result)
        invalid = sum(bool(r["errors"]) for r in results)
        if commit and not invalid:
            batch.commit()
        else:
            batch.rollback()
        if commit and any(e.startswith("User limit reached") for r in results for e in r["errors"]):
            from app.services.tenancy import record_limit_notice
            record_limit_notice(db, user.organization_id)
        return {
            "masters_to_create": created,
            "rows": results,
            "total": len(results),
            "valid": len(results) - invalid,
            "invalid": invalid,
            "imported": len(results) if commit and not invalid else 0,
        }
    except Exception:
        batch.rollback()
        raise


def preview_token(content, user, create_masters=False, plant_name=""):
    return jwt.encode(
        {
            "sub": user.id,
            "org": user.organization_id,
            "sha256": hashlib.sha256(content).hexdigest(),
            "purpose": "employee-import",
            "create_masters": create_masters,
            "plant_name": plant_name,
            "exp": utcnow() + timedelta(minutes=15),
        },
        settings().jwt_secret,
        algorithm="HS256",
    )


def verify_preview(token, content, user, create_masters=False, plant_name=""):
    try:
        payload = jwt.decode(
            token,
            settings().jwt_secret,
            algorithms=["HS256"],
            options={"require": ["sub", "org", "sha256", "purpose", "exp"]},
        )
        if (
            payload["sub"] != user.id
            or payload["org"] != user.organization_id
            or payload["purpose"] != "employee-import"
            or payload["sha256"] != hashlib.sha256(content).hexdigest()
            or payload.get("create_masters", False) != create_masters
            or payload.get("plant_name", "") != plant_name
        ):
            raise ValueError()
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(
            409,
            "Preview expired or file changed. Validate this file again before importing",
        )
