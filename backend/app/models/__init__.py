from app.models.identity import (
    User,
    Role,
    Permission,
    RolePermission,
    UserRole,
    AuthSession,
    RefreshToken,
    PasswordReset,
    LoginAttempt,
)
from app.models.organization import (
    Organization,
    OrganizationNode,
    Employee,
    AssignmentHistory,
    AuditLog,
    Notification,
    SupportSession,
    BackupJob,
)
from app.models.appraisal import AppraisalCycle, AppraisalPeriod
from app.models.projects import (
    ProjectCategory,
    ProjectStatus,
    ProjectRole,
    ProjectPolicy,
    Project,
    ProjectAssignment,
    ProjectAssignmentHistory,
)
from app.models.structure import (
    OrganizationLevelType,
    StructureVersion,
    NodeVersion,
    Position,
    PositionAssignment,
    ReportingRelationship,
    StructureChange,
)
from app.models.performance import (
    BusinessRole,
    MeasurementUnit,
    KpaDefinition,
    RoleKpaMapping,
    EmployeeBusinessRole,
    EmployeeKpaPlan,
    MonthlyPerformance,
    PerformanceEvidence,
    PerformanceHistory,
)
from app.models.redesign import ProjectKpaMapping, WorkflowEvent, KpaWorkbookImport, ProjectActual, FormalReview, EvidencePolicy, TargetRevision
from app.models.hierarchy import DeletedStructure, HierarchyState, HierarchyPerson, HierarchyResponsibility
from app.models.inauguration import PortalInauguration
from app.models.branding import PortalBranding, BrandingRequest
from app.models.monitoring import (
    PmProject, PmWorkflowStep, PmApprovalValue, PmHistory, PmProgressLog, PmSettings,
    PmContract, PmAppendixActivity, PmBillingMilestone, PmCorporateAmr, PmPlantAmr, PmPlantAmrMonthly,
    PmScurvePlan, PmPlanActivity, PmDprEntry, PmDprActual, PmDprManpower,
    PmCapex, PmCapexPlan, PmCapexRow, PmCapexActual,
    PmNotesheetFormat, PmNotesheet, PmNotesheetAction, PmNotesheetTrash, PmContact, PmExpertOpinion, PmProjectDocument, PmPlanningAccess,
)
from app.models.mm import MmSettings, MmAtRecord, MmAtHistory, MmDelegation, PageVisibility, MmIndent, MmIndentHistory
from app.models.mm import MmProject, MmGstRate, MmVendor, MmEstimateRevision, MmChainHistory
from app.models.registers import SafetyRecord, SafetyHistory, PpmRecord, PpmHistory
from app.models.finance import FinCapitalSpare
from app.models.custom_tables import CustomTable, CustomTableVersion, CustomTableRow, CustomTableFile, CustomTableAudit
from app.models.governance import (
    ReportingChangeLog, AuthorityChange, StructureApprover, AnnualTarget, AnnualTargetHistory, AnnualTargetDocument,
    StructureEditor, KpaFyTarget, KpaFyTargetHistory,
)
from app.models.role_targets import (
    RoleKpaTarget, RoleKpaTargetVersion, RoleTargetRevision, EmployeeRoleTarget, EmployeeTargetException,
    RoleTargetUpload, RoleTargetAudit,
)
from app.models.project_kpa import KpaPmProject, ProjectKpaLink, ProjectKpaTarget, ProjectKpaTargetHistory, UploadBatch
