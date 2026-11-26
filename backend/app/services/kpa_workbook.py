"""Inspect all source sheets and retain unmapped historical actuals as provenance."""

import hashlib
import io
import re
import zipfile
from datetime import datetime, date, timedelta
from openpyxl import load_workbook
from sqlalchemy import select
from fastapi import HTTPException
from app.models import KpaWorkbookImport, KpaDefinition, MeasurementUnit
from app.core.security import aware
from app.db.base import utcnow
from app.services import performance as perf
from app.services.audit import record
from app.repositories.foundation import serialize

ALIASES = {
    "code": {"kpacode", "kpaid", "activitycode", "activityid", "accode", "acid"},
    "description": {
        "kpadescription",
        "kpaname",
        "activitydescription",
        "activityname",
        "description",
    },
    "unit": {"uom", "unit", "unitofmeasurement", "unitofmeasure", "uomcode", "kpaunit"},
    "financial_year": {"financialyear", "fy", "year"},
    "department": {"department", "departmentname", "darpandeptname"},
    "project": {"project", "projectname", "package", "projectpackage"},
}


def normalized(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def preview(db, request, user, content, filename):
    perf.admin(user)
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(422, "Upload the original XLSX workbook")
    sha = hashlib.sha256(content).hexdigest()
    existing = db.scalar(
        select(KpaWorkbookImport).where(
            KpaWorkbookImport.organization_id == user.organization_id,
            KpaWorkbookImport.sha256 == sha,
        )
    )
    if existing and existing.status == "Imported":
        raise HTTPException(409, "This workbook has already been imported")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if (
                len(archive.infolist()) > 5000
                or sum(i.file_size for i in archive.infolist()) > 30 * 1024 * 1024
            ):
                raise ValueError("Expanded workbook exceeds limits")
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except Exception:
        raise HTTPException(422, "Workbook is invalid or exceeds expanded size limits")
    rows, errors, sheets, seen = [], [], [], set()
    units = list(
        db.scalars(
            select(MeasurementUnit).where(
                MeasurementUnit.organization_id == user.organization_id,
                MeasurementUnit.is_active.is_(True),
            )
        )
    )
    try:
        for sheet in book.worksheets:
            iterator = sheet.iter_rows(values_only=True)
            headers, mapping, header_row = [], {}, 0
            for index, values in enumerate(iterator, 1):
                if index > 30:
                    break
                candidates = {
                    field: next(
                        (i for i, v in enumerate(values) if normalized(v) in aliases),
                        None,
                    )
                    for field, aliases in ALIASES.items()
                }
                if (
                    candidates["code"] is not None
                    and candidates["description"] is not None
                ):
                    headers = [str(v or "") for v in values]
                    mapping = candidates
                    header_row = index
                    break
            sheets.append(
                {"name": sheet.title, "headers": headers, "header_row": header_row}
            )
            if not mapping:
                errors.append(
                    {
                        "sheet": sheet.title,
                        "row": 0,
                        "message": "KPA code and description columns were not identified. Rename them KPA Code / KPA Description, or import a selected data sheet.",
                    }
                )
                continue
            for row_number, values in enumerate(iterator, header_row + 1):
                if not any(v is not None for v in values):
                    continue
                if len(rows) >= 2000:
                    raise HTTPException(422, "Maximum 2,000 KPA rows")

                def value(field):
                    i = mapping.get(field)
                    return values[i] if i is not None and i < len(values) else None

                code = value("code")
                if isinstance(code, float) and code.is_integer():
                    code = int(code)
                code = str(code) if code is not None else ""
                description = str(value("description") or "")
                unit_name = str(value("unit") or "")
                unit_key = (
                    "nos"
                    if normalized(unit_name) == "number"
                    else normalized(unit_name)
                )
                unit = next(
                    (
                        u
                        for u in units
                        if unit_key in {normalized(u.code), normalized(u.name)}
                    ),
                    None,
                )
                row_errors = []
                if (
                    not code
                    or len(code) > 40
                    or not re.fullmatch(r"[A-Za-z0-9_-]+", code)
                ):
                    row_errors.append("Missing or invalid original KPA code")
                if code in seen:
                    row_errors.append("Duplicate KPA code; reconcile the source rows")
                seen.add(code)
                if not description or len(description) > 4000:
                    row_errors.append("Missing or oversized description")
                if not unit:
                    row_errors.append(
                        "UoM is not an active unit; configure it before importing"
                    )
                historical = {}
                for i, header in enumerate(headers):
                    if i >= len(values):
                        continue
                    if any(
                        month in normalized(header)
                        for month in ("april", "apr", "may", "june", "jun")
                    ):
                        raw = values[i]
                        historical[header] = (
                            raw.isoformat()
                            if isinstance(raw, (date, datetime))
                            else raw
                        )
                        if isinstance(raw, str) and raw.startswith("="):
                            row_errors.append(
                                "Historical actual formula requires verified cached/exported values"
                            )
                existing_kpa = db.scalar(
                    select(KpaDefinition).where(
                        KpaDefinition.organization_id == user.organization_id,
                        KpaDefinition.code == code,
                    )
                )
                if (
                    existing_kpa
                    and existing_kpa.description not in (None, description)
                    and existing_kpa.name != description
                ):
                    row_errors.append(
                        "Existing KPA description differs; no automatic overwrite"
                    )
                fy = value("financial_year")
                fy = (
                    f"{int(fy)-1}–{int(fy)}"
                    if isinstance(fy, (int, float)) and 2000 <= fy <= 2100
                    else (str(fy) if fy else None)
                )
                rows.append(
                    {
                        "sheet": sheet.title,
                        "row": row_number,
                        "code": code,
                        "description": description,
                        "unit_id": unit.id if unit else None,
                        "unit": unit_name,
                        "financial_year": fy,
                        "department": str(value("department") or ""),
                        "project": str(value("project") or ""),
                        "historical_actuals": historical,
                        "existing_id": existing_kpa.id if existing_kpa else None,
                        "original_values": {
                            header: (
                                values[i].isoformat()
                                if isinstance(values[i], (date, datetime))
                                else values[i]
                            )
                            for i, header in enumerate(headers)
                            if i < len(values)
                        },
                        "existing_version": (
                            existing_kpa.version if existing_kpa else None
                        ),
                    }
                )
                errors.extend(
                    {"sheet": sheet.title, "row": row_number, "message": msg}
                    for msg in row_errors
                )
    finally:
        book.close()
    if not rows:
        errors.append({"row": 0, "message": "No KPA rows identified"})
    payload = {
        "sheets": sheets,
        "rows": rows,
        "errors": errors,
        "history_mapping": "Unattributed source values; no employee actual records created",
    }
    row = existing or KpaWorkbookImport(
        organization_id=user.organization_id,
        filename=filename[:240],
        sha256=sha,
        created_by=user.id,
    )
    row.payload = payload
    row.updated_by = user.id
    db.add(row)
    db.flush()
    record(
        db,
        request,
        user,
        "kpa.workbook_preview",
        row,
        new={"sha256": sha, "rows": len(rows), "errors": len(errors)},
    )
    return serialize(row)


def confirm(db, request, user, key):
    perf.admin(user)
    perf.lock(db, user)
    row = db.scalar(
        select(KpaWorkbookImport).where(
            KpaWorkbookImport.id == key,
            KpaWorkbookImport.organization_id == user.organization_id,
            KpaWorkbookImport.created_by == user.id,
        )
    )
    if not row:
        raise HTTPException(404, "Preview not found")
    if row.status != "Preview":
        raise HTTPException(409, "Workbook already imported")
    if aware(row.updated_at) + timedelta(minutes=30) < utcnow():
        raise HTTPException(409, "Preview expired; upload again")
    if row.payload.get("kind", "library") != "library":
        raise HTTPException(422, "This is not a library import")
    if row.payload["errors"]:
        raise HTTPException(422, "Resolve all preview errors before importing")
    created = 0
    retained = 0
    for source in row.payload["rows"]:
        existing = db.scalar(
            select(KpaDefinition).where(
                KpaDefinition.organization_id == user.organization_id,
                KpaDefinition.code == source["code"],
            )
        )
        if existing:
            if (
                existing.id != source["existing_id"]
                or existing.version != source["existing_version"]
            ):
                raise HTTPException(409, "Library changed after preview; upload again")
            retained += 1
            continue
        unit = db.get(MeasurementUnit, source["unit_id"])
        if not unit or not unit.is_active:
            raise HTTPException(409, "Unit changed after preview")
        kpa = KpaDefinition(
            organization_id=user.organization_id,
            code=source["code"],
            name=source["description"][:160],
            description=source["description"],
            unit_id=source["unit_id"],
            financial_year=source["financial_year"],
            category="Other",
            reporting_frequency="Monthly",
            aggregation_method="Manual",
            evidence_required=True,
            created_by=user.id,
            updated_by=user.id,
        )
        db.add(kpa)
        db.flush()
        created += 1
        record(
            db,
            request,
            user,
            "kpa.workbook_created",
            kpa,
            new={"source": source, "import_id": row.id},
        )
    row.status = "Imported"
    row.updated_by = user.id
    record(
        db,
        request,
        user,
        "kpa.workbook_imported",
        row,
        new={
            "created": created,
            "retained": retained,
            "history_mapping": "Unattributed",
        },
    )
    return {
        "created": created,
        "retained": retained,
        "import_id": row.id,
        "historical_actuals": "Retained as source provenance; employee mapping required",
    }
