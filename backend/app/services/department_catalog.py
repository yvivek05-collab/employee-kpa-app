"""Shared Department Master names supplied by the organisation."""
from hashlib import sha256
from sqlalchemy import select
from app.models import OrganizationNode, Organization
from app.schemas.foundation import NodeInput
from app.services.foundation import save_node

DEPARTMENTS = ('OFFICE OF DIRECTOR I/c', 'HUMAN RESOURCE', 'MINES DEVELOPMENT,CMLO', 'ED(WORKS) OFFICE', 'MATERIALS MGT.', 'MINES,OGOM,CMLO', 'PROJECTS', 'SERVICES', 'MAINTENANCE', 'SMS - I', 'RP & E,OGOM,CMLO', 'POWER', 'MM(PURCHASE)', 'MINES(PROJECTS),OGOM,CMLO', 'PLATE MILL & SPP', 'INSTRUMENT. & AUTOMATION', 'NPM & DIGITALIZATION', 'PP & C', 'BIM,KIM& TALDIH,OGOM,CMLO', 'CO & CCD', 'L & D', 'HSMs & AUX.', 'M & HS', 'BOM,OGOM,CMLO', 'TE & HORT.', 'UTILITIES & ENVIRONMENT', 'TRAFFIC', 'BLAST FURNACES', 'F & A', 'CE(S)', 'REFRACTORIES & LDBP', 'SAFETY & FIRE SERVICES', 'SMS-II', 'MECHANICAL', 'TOWN SERVICES & CSR', 'SINTERING PLANTS', 'PROJECTS & MOD', 'CONTRACT CELL', 'PROJECTS-COMML', 'CPP I', 'CENTRALIZED ELECT MAINT', 'MM(STORES)', 'RMHP', 'HSM - 2', 'PLATE MILL', 'R/C LAB.', 'TOWN ENGG.-W.S.(TOWN)', 'COAL CHEMICALS', 'COKE OVENS', 'ROLL SHOP', 'MARKETING', 'POWER DISTBN.', 'DESIGN &SHOPS(MECH&FNDRS)', 'INTERNAL AUDIT', 'SSM', 'SHOPS (RS[M])', 'ENVIRONMENTAL ENGG.', 'CENT. MECH. MAINT.', 'SPP', 'TECHNICAL CELL', 'WATER MANAGEMENT', 'SINTERING PLANT II', 'T & RM', 'AMRM & SPECIAL CELL', 'SINTERING PLANT III', 'BE & IED & HA', 'NEW PLATE MILL', 'TOWN SERVICES', 'TOWN ENGG.-CIVIL', 'ENERGY MGT.', 'TOWN ENGG.-ELECTRICAL', 'OXYGEN PLANT', 'SAFETY ENGG.', 'MAINT. SYS. & SERV.', 'TOWN ENGG.', 'VIGILANCE', 'FM & TM', 'C & IT', 'MEDICAL', 'PIPE PLANT', 'LAW DEPT.', 'COMM.ENGG.', 'MRD', 'OGOM,CMLO', 'INDUSTRIAL ENGG.', 'BUSINESS EXCELLENCE', 'C S R', 'BIM,OGOM,CMLO', 'CC(M),OGOM,CMLO', 'SHOPS (FOUNDRIES)', 'SINTERING PLANT - I', 'PUBLIC RELATIONS', 'CC,BIM,KIM &T,OGOM,CMLO', 'PHS, SW & AIRPORT', 'LIAISON', 'CALCINING PLANT-II', 'FIRE SERVICE', 'HORTICULTURE', 'TOWN ENGG.(PUBLIC HEALTH)', 'KIM,OGOM,CMLO', 'OHSC', 'DIGITALIZATION', 'DESIGN', 'SHOPS (MECH.SHOP)', 'SHOPS (STRL & FAB)', 'SHOPS (PC[S])', 'SPORTS', 'BIM & KIM,OGOM,CMLO', 'PROTOCOL/HOSPITALITY', 'PHS & SW', 'CET, RSP CENTRE', 'RDCIS, RSP CENTRE')

def install(db, request, user, plant):
    if plant.organization_id != user.organization_id or plant.kind != 'plant' or not plant.is_active:
        raise ValueError('Choose an active plant in the administrator organisation')
    db.scalar(select(Organization).where(Organization.id==user.organization_id).with_for_update())
    normalize=lambda name:' '.join(name.split()).casefold()
    existing={normalize(n.name):n for n in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id==user.organization_id,OrganizationNode.kind=='department',OrganizationNode.parent_id==plant.id))}
    created=0
    for name in DEPARTMENTS:
        row=existing.get(normalize(name))
        if row:
            if not row.is_active:
                save_node(db,request,user,NodeInput(kind='department',code=row.code,name=name,parent_id=plant.id,is_active=True,version=row.version),row.id)
            continue
        code='DEPT_'+sha256((plant.id+name).encode()).hexdigest()[:20]
        row=save_node(db,request,user,NodeInput(kind='department',code=code,name=name,parent_id=plant.id))
        existing[normalize(name)]=row;created+=1
    return {'provided':len(DEPARTMENTS),'created':created,'reused':len(DEPARTMENTS)-created}
