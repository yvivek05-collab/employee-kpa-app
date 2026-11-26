"""Evidence upload rules.

Layers, each narrowing the one above:
1. Supported formats (CATALOG below).
2. Super Admin: formats permitted for the company (organizations.evidence_formats).
3. Company Admin: per module the enabled formats, mandatory status and files per
   KPA / month; per file type the maximum size; maximum video length; retention.
4. Per KPA: accepted formats (kpa_definitions.evidence_extensions).
"""
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Organization, EvidencePolicy, KpaDefinition

NOT_PERMITTED = "This file type is not permitted by your organisation administrator."

CATALOG = {
    "pdf": {"label": "PDF", "default_mb": 10, "extensions": {"pdf": "application/pdf"}},
    "image": {"label": "Images", "default_mb": 5, "extensions": {
        "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}},
    "excel": {"label": "Excel", "default_mb": 10, "extensions": {
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel", "csv": "text/csv"}},
    "document": {"label": "Documents", "default_mb": 10, "extensions": {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "doc": "application/msword", "txt": "text/plain"}},
    "video": {"label": "Video", "default_mb": 200, "extensions": {
        "mp4": "video/mp4", "mov": "video/quicktime", "avi": "video/x-msvideo", "webm": "video/webm"}},
}
EXTENSIONS = {ext: (category, mime) for category, item in CATALOG.items() for ext, mime in item["extensions"].items()}
MODULES = {
    "kpa": "KPA evidence",
    "appraisal": "Appraisal evidence",
    "pms": "PMS evidence",
    "employee_documents": "Employee documents",
}
HARD_MAX_MB = {"video": 1024}  # upper bound the Company Admin may set (others: 100 MB)
DEFAULT_MAX_FILES = 10
DEFAULT_VIDEO_SECONDS = 300


def permitted(org):
    """Formats the Super Admin allows this company."""
    allowed = set(org.evidence_formats) if org.evidence_formats else set(EXTENSIONS)
    return {e for e in allowed if e in EXTENSIONS}


def policy_of(db, organization_id):
    return db.scalar(select(EvidencePolicy).where(EvidencePolicy.organization_id == organization_id))


def company_rules(db, org):
    """The Company Admin's rules with defaults filled in. Without saved rules the previous
    single policy (one size limit, one extension list) keeps applying."""
    policy = policy_of(db, org.id)
    saved = (policy.rules if policy else None) or {}
    legacy_ext = set(policy.extensions) if policy and policy.extensions else {"pdf", "xlsx", "docx", "jpg", "jpeg", "png", "txt", "csv"}
    legacy_mb = policy.max_mb if policy else 10
    allowed = permitted(org)
    modules = {}
    for key in MODULES:
        item = (saved.get("modules") or {}).get(key, {})
        default_ext = legacy_ext if key == "kpa" else allowed
        modules[key] = {
            "extensions": sorted(set(item.get("extensions", default_ext)) & allowed),
            "mandatory": item.get("mandatory", "per_kpa" if key == "kpa" else "optional"),
            "max_files": int(item.get("max_files", DEFAULT_MAX_FILES)),
        }
    max_mb = {c: int((saved.get("max_mb") or {}).get(c, legacy_mb if c != "video" and not saved else CATALOG[c]["default_mb"]))
              for c in CATALOG}
    return {
        "modules": modules, "max_mb": max_mb,
        "max_video_seconds": int(saved.get("max_video_seconds", DEFAULT_VIDEO_SECONDS)),
        "retention_days": int(saved.get("retention_days", 0)),
        "permitted": sorted(allowed),
    }


def validate_rules(org, data):
    """Check Company Admin rules against the Super Admin's permitted formats."""
    allowed = permitted(org)
    for key, item in data.get("modules", {}).items():
        if key not in MODULES:
            raise HTTPException(422, f"Unknown evidence module: {key}")
        extra = set(item.get("extensions", [])) - allowed
        if extra:
            raise HTTPException(422, f"{', '.join(sorted(extra)).upper()} is not permitted for your company by the platform administrator.")
        if item.get("mandatory", "optional") not in ("mandatory", "optional", "per_kpa"):
            raise HTTPException(422, "Mandatory status must be mandatory, optional or per KPA")
        if not 1 <= int(item.get("max_files", DEFAULT_MAX_FILES)) <= 100:
            raise HTTPException(422, "Files per KPA / month must be between 1 and 100")
    for category, mb in data.get("max_mb", {}).items():
        if category not in CATALOG or not 1 <= int(mb) <= HARD_MAX_MB.get(category, 100):
            raise HTTPException(422, f"Size for {category} must be between 1 and {HARD_MAX_MB.get(category, 100)} MB")
    if not 1 <= int(data.get("max_video_seconds", DEFAULT_VIDEO_SECONDS)) <= 7200:
        raise HTTPException(422, "Maximum video length must be between 1 second and 2 hours")
    if not 0 <= int(data.get("retention_days", 0)) <= 3650:
        raise HTTPException(422, "Retention must be between 0 and 3650 days")


def for_upload(db, organization_id, extension, module="kpa", kpa_id=None):
    """Rules for one upload; refuses formats that are not permitted."""
    org = db.get(Organization, organization_id)
    rules = company_rules(db, org)
    allowed = set(rules["modules"][module]["extensions"])
    if kpa_id:
        kpa = db.get(KpaDefinition, kpa_id)
        if kpa and kpa.evidence_extensions:
            allowed &= set(kpa.evidence_extensions)
    if extension not in EXTENSIONS or extension not in allowed:
        raise HTTPException(422, NOT_PERMITTED)
    category, mime = EXTENSIONS[extension]
    return {"category": category, "mime": mime, "max_bytes": rules["max_mb"][category] * 1024 * 1024,
            "max_video_seconds": rules["max_video_seconds"], "max_files": rules["modules"][module]["max_files"],
            "allowed": sorted(allowed)}


def evidence_required(db, organization_id, plan):
    """Mandatory status for KPA evidence: the module rule, or each KPA's own setting."""
    from types import SimpleNamespace
    return required_mode(db, SimpleNamespace(organization_id=organization_id), plan.evidence_required)


def accepted_for_kpa(db, organization_id, kpa_id=None, module="kpa"):
    """Extensions shown to the employee in the file picker."""
    org = db.get(Organization, organization_id)
    allowed = set(company_rules(db, org)["modules"][module]["extensions"])
    if kpa_id:
        kpa = db.get(KpaDefinition, kpa_id)
        if kpa and kpa.evidence_extensions:
            allowed &= set(kpa.evidence_extensions)
    return sorted(allowed)


def required_mode(db, user, plan_flag):
    """KPA evidence mandatory status for a row: the company's module rule, or the KPA's
    own setting. The company's mode is looked up once per request."""
    cache = db.info.setdefault("kpa_evidence_mode", {})
    if user.organization_id not in cache:
        cache[user.organization_id] = company_rules(db, db.get(Organization, user.organization_id))["modules"]["kpa"]["mandatory"]
    mode = cache[user.organization_id]
    return True if mode == "mandatory" else False if mode == "optional" else bool(plan_flag)
