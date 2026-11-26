"""Intelligent upload validation and reconciliation (2026-11-21).

Every KPA Library and KPA Target Sheet upload is compared with the database before anything is saved:

* Each row is classified as New, Existing (unchanged), Modified or Duplicate (repeated in the file),
  and validated: Error (cannot be saved until corrected), Conflict (inconsistent with the master data
  or other records; needs correction or an explicit confirmation), Warning / information, or OK.
* Every column is checked, including columns the template does not know (e.g. "Others"): they are
  validated and kept in the upload history.
* The preview shows, per column, the existing value, the uploaded value and whether it differs, plus
  the validation status and the recommended action. Authorised users Accept, Correct, Reject or Skip
  each row. Modified rows are never saved without an explicit Accept; rows with errors only after
  correction. Only accepted rows are saved, after validating them again against the current data.
* The upload (file name, checksum, uploader, time, every row, the decisions and the result) is kept
  in ``upload_batches`` and in the audit log; administrators are notified of conflicts and new data."""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.base import utcnow
from app.models import AppraisalCycle, BusinessRole, KpaDefinition, KpaFyTarget, MeasurementUnit, RoleKpaMapping
from app.models.project_kpa import UploadBatch

MAX_ROWS = 2000
ACTIONS = ("accept", "correct", "reject", "skip")
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0", ""}


# ------------------------------------------------------------------ helpers
def text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def read_table(content: bytes, filename: str) -> list[list]:
    """All non-empty rows of the first sheet (xlsx) or the CSV file, as lists of raw values."""
    name = (filename or "").lower()
    rows: list[list] = []
    if name.endswith(".csv"):
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(422, "The CSV file must be saved as UTF-8")
        for r in csv.reader(io.StringIO(decoded)):
            rows.append(list(r))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024:
                    raise HTTPException(422, "Expanded workbook exceeds 20 MB")
            # data_only: cells with formulas are read as the value Excel calculated (as the user sees it).
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "The file is not a readable Excel (.xlsx) workbook")
        try:
            for values in wb.worksheets[0].iter_rows(values_only=True):
                rows.append(list(values))
        finally:
            wb.close()
    else:
        raise HTTPException(422, "Upload a CSV or XLSX file")
    if len(rows) > MAX_ROWS + 5:
        raise HTTPException(422, f"Maximum {MAX_ROWS} rows per upload")
    return rows


def cell(column, existing=None, uploaded=None, issue=None, level=None, changed=None):
    e, u = (None if existing is None else str(existing)), (None if uploaded is None else str(uploaded))
    return {"column": column, "existing": e, "uploaded": u,
            "changed": bool(changed) if changed is not None else (e or "") != (u or ""), "issue": issue, "level": level}


LEVELS = {"error": 3, "conflict": 2, "warning": 1, "info": 0}


def finish_row(row: dict) -> dict:
    """Validation status and recommended action from the row's cell issues."""
    levels = [c["level"] for c in row["cells"] if c.get("level")] + [m["level"] for m in row.get("messages", [])]
    worst = max(levels, key=lambda l: LEVELS[l]) if levels else None
    if row["kind"] == "Duplicate":
        status = "Error"
    else:
        status = {"error": "Error", "conflict": "Conflict", "warning": "Warning", "info": "OK", None: "OK"}[worst]
    row["status"] = status
    if status == "Error":
        row["recommended"] = "Correct"
        row["recommendation"] = "Correct the highlighted values, or skip the row"
    elif status == "Conflict":
        row["recommended"] = "Correct"
        row["recommendation"] = "Check the conflict: correct it, or accept to confirm the uploaded value"
    elif row["kind"] == "Existing":
        row["recommended"] = "Skip"
        row["recommendation"] = "Same as the saved record: nothing to change"
    elif row["kind"] == "Modified":
        row["recommended"] = "Accept"
        row["recommendation"] = "Accept to overwrite the saved values (explicit confirmation needed)"
    else:
        row["recommended"] = "Accept"
        row["recommendation"] = "New record: accept to add it"
    return row


def counts_of(rows) -> dict:
    out = {"total": len(rows)}
    for r in rows:
        out[r["kind"]] = out.get(r["kind"], 0) + 1
        out["status_" + r["status"]] = out.get("status_" + r["status"], 0) + 1
    return out


# ------------------------------------------------------------------ KPA Library
KPA_COLUMNS = ["DARPAN_DEPT_CODE", "DARPAN_DEPT_NAME", "KPA_CODE", "KPA_NAME", "KPA_UNIT", "Role"]
KPA_FLAGS = {"Attachment Required": "evidence_required", "Project-wise": "project_wise", "Assign to Project Manager": "assign_to_pm"}
KPA_TEXT = {"Description": 2000}


def _yn(value) -> bool | None:
    v = text(value).casefold()
    if v in YES:
        return True
    if v in NO - {""}:
        return False
    return None


def split_roles(value) -> list[str]:
    """One or more roles in a cell, e.g. "Project Manager, Site Engineer" (as the KPA list download writes them)."""
    return [x.strip() for x in re.split(r"[,;\n]", value or "") if x.strip()]


def kpa_library_records(content, filename) -> tuple[list[str], list[dict]]:
    raw = read_table(content, filename)
    start = next((i for i, r in enumerate(raw) if any(text(v) for v in r)), None)
    if start is None:
        raise HTTPException(422, "File contains no data rows")
    headers = [text(h) for h in raw[start]]
    canon = {h.casefold(): h for h in KPA_COLUMNS + list(KPA_FLAGS) + list(KPA_TEXT)}
    headers = [canon.get(h.casefold(), h) for h in headers]
    if "KPA_CODE" not in headers or "KPA_NAME" not in headers:
        raise HTTPException(422, "Use the KPA Library template: the KPA_CODE and KPA_NAME columns are required")
    dup = sorted({h for h in headers if h and headers.count(h) > 1})
    if dup:
        raise HTTPException(422, "Repeated column heading(s): " + ", ".join(dup))
    records = []
    for n, values in enumerate(raw[start + 1:], start=start + 2):
        if not any(text(v) for v in values):
            continue
        rec = {h: values[i] if i < len(values) else None for i, h in enumerate(headers) if h}
        records.append({"row": n, "values": {k: text(v) for k, v in rec.items()}})
    if not records:
        raise HTTPException(422, "File contains no data rows")
    return [h for h in headers if h], merge_repeated(records)


def merge_repeated(records: list[dict]) -> list[dict]:
    """DARPAN lists often repeat a KPA code once per role. Rows with the same KPA_CODE become one KPA:
    the roles are combined, blanks are filled from the later rows, and the first row's other values win."""
    out, by_code = [], {}
    for rec in records:
        code = rec["values"].get("KPA_CODE", "").casefold()
        first = by_code.get(code) if code else None
        if first is None:
            if code:
                by_code[code] = rec
            out.append(rec)
            continue
        fv, v = first["values"], rec["values"]
        roles = split_roles(fv.get("Role", ""))
        for r in split_roles(v.get("Role", "")):
            if r.casefold() not in {x.casefold() for x in roles}:
                roles.append(r)
        if "Role" in fv or "Role" in v:
            fv["Role"] = ", ".join(roles)
        for k, val in v.items():
            if k == "Role" or not val:
                continue
            if not fv.get(k):
                fv[k] = val
            elif norm(fv[k]) != norm(val):
                first.setdefault("variants", set()).add(k)
        first.setdefault("merged_rows", []).append(rec["row"])
    return out


def kpa_library_reconcile(db, user, columns, records) -> list[dict]:
    from app.services import kpa_library as lib
    org = user.organization_id
    kpas = list(db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org, KpaDefinition.is_active.is_(True))))
    by_code = {k.code.casefold(): k for k in kpas}
    by_name: dict[str, list] = {}
    for k in kpas:
        by_name.setdefault(norm(k.name), []).append(k)
    units = list(db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == org, MeasurementUnit.is_active.is_(True))))
    unit_label = {u.id: (u.name if u.code.startswith("CUSTOM_") else u.code) for u in units}
    role_names = {r.name.casefold(): r.name for r in lib.roles(db, user)}
    business = {b.id: b for b in db.scalars(select(BusinessRole).where(BusinessRole.organization_id == org))}
    role_by_id = {r.id: r.name for r in lib.roles(db, user)}
    kpa_roles: dict[str, list[str]] = {}
    for m in db.scalars(select(RoleKpaMapping).where(RoleKpaMapping.organization_id == org, RoleKpaMapping.is_active.is_(True))):
        b = business.get(m.role_id)
        if b and b.code.startswith("SEC_") and b.code[4:] in role_by_id:
            kpa_roles.setdefault(m.kpa_id, []).append(role_by_id[b.code[4:]])
    dept_names: dict[str, set] = {}
    for k in kpas:
        if (k.darpan_dept_code or "").strip():
            dept_names.setdefault(k.darpan_dept_code.strip().casefold(), set()).add((k.darpan_dept_name or "").strip())
    extra = [c for c in columns if c not in KPA_COLUMNS and c not in KPA_FLAGS and c not in KPA_TEXT]
    seen_codes: dict[str, int] = {}
    file_names: dict[str, tuple[int, str]] = {}
    file_depts: dict[str, tuple[int, str]] = {}
    rows = []
    for rec in records:
        v, n = rec["values"], rec["row"]
        code = v.get("KPA_CODE", "")
        existing = by_code.get(code.casefold()) if code else None
        cells, messages = [], []
        kind = "Modified" if existing else "New"
        if rec.get("merged_rows"):
            more = rec["merged_rows"]
            messages.append({"level": "info", "text": f"Same KPA code also on row(s) {', '.join(map(str, more[:10]))}{'…' if len(more) > 10 else ''}: roles combined into one KPA"})
            if rec.get("variants"):
                messages.append({"level": "info", "text": f"Those rows differ in {', '.join(sorted(rec['variants']))}: the first row's value is used"})
        if code and code.casefold() in seen_codes:
            kind = "Duplicate"
            messages.append({"level": "error", "text": f"KPA_CODE {code} is repeated in the file (first on row {seen_codes[code.casefold()]})"})
        elif code:
            seen_codes[code.casefold()] = n
        # KPA_CODE
        issue = level = None
        if not code:
            issue, level = "KPA_CODE is missing", "error"
        elif not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", code):
            issue, level = "Use letters, numbers, - or _ (up to 40 characters)", "error"
        cells.append(cell("KPA_CODE", existing.code if existing else None, code, issue, level, changed=False if existing else True))
        # KPA_NAME
        name = v.get("KPA_NAME", "")
        issue = level = None
        if len(name) < 2:
            issue, level = "KPA_NAME is missing", "error"
        elif len(name) > 160:
            issue, level = "KPA_NAME is longer than 160 characters", "error"
        else:
            others = [k for k in by_name.get(norm(name), []) if not existing or k.id != existing.id]
            if others:
                issue, level = f"The same KPA name exists as code {others[0].code}", "warning"
            elif norm(name) in file_names and file_names[norm(name)][1].casefold() != code.casefold():
                issue, level = f"The same KPA name is on row {file_names[norm(name)][0]} with another code", "warning"
            elif not existing:
                close = max(((difflib.SequenceMatcher(None, norm(name), norm(k.name)).ratio(), k) for k in kpas), default=(0, None), key=lambda x: x[0])
                if close[1] is not None and close[0] >= 0.9:
                    issue, level = f"Similar to {close[1].code} \"{close[1].name}\" ({round(close[0] * 100)}% alike)", "warning"
            file_names.setdefault(norm(name), (n, code))
        cells.append(cell("KPA_NAME", existing.name if existing else None, name, issue, level))
        # KPA_UNIT
        if "KPA_UNIT" in columns:
            raw_unit = v.get("KPA_UNIT", "")
            matches = [u for u in units if u.code.casefold() == raw_unit.casefold()] or [u for u in units if u.name.casefold() == raw_unit.casefold()]
            issue = level = None
            if not raw_unit:
                if existing:  # keep the unit already in the system
                    raw_unit = unit_label.get(existing.unit_id) or ""
                    matches = [u for u in units if u.id == existing.unit_id]
                else:
                    issue, level = "No unit given: NOS (numbers) is used", "warning"
            elif len(matches) > 1:
                issue, level = "Matches more than one active unit", "error"
            elif not matches:
                issue, level = f"New unit \"{raw_unit}\" will be created", "warning"
            old_unit = unit_label.get(existing.unit_id) if existing else None
            same = bool(existing and matches and matches[0].id == existing.unit_id)
            cells.append(cell("KPA_UNIT", old_unit, raw_unit, issue, level, changed=(not same) if existing else True))
        elif not existing:
            cells.append(cell("KPA_UNIT", None, "", "No unit given: NOS (numbers) is used", "warning"))
        # DARPAN department
        for col, attr in (("DARPAN_DEPT_CODE", "darpan_dept_code"), ("DARPAN_DEPT_NAME", "darpan_dept_name")):
            if col not in columns:
                continue
            new, old = v.get(col, ""), ((getattr(existing, attr) or "") if existing else None)
            issue = level = None
            if len(new) > (40 if col.endswith("CODE") else 160):
                issue, level = "Too long", "error"
            elif existing and old and not new:
                issue, level = "Blank in the file: the saved value would be cleared", "conflict"
            elif col == "DARPAN_DEPT_NAME" and v.get("DARPAN_DEPT_CODE"):
                dcode = v["DARPAN_DEPT_CODE"].casefold()
                known = {x for x in dept_names.get(dcode, set()) if x}
                if known and new and new not in known:
                    issue, level = f"Department code {v['DARPAN_DEPT_CODE']} is \"{sorted(known)[0]}\" in the KPA Library", "conflict"
                elif dcode in file_depts and new and file_depts[dcode][1] != new:
                    issue, level = f"Row {file_depts[dcode][0]} gives another name for this department code", "conflict"
                file_depts.setdefault(dcode, (n, new))
            cells.append(cell(col, old, new, issue, level, changed=(old or "") != new if existing else bool(new)))
        # Role
        if "Role" in columns:
            role = v.get("Role", "")
            current = sorted(kpa_roles.get(existing.id, [])) if existing else []
            wanted = split_roles(role)
            unknown = [x for x in wanted if x.casefold() not in role_names]
            known = [role_names[x.casefold()] for x in wanted if x.casefold() in role_names]
            issue = level = None
            if unknown:
                issue, level = (f"Not in Users & Roles: {', '.join(unknown)}. The KPA is saved without "
                                f"{'this role' if len(unknown) == 1 else 'these roles'}; create the role and assign it later"), "warning"
            elif known and existing and any(x not in current for x in known):
                issue, level = "The role is added to the KPA's roles", "info"
            changed = any(x not in current for x in known)
            cells.append(cell("Role", ", ".join(current) if existing else None, role, issue, level, changed=changed))
        # Yes / No flags
        flags = {}
        for col, attr in KPA_FLAGS.items():
            if col not in columns:
                continue
            raw = v.get(col, "")
            parsed = _yn(raw)
            old = ("Yes" if getattr(existing, attr) else "No") if existing else None
            issue = level = None
            if raw and parsed is None:
                issue, level = "Use Yes or No", "error"
            flags[attr] = parsed
            cells.append(cell(col, old, raw, issue, level,
                              changed=(parsed is not None and (old != ("Yes" if parsed else "No"))) if existing else bool(raw)))
        pw = flags.get("project_wise") if flags.get("project_wise") is not None else (bool(existing.project_wise) if existing else False)
        if flags.get("assign_to_pm") and not pw:
            messages.append({"level": "error", "text": "Assign to Project Manager needs Project-wise = Yes"})
        # Description (a KPA field)
        if "Description" in columns:
            new, old = v.get("Description", ""), ((existing.description or "") if existing else None)
            issue = level = None
            if len(new) > KPA_TEXT["Description"]:
                issue, level = "Longer than 2000 characters", "error"
            elif existing and old and not new:
                issue, level = "Blank in the file: the saved description would be cleared", "conflict"
            cells.append(cell("Description", old, new, issue, level, changed=(old or "") != new if existing else bool(new)))
        # Columns the KPA Library does not store (e.g. Others)
        for col in extra:
            new = v.get(col, "")
            issue, level = ("Kept in the upload history (not a KPA Library field)", "info") if new else (None, None)
            if len(new) > 1000:
                issue, level = "Longer than 1000 characters", "error"
            cells.append(cell(col, None, new, issue, level, changed=False))
        for c in cells:
            if (c["uploaded"] or "").startswith("="):
                c["issue"], c["level"] = "Formulas are not accepted", "error"
        if existing and kind == "Modified" and not any(c["changed"] for c in cells):
            kind = "Existing"
        rows.append(finish_row({"row": n, "key": code, "label": name, "kind": kind, "cells": cells, "messages": messages,
                                "values": v, "existing_id": existing.id if existing else None}))
    return rows


def kpa_library_apply(db, request, user, columns, rows) -> dict:
    from app.models import KpaDefinition as K
    from app.schemas.performance import KpaInput
    from app.services import kpa_library as lib
    from app.services import performance as perf
    saved = []
    with perf.deferred_sync(db, request, user):  # employees are re-synced once after all KPAs are saved
        _save_kpa_rows(db, request, user, columns, rows, saved)
    return {"saved": len(saved), "codes": saved[:200]}


def _save_kpa_rows(db, request, user, columns, rows, saved):
    from app.models import KpaDefinition as K
    from app.schemas.performance import KpaInput
    from app.services import kpa_library as lib
    from app.services import performance as perf
    for r in rows:
        v = r["values"]
        existing = db.scalar(select(K).where(K.organization_id == user.organization_id, func.lower(K.code) == v["KPA_CODE"].casefold(),
                                             K.is_active.is_(True)))
        keep = lambda col, attr: v.get(col, "") if col in columns else ((getattr(existing, attr) or "") if existing else "")  # noqa: E731
        unit = v.get("KPA_UNIT") if "KPA_UNIT" in columns else None
        if not unit and existing:
            u = db.get(MeasurementUnit, existing.unit_id)
            unit = u.name if u.code.startswith("CUSTOM_") else u.code
        flags = {attr: _yn(v.get(col)) for col, attr in KPA_FLAGS.items() if col in columns and _yn(v.get(col)) is not None}
        known = {r.name.casefold(): r.name for r in lib.roles(db, user)}
        roles = [known[x.casefold()] for x in split_roles(v.get("Role", "")) if x.casefold() in known] if "Role" in columns else []
        kpa = None
        for role in roles or [""]:  # each listed role is added to the KPA (unknown roles were warned about)
            data = lib.LibraryInput(DARPAN_DEPT_CODE=keep("DARPAN_DEPT_CODE", "darpan_dept_code"), DARPAN_DEPT_NAME=keep("DARPAN_DEPT_NAME", "darpan_dept_name"),
                                    KPA_CODE=existing.code if existing else v["KPA_CODE"], KPA_NAME=v["KPA_NAME"], KPA_UNIT=unit or "NOS",
                                    Role=role, **flags)
            kpa = lib.save(db, request, user, data)
        if "Description" in columns and (kpa.description or "") != v.get("Description", ""):
            values = {name: getattr(kpa, name) for name in KpaInput.model_fields if hasattr(kpa, name)}
            values.update(description=v.get("Description") or None, version=kpa.version)
            kpa = perf.save_master(db, request, user, K, KpaInput(**values), kpa.id)
        saved.append(kpa.code)


# ------------------------------------------------------------------ KPA Target Sheet
def target_sheet_records(content, filename, cycle) -> tuple[list[str], list[dict], list[str]]:
    from app.api.v1.kpa_targets import HEAD
    raw = read_table(content, filename)
    notes = []
    header_at = next((i for i, r in enumerate(raw[:10]) if [text(x) for x in r[:3]] == HEAD[:3]), None)
    if header_at is None:
        raise HTTPException(422, "This is not the KPA Target template: download the template again and keep its columns unchanged")
    head = [text(x) for x in raw[header_at]]
    if head[:len(HEAD)] != HEAD:
        raise HTTPException(422, "This is not the KPA Target template: the month, Annual Target and Remarks columns must be kept as downloaded")
    if header_at >= 1:
        top = raw[0]
        file_cycle = text(top[4]) if len(top) > 4 else ""
        file_fy = text(top[2]) if len(top) > 2 else ""
        if (file_cycle and file_cycle != cycle.id) or (not file_cycle and file_fy and file_fy != cycle.name):
            raise HTTPException(422, f"The file is for financial year '{file_fy or 'unknown'}', not {cycle.name}. Choose that year or download the template for {cycle.name}")
    else:
        notes.append(f"The file has no financial-year line: the rows are read for {cycle.name}")
    columns = [h for h in head if h]
    records = []
    for n, values in enumerate(raw[header_at + 1:], start=header_at + 2):
        values = list(values) + [None] * (len(head) - len(values))
        if not any(text(v) for v in values):
            continue
        records.append({"row": n, "values": {h: values[i] for i, h in enumerate(head) if h}})
    return columns, records, notes


def _number(v):
    if v is None or text(v) == "":
        return None, None
    try:
        d = Decimal(text(v).replace(",", ""))
    except InvalidOperation:
        return None, f"'{text(v)}' is not a number"
    if not d.is_finite() or abs(d) >= Decimal("1e15"):
        return None, "Value out of range"
    return float(round(d, 4)), None


def _fmt(v):
    if v is None:
        return ""
    return f"{v:g}" if isinstance(v, float) else str(v)


def target_sheet_reconcile(db, user, cycle, columns, records) -> list[dict]:
    from app.api.v1.kpa_targets import HEAD, MONTHS
    org = user.organization_id
    units = {u.id: u.name for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == org))}
    kpas = {k.code.strip().casefold(): k for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org))}
    existing = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(KpaFyTarget.cycle_id == cycle.id))}
    extra = [c for c in columns if c not in HEAD]
    seen: dict[str, int] = {}
    rows = []
    for rec in records:
        v, n = rec["values"], rec["row"]
        code = text(v.get("KPA Code"))
        k = kpas.get(code.casefold()) if code else None
        t = existing.get(k.id) if k else None
        cells, messages = [], []
        kind = "Modified" if t else "New"
        issue = level = None
        if not code:
            issue, level = "KPA Code is missing", "error"
        elif not k:
            issue, level = "KPA Code is not in the KPA Library", "error"
        elif code.casefold() in seen:
            kind = "Duplicate"
            messages.append({"level": "error", "text": f"KPA Code {code} is repeated in the file (first on row {seen[code.casefold()]})"})
        if code and code.casefold() not in seen:
            seen[code.casefold()] = n
        cells.append(cell("KPA Code", k.code if k else None, code, issue, level, changed=False))
        name = text(v.get("KPA Name / Description"))
        issue = level = None
        if k and name and not name.casefold().startswith(k.name.casefold()):
            issue, level = f"Differs from the KPA Library name \"{k.name}\" (the KPA Code decides; the name is not changed)", "conflict"
        cells.append(cell("KPA Name / Description", k.name if k else None, name, issue, level, changed=False))
        uom = text(v.get("UOM"))
        issue = level = None
        lib_uom = units.get(k.unit_id, "") if k else None
        if k and uom and uom.casefold() != (lib_uom or "").casefold():
            issue, level = f"Differs from the KPA Library unit \"{lib_uom}\" (targets are saved in the library unit)", "conflict"
        cells.append(cell("UOM", lib_uom, uom, issue, level, changed=False))
        months = []
        old_months = list(t.months) if t and t.months else [None] * 12
        for i, m in enumerate(MONTHS):
            val, err = _number(v.get(m))
            months.append(val)
            old = old_months[i] if i < len(old_months) else None
            issue = level = None
            if err:
                issue, level = err, "error"
            elif old is not None and val is None:
                issue, level = "Blank in the file: the saved target would be cleared", "conflict"
            cells.append(cell(m, _fmt(old) if t else None, _fmt(val) if not err else text(v.get(m)), issue, level,
                              changed=(old != val) if not err else True))
        annual, err = _number(v.get("Annual Target"))
        old_annual = float(t.annual) if t and t.annual is not None else None
        issue = level = None
        if err:
            issue, level = err, "error"
        elif old_annual is not None and annual is None:
            issue, level = "Blank in the file: the saved annual target would be cleared", "conflict"
        elif k and annual is not None and any(x is not None for x in months) and (k.aggregation_method or "Sum").casefold() in ("sum", "cumulative"):
            total = sum(x for x in months if x is not None)
            if abs(total - annual) > 1e-6:
                issue, level = f"Monthly total {total:g} differs from the annual target", "conflict"
        cells.append(cell("Annual Target", _fmt(old_annual) if t else None, _fmt(annual) if not err else text(v.get("Annual Target")),
                          issue, level, changed=(old_annual != annual) if not err else True))
        remarks = text(v.get("Remarks"))[:1000]
        old_remarks = (t.remarks or "") if t else None
        cells.append(cell("Remarks", old_remarks, remarks, None, None, changed=(old_remarks or "") != remarks))
        for col in extra:
            new = text(v.get(col))
            issue, level = ("Kept in the upload history (not a target field)", "info") if new else (None, None)
            if new.startswith("="):
                issue, level = "Formulas are not accepted", "error"
            elif len(new) > 1000:
                issue, level = "Longer than 1000 characters", "error"
            cells.append(cell(col, None, new, issue, level, changed=False))
        if k and not k.is_active:
            messages.append({"level": "warning", "text": "This KPA is inactive in the KPA Library"})
        if not t:
            kind = "Duplicate" if kind == "Duplicate" else ("New" if any(x is not None for x in months) or annual is not None or remarks else "Existing")
        elif kind == "Modified" and not any(c["changed"] for c in cells):
            kind = "Existing"
        rows.append(finish_row({"row": n, "key": code, "label": k.name if k else name, "kind": kind, "cells": cells,
                                "messages": messages, "values": {c: _fmt(x) if isinstance(x, float) else text(x) for c, x in v.items()},
                                "existing_id": t.id if t else None, "kpa_id": k.id if k else None}))
    return rows


def target_sheet_apply(db, request, user, cycle, rows) -> dict:
    from app.api.v1.kpa_targets import MONTHS, apply_items
    items = []
    for r in rows:
        v = r["values"]
        months = [_number(v.get(m))[0] for m in MONTHS]
        items.append({"kpa_id": r["kpa_id"], "months": months, "annual": _number(v.get("Annual Target"))[0],
                      "remarks": text(v.get("Remarks"))[:1000]})
    return {"saved": apply_items(db, request, user, cycle, items, "upload")}


# ------------------------------------------------------------------ batches
MODULES = {"kpa_library": "KPA Library", "target_sheet": "KPA Target Sheet"}


def batch_json(b: UploadBatch, full=True) -> dict:
    out = {"id": b.id, "module": b.module, "module_name": MODULES.get(b.module, b.module), "context": b.context or {},
           "file_name": b.file_name, "status": b.status, "counts": b.counts or {}, "uploaded_by": b.created_by_name,
           "uploaded_at": b.created_at.isoformat() if b.created_at else None, "applied_by": b.applied_by_name,
           "applied_at": b.applied_at.isoformat() if b.applied_at else None, "result": b.result}
    if full:
        out.update(columns=b.columns or [], rows=b.rows or [], decisions=b.decisions)
    return out


def _reconcile(db, user, module, context, columns, records):
    if module == "kpa_library":
        return kpa_library_reconcile(db, user, columns, records)
    cycle = db.get(AppraisalCycle, context["cycle_id"])
    return target_sheet_reconcile(db, user, cycle, columns, records)


def preview(db, request, user, module, filename, content, context=None) -> UploadBatch:
    from app.services.audit import record
    context = dict(context or {})
    notes: list[str] = []
    if module == "kpa_library":
        columns, records = kpa_library_records(content, filename)
    elif module == "target_sheet":
        cycle = db.get(AppraisalCycle, context.get("cycle_id"))
        if not cycle or cycle.organization_id != user.organization_id:
            raise HTTPException(404, "Financial year not found")
        context["financial_year"] = cycle.name
        columns, records, notes = target_sheet_records(content, filename, cycle)
    else:
        raise HTTPException(404, "Unknown upload type")
    if not records:
        raise HTTPException(422, "The file has no data rows")
    rows = _reconcile(db, user, module, context, columns, records)
    if notes:
        context["notes"] = notes
    b = UploadBatch(organization_id=user.organization_id, module=module, context=context, file_name=(filename or "upload")[:240],
                    sha256=hashlib.sha256(content).hexdigest(), status="Previewed", counts=counts_of(rows), columns=columns, rows=rows,
                    created_by=user.id, created_by_name=user.full_name or "")
    db.add(b)
    db.flush()
    # No page banner per upload (user, 2026-11-21: too cluttered); the upload history keeps every upload.
    record(db, request, user, "upload.previewed", b, None, {"module": module, "file": b.file_name, "counts": b.counts})
    return b


def apply(db, request, user, batch: UploadBatch, decisions: list[dict]) -> dict:
    """Save only the accepted / corrected rows, after validating them again against today's data."""
    from app.services.audit import record
    from app.services import performance as perf
    if batch.status != "Previewed":
        raise HTTPException(409, f"This upload is already {batch.status.lower()}")
    perf.lock(db, user)
    by_row = {r["row"]: r for r in batch.rows}
    chosen: dict[int, dict] = {}
    for d in decisions:
        n, action = d.get("row"), (d.get("action") or "").lower()
        if n not in by_row:
            raise HTTPException(422, f"Row {n} is not in this upload")
        if action not in ACTIONS:
            raise HTTPException(422, f"Row {n}: choose Accept, Correct, Reject or Skip")
        chosen[n] = d
    records, selected = [], []
    for r in batch.rows:
        d = chosen.get(r["row"])
        if not d or d["action"].lower() not in ("accept", "correct"):
            continue
        values = dict(r["values"])
        # Column-wise choice between the value already in the system ("old") and the uploaded one ("new").
        for col, choice in (d.get("choices") or {}).items():
            c = next((x for x in r["cells"] if x["column"] == col), None)
            if c is None or choice not in ("old", "new"):
                raise HTTPException(422, f"Row {r['row']}: unknown column or choice for {col}")
            if choice == "old" and c["existing"] is not None:
                values[col] = "" if (batch.module == "kpa_library" and col == "Role") else c["existing"]
        if d["action"].lower() == "correct":
            fixes = {k: text(v) for k, v in (d.get("values") or {}).items() if k in batch.columns}
            if not fixes:
                raise HTTPException(422, f"Row {r['row']}: enter the corrected values")
            values.update(fixes)
        records.append({"row": r["row"], "values": values})
        selected.append(r["row"])
    if not records:
        raise HTTPException(422, "No row is accepted: accept or correct at least one row, or cancel the upload")
    rows = _reconcile(db, user, batch.module, batch.context or {}, batch.columns, records)
    problems = []
    for r in rows:
        if r["status"] == "Error":
            why = "; ".join([c["issue"] for c in r["cells"] if c.get("level") == "error"] + [m["text"] for m in r["messages"] if m["level"] == "error"])
            problems.append(f"Row {r['row']}: {why or 'invalid'}")
    if problems:
        raise HTTPException(422, "Not saved. Correct or skip these rows: " + " | ".join(problems[:15]))
    to_save = [r for r in rows if r["kind"] != "Existing"]
    if batch.module == "kpa_library":
        result = kpa_library_apply(db, request, user, batch.columns, to_save) if to_save else {"saved": 0}
    else:
        cycle = db.get(AppraisalCycle, batch.context["cycle_id"])
        result = target_sheet_apply(db, request, user, cycle, to_save) if to_save else {"saved": 0}
    summary = {"accepted": sum(1 for d in chosen.values() if d["action"].lower() == "accept"),
               "corrected": sum(1 for d in chosen.values() if d["action"].lower() == "correct"),
               "rejected": sum(1 for d in chosen.values() if d["action"].lower() == "reject"),
               "skipped": len(batch.rows) - len(selected) - sum(1 for d in chosen.values() if d["action"].lower() == "reject"),
               "unchanged": sum(1 for r in rows if r["kind"] == "Existing"), **result}
    batch.decisions = [{"row": n, "action": d["action"].lower(), "values": d.get("values") or None, "choices": d.get("choices") or None}
                       for n, d in sorted(chosen.items())]
    batch.result, batch.status = summary, "Applied"
    batch.applied_by, batch.applied_by_name, batch.applied_at = user.id, user.full_name or "", utcnow()
    db.flush()
    record(db, request, user, "upload.applied", batch, None, {"module": batch.module, "file": batch.file_name, "result": summary,
                                                              "decisions": batch.decisions})
    if batch.module == "kpa_library":
        from app.services import project_kpa
        project_kpa.sync(db, request, user)
    return summary


def cancel(db, request, user, batch: UploadBatch):
    from app.services.audit import record
    if batch.status != "Previewed":
        raise HTTPException(409, f"This upload is already {batch.status.lower()}")
    batch.status = "Cancelled"
    batch.applied_by, batch.applied_by_name, batch.applied_at = user.id, user.full_name or "", utcnow()
    db.flush()
    record(db, request, user, "upload.cancelled", batch, None, {"module": batch.module, "file": batch.file_name})
