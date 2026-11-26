import csv
import io
import zipfile
from openpyxl import load_workbook
from fastapi import HTTPException
from sqlalchemy import select
from app.models import MeasurementUnit, KpaDefinition
from app.schemas.performance import KpaInput
from app.services.performance import save_master
from app.repositories.foundation import serialize


def parse_file(content, filename):
    if filename.lower().endswith(".csv"):
        rows = []
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            rows.append(row)
            if len(rows) > 500:
                raise ValueError("Maximum 500 rows")
    elif filename.lower().endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024:
                raise ValueError("Expanded workbook exceeds 20 MB")
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        try:
            iterator = workbook.active.iter_rows(values_only=True)
            # The heading row is the first non-empty row; spreadsheets often start with a blank line.
            headers = next((values for values in iterator if any(v is not None for v in values)), ())
            rows = []
            for values in iterator:
                if any(v is not None for v in values):
                    # Unnamed (blank-heading) columns are ignored.
                    rows.append({h: v for h, v in zip(headers, values) if h is not None})
                if len(rows) > 500:
                    raise ValueError("Maximum 500 rows")
        finally:
            workbook.close()
    else:
        raise ValueError("Upload a CSV or XLSX file")
    if not rows:
        raise ValueError("File contains no data rows")
    return rows


def directory_rows(db, user, content, filename):
    try:
        parsed = parse_file(content, filename)
    except Exception as error:
        raise HTTPException(422, str(error))
    rows = []
    errors = []
    seen = set()
    units = {
        r.code: r
        for r in db.scalars(
            select(MeasurementUnit).where(
                MeasurementUnit.organization_id == user.organization_id
            )
        )
    }
    for index, row in enumerate(parsed, 2):
        try:
            code = str(row.get("KPA Code") or "").strip()
            if code in seen:
                raise ValueError("Duplicate KPA code in file")
            seen.add(code)
            unit = units.get(str(row.get("UOM Code") or "").strip())
            if not unit or not unit.is_active:
                raise ValueError("UOM Code must match an active unit")
            flag = str(row.get("Evidence Required", "true")).strip().lower()
            if flag not in ("true", "false", "yes", "no"):
                raise ValueError("Evidence Required must be true or false")
            existing = db.scalar(
                select(KpaDefinition).where(
                    KpaDefinition.organization_id == user.organization_id,
                    KpaDefinition.code == code,
                )
            )
            data = KpaInput(
                code=code,
                name=str(row.get("KPA Name") or ""),
                description=str(row.get("Description") or "") or None,
                unit_id=unit.id,
                evidence_required=flag in ("true", "yes"),
                is_active=existing.is_active if existing else True,
                # keep the project-wise / Project Manager settings made in the KPA Library
                project_wise=bool(existing.project_wise) if existing else False,
                assign_to_pm=bool(existing.assign_to_pm) if existing else False,
                pm_scope=(existing.pm_scope or "ongoing") if existing else "ongoing",
                version=existing.version if existing else None,
            )
            rows.append(
                {
                    "data": data,
                    "id": existing.id if existing else None,
                    "unit": unit.name,
                }
            )
        except Exception as error:
            errors.append({"row": index, "message": str(error)})
    return rows, errors


def directory_state(rows):
    return [{"data": r["data"].model_dump(mode="json"), "id": r["id"]} for r in rows]


def save_directory(db, request, user, rows):
    for row in rows:
        save_master(db, request, user, KpaDefinition, row["data"], row["id"])
