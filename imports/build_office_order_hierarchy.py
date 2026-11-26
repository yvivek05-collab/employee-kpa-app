"""Builds the Organisation Structure upload workbook from the Projects office orders.

Sources: Office Order HR-OD/WR/2025/49 dated 22.08.2025, updated by ED(Proj.)/2026/146 dated 20.07.2026.
Decisions agreed with the user (2026-11-12):
- Dillip Kumar Sahoo (E000940) is not in Employee Master: his reportees report to Pavan Gupta (E000969, CGM).
- Gyanendra Mishra (E001034) is not in Employee Master: his reportees report to Aswini Kumar Sahu (B001811).
- Officer 1 / 2 = first two distinct officers listed; every responsibility bullet names its own officer.
- 2026 order: officer 1 = the 2026 officer, officer 2 = their first 2025 officer; 2025 jobs kept.
Usage: python -I build_office_order_hierarchy.py <employee-master.xlsx> <server-template.xlsx> <out.xlsx>
"""
import sys
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ED, PAVAN, RAHUL, ASWINI = 'E000927', 'E000969', 'D000908', 'B001811'
BHABANI, SURYA, KKPATRA, PEDAPUDI = 'E000987', 'E001237', 'E000929', 'E001059'
VINAYY, SUBRAT, VIPIN, MANORANJAN, KARTIK = 'E002189', 'E002184', 'E002223', 'E004913', 'B034142'
PREETAM, MANGAL, NANDA, VSHARMA, MALYA = 'E021189', 'E002278', 'E000971', 'H000370', 'E002270'
AMAR, BEHURIA = 'E001232', 'E001236'
DILLIP = PAVAN      # replacement agreed with the user
GYANENDRA = ASWINI  # replacement agreed with the user

O25 = 'Office Order HR-OD/WR/2025/49 dt 22.08.2025'
O26 = 'Office Order ED(Proj.)/2026/146 dt 20.07.2026'

# (SAIL number, [(responsibility, officer)], officer overrides (o1, o2) or None, remarks)
PEOPLE = [
    (ED, [('Head of Department, Projects', None)], None, O25 + '. Reports to DIC (outside this chart).'),
    ('E021207', [('TA to ED(Projects); Co-ordination for JSU issues pertaining to RSP', ED)], None, O25),
    ('E021178', [('TA to ED(Projects); DPMS implementation in Plant; Co-ordination for Awards & MOU of Projects Deptt.', ED)], None, O25),
    (ASWINI, [('F&A(Projects), MM(Projects)', ED)], None, O25),
    (PAVAN, [('Project Manager oversight: Construction of boundary wall & Fencing of RSP Expansion Area (per 2026 order)', ED)], None,
     'Not in the 2025 order. Takes the reportees of Dillip Kumar Sahoo (CGM, E000940, not in Employee Master). ' + O26),
    (BHABANI, [('In-Charge: Product Testing laboratory for NPM, SPP & NHSM; Micro-Pellet Plant on COM basis; Power enabling package for 1000 TPD Oxygen plant; Power & Electrics for all Projects (HT); Revamping of WG-1 & HG-6 roll grinding machines to CNC; Utility Area; Electrical & A/C maintenance of Project Complex', DILLIP),
               ('Project Manager: 1000 TPD Oxygen Plant on COM basis; Item rate contracts for enabling electrical works; Replacement of Turbo Alternator#4 in CPP-I; Normalizing Furnace for NPM; New Plate Mill packages', DILLIP),
               ('MEP & other contracts: Power & Electrics for New HSM; other MEP contracts', DILLIP)], None, O25),
    (SURYA, [('In-Charge: Hot Strip Mill & SPP packages; SP-III dedusting system; Enhancement of Sinter Storage Capacity in SP-III', DILLIP),
             ('Project Manager: 30 MLD STP for Township; COB#7 By-product package (Pkg-4); COB#7 CDCP (Pkg-3); MECON consultancy contract for MEP; New Cold Rolling Mill', DILLIP),
             ('MEP & other contracts: MEP contracts; Additional heat treatment facilities at SPP', DILLIP)], None, O25),
    ('E020887', [('Project Manager: Product Testing laboratory for NPM, SPP & NHSM; Micro-Pellet Plant on COM basis; Up-gradation of WG-1 & HG-6 roll grinding machines to CNC; Utility packages; 1000 TPD Oxygen Plant on COM basis; MEP: New Plate Mill packages', BHABANI),
                 ('Project Manager: SP-III dedusting system; Hot Strip Mill & SPP packages; COB#7 CDCP (Pkg-3)', SURYA)], None, O25),
    (KARTIK, [('Power & Electrics for all Projects (HT); 1000 TPD Oxygen plant; Power enabling package for 1000 TPD Oxygen plant; Replacement of Turbo Alternator#4 in CPP-I; Project Manager: Power enabling package for Oxygen plant, Electrical & A/C maintenance of Project Complex; MEP: Power & Electrics for New HSM, re-routing of electrical cable for New HSM connectivity, other MEP contracts', BHABANI),
              ('Power & Electrics for ZLD packages', VINAYY),
              ('Electrics for COB#7 CDCP (Pkg-3) and COB#7 By-product package (Pkg-4)', SURYA)], None, O25),
    ('E005516', [('Power & Electrics for all Projects (HT); Power evacuation from NSPCL to MSDS-IV; Power enabling package for 1000 TPD Oxygen plant; MEP: Power & Electrics for New HSM, re-routing of electrical cable for New HSM connectivity, other MEP contracts', BHABANI),
                 ('Power & Electrics for ZLD packages', VINAYY),
                 ('Electrics for COB#7 CDCP (Pkg-3) and COB#7 By-product package (Pkg-4)', SURYA)], None, O25),
    ('E014172', [('Electrics of 30 MLD STP for Township & TS#2', VINAYY),
                 ('Outsourcing of Data Entry Operator; Smart File Tracking System; Project Planning Cell', VIPIN),
                 ('Projects Administration', MANORANJAN)], None, O25),
    ('E007086', [('Electrics of COB#2', SUBRAT), ('Electrics of COB#7', KKPATRA), ('Electrical & A/C maintenance of Project Complex', KARTIK)], None, O25),
    (VINAYY, [('Project Manager: Construction of boundary wall & Fencing of RSP Expansion Area', PAVAN),
              ('Project Manager: 2 MTPA Pellet Plant on COM basis', RAHUL),
              ('Project Manager: TS#1, TS#2, TS#3; RSP Expansion; MECON consultancy for ZLD projects; PMC empanelment & rate contracts (civil, mechanical, structural, third-party inspection); Item rate contract for soil investigation, area survey, area clearance & underground mapping; Civil enabling packages; MEP: OBBP, SP#3, Interplant Transportation, Pkg#91 Coal Handling Plant, COB#6, New CCD, Auxiliary civil works & civil work for New Plate Mill (closure)', DILLIP),
              ('30 MLD STP for Township', SURYA)], (PAVAN, RAHUL), O25 + '; ' + O26),
    ('E020909', [('Railway track connectivity Dumetra to RSP; RITES consultancy for railway packages; Railway packages; Sinter Plant packages; Diversion of power transmission towers; Project Manager: Railway infrastructure (OHE, S&T), Communication network, Weigh bridges, FDA system for IGH, Industry 4.0 IT network and NOC/SOC for RSP', DILLIP),
                 ('RMHP packages', RAHUL),
                 ('Electrics of COB#7 Pkg-4 and CDCP Pkg-3; Project Manager: Enhancement of Sinter Storage Capacity in SP-III', SURYA),
                 ('2 MTPA Pellet Plant on COM basis', VINAYY)], None, O25),
    ('E025278', [('COB#7 By-product package (Pkg-4)', SURYA)], None, O25),
    ('E025169', [('COB#7 CDCP (Pkg-3)', SURYA), ('Treatment System#2', VINAYY)], None, O25),
    ('E025176', [('COB#7 By-product package (Pkg-4)', SURYA), ('TS#2', VINAYY)], None, O25),
    ('E005211', [('COB#7 By-product package (Pkg-4)', SURYA), ('Railway infrastructure for expansion area; Boundary & Fencing of RSP expansion area', DILLIP)], None, O25),
    (PREETAM, [('PPM; Project Manager: Digital Project Management Solution (DPMS)', DILLIP)], None, O25),
    ('E024878', [('PPM; Digital Project Management Solution (DPMS)', PREETAM)], None, O25),
    (KKPATRA, [('In-Charge: Coke Oven zone; Installation of biometric attendance system; Liaisoning with statutory bodies for CTE and stability certificates for all Projects', ED),
               ('Project Manager: COB#7 Battery Proper & Oven Machines (Pkg-2)', ED)], None, O25),
    (SUBRAT, [('Project Manager: COB#2; Transportation of coal from COB#6 to COB#1-5; COB#7 Battery Proper & Oven Machines (Pkg-2); MEP: COB#3, COB#4, Installation of biometric attendance system', KKPATRA)], None, O25),
    ('C003717', [('COB#2-CSP', KKPATRA), ('COB#7 CDCP (Pkg-3)', SURYA)], None, O25),
    (VIPIN, [('COB#7 Battery Proper & Oven Machines (Pkg-2)', KKPATRA), ('Caster-IV', PEDAPUDI),
             ('Project Planning Cell; Automation work for all Projects; Outsourcing of Data Entry Operator; Smart File Tracking System; Project Manager: Installation of SCADA system', RAHUL)], None, O25),
    (MANORANJAN, [('Project Administration', RAHUL), ('COB#2; COB#7 Battery Proper & Oven Machines (Pkg-2)', KKPATRA)], None, O25),
    ('F001237', [('Project Manager: Repair of Coal silos of New Coal Handling Plant', KKPATRA),
                 ('COB#2; COB#7 Battery Proper & Oven Machines (Pkg-2); Refractory work of all Projects', SUBRAT),
                 ('Liaisoning with statutory bodies for CTE and stability certificates for all Projects', KKPATRA),
                 ('Training Engineer of Projects Deptt.', ED)], (KKPATRA, SUBRAT), O25 + '; ' + O26),
    ('E025170', [('COB#7 Battery Proper & Oven Machines (Pkg-2)', KKPATRA), ('2 MTPA Pellet Plant on COM basis', VINAYY)], None, O25),
    ('E005214', [('SMS-2 cranes; 4th stove for Blast Furnace#5', MANGAL)], None, O25),
    ('E012593', [('COB#2; COB#7 Battery Proper & Oven Machines (Pkg-2); Automation work of all Projects', VIPIN)], None, O25),
    (RAHUL, [('In-Charge: 2 MTPA Pellet Plant on COM basis; Steel Melting Shop area (New SMS-I, Caster-IV etc.); RMHP & Blast Furnace area; 4th stove for BF#5; Replacement of EOT cranes (250+75/10)t in SMS-2 converter charging and mixer bays; Replacement of Mixed Gas Booster#1,2,3 in CCD', ED),
             ('In-Charge: Civil maintenance & housekeeping of Project Complex incl. CPTI & Project Administration; Project Planning Cell; Outsourcing of Data Entry Operator; Smart File Tracking System; Installation of SCADA system; Safety in ongoing projects; Safety implementation of NISCHAY; Srujani; MEP contracts', ED)], None, O25),
    (PEDAPUDI, [('In-Charge: New SMS-I; Project Manager: Caster-IV; MEP: BF#1, BF#4, BF#5 packages, SMS-II packages, New Calcination Plant, interplant fuel gas pipeline, make-up/drinking water & fire fighting, propane storage, lab equipment, secondary ventilation, NCP packages', RAHUL)], None, O25),
    (MANGAL, [('Project Manager: 4th stove for BF#5; Replacement of EOT cranes (250+75/10)t in SMS-2 converter charging and mixer bays; Replacement of Mixed Gas Booster#1,2,3 in CCD; BF-1 de-dusting system', RAHUL),
              ('MEP: BF#1, BF#4, BF#5, interplant fuel gas, make-up/drinking water & fire fighting, propane storage, lab equipment', PEDAPUDI)], None, O25),
    ('E002190', [('Project Manager: Provision of Mixed Gas Fuel System for Oil Fired Kilns of CP-II at RSP', RAHUL),
                 ('COB#7 By-product package (Pkg-4)', SURYA),
                 ('Caster-IV; Project Manager: New SMS-I, Secondary ventilation system of SMS-II; MEP: SMS-II, NCP packages', PEDAPUDI),
                 ('RSP Expansion', DILLIP)], (RAHUL, SURYA), O25 + '; ' + O26),
    ('E004717', [('Civil maintenance of Project Complex incl. CPTI; Housekeeping of Project Complex', RAHUL), ('TS#2', VINAYY)], None, O25),
    ('E022612', [('Caster-IV; Secondary ventilation system of SMS-II; MEP: SMS-II, NCP packages', PEDAPUDI)], None, O25),
    ('E024940', [('COB#7 Battery Proper & Oven Machines (Pkg-2)', KKPATRA), ('Caster-IV', PEDAPUDI)], (KKPATRA, PEDAPUDI), O25 + '; ' + O26),
    ('E025167', [('Project Manager: Upgradation of electrical systems in 2 nos Hot Metal Handling Cranes at SMS-2, RSP', RAHUL),
                 ('Caster-IV; New SMS-1', PEDAPUDI), ('RSP Expansion', DILLIP)], (RAHUL, PEDAPUDI), O25 + '; ' + O26),
    ('E024230', [('DSO - All Projects', RAHUL)], None, O25 + '. Order says reports to CGM(Safety & FS), who is outside this chart; placed under Rahul Agrawal (Safety in ongoing projects).'),
    ('E022859', [('Safety at Project sites', RAHUL)], None, O25),
    ('E011824', [('ED(Projects) Secretariat; DPMS implementation in Plant; Solar Power Projects', ED)], None, O25),
    (NANDA, [('Projects: all packages of Caster-IV, New CRM, enabling packages under Expansion, New SMS-I, Govt. audit; AMR: CGM(Services), CRM, SSM and areas of MM(Projects) MS, AK, TP, TS', GYANENDRA)], None,
     O25 + '. Order says reports to Gyanendra Mishra (E001034, not in Employee Master); placed under Aswini Kumar Sahu.'),
    (VSHARMA, [('Projects: New Pellet Plant on COM basis, all HSM-II packages, all New Plate Mill packages, internal audit reply; AMR: HSM I, HSM II, CAPEX MIS for Mines and areas of MM(Projects) DS, DKS, PKM, AKS', GYANENDRA)], None,
     O25 + '. Order says reports to Gyanendra Mishra (E001034, not in Employee Master); placed under Aswini Kumar Sahu.'),
    ('H000677', [('Projects: COB#1, COB#2, 3, 4 & 6, CHP, CDCP, CCD, CCD up-gradation, Product testing lab for SPP & HSM2; AMR: CGM(BF), CGM(CO&CC), CGM(C&IT)', NANDA)], None, O25),
    (MALYA, [('Projects: Normalizing Furnace for NPM, Micro-Pellet on COM basis, coal transport COB#6 to COB#1-5, CCP, simultaneous blowing of SMS, utility packages, interplant transportation, civil/structural/water packages of SMS; AMR: SMS-I & II, Refractories, LDBP, CP-II, RCL', NANDA)], None, O25),
    ('H000636', [('Projects: Mechanical erection of BOF & CCP, Heat treatment facility in SPP; AMR: FMM, HEMM for Mines, all procurement items of Mines area', VSHARMA)], None, O25),
    ('H000672', [('Projects: 4th stove for BF#5, STP Township, MDO, composite & service contracts for Mines; AMR: CGM(RMHP), Safety & Fire Services, non-plant procurement of Mines', VSHARMA)], None, O25),
    ('E005253', [('Projects: BF#5, BF#1 revamping, all COB#7 packages, ZLD packages, SAIL-JSU, all consultancy contracts, EOT crane (250+75/10)t for SMS-2; AMR: SP-I, SP-II, SP-III, PM, NPM, SPP, Pipe Plant, Roll Shop', VSHARMA)], None, O25),
    ('E021177', [('Projects: Oxygen Plant, power supply for Oxygen Plant; AMR: CGM(Electrical), CPP-I, IGH, CGM(Utilities), EMD, MIS; E-tendering platform, IPMS, digitisation of MM activities in SAP', VSHARMA)], None, O25),
    ('E024881', [('Projects: all soil investigation cases, all Railway infrastructure packages, all power supply packages, non-works area, misc. civil works & site jobs, rate contracts for Project Dept.; AMR: CE(S), Town Engg. & TS, CGM(Mechanical)', NANDA)], None, O25),
    ('E024953', [('Projects: PD bonds, customs & other tax cases; AMR: Transport, Env. Engg., procurement of air coolers/ACs, refrigerators, photocopiers, furniture, TVs & conferencing equipment, RDCIS', MALYA)], None, O25),
    (AMAR, [('In-Charge of F&A(Projects): capital budgeting, CAPEX, commercial evaluation of projects, processing of bills, IPSC, non-plan budget, accounting, audit', ASWINI)], None, O25),
    (BEHURIA, [('Concurrence, CEC/RA/NTC, change orders, delay analysis, closure of contracts - Iron & Steel & Town; payments for listed projects and AMR areas; project review & appraisal, ISO, fund utilisation, PSU reconciliation, asset register, EDC/IDC/FE loss accounting, establishment & administration', AMAR)], None, O25),
    ('E021213', [('Concurrence, CEC/RA/NTC, change orders, delay analysis, closure of contracts - Mills area; concurrence for Services, M&HS, Mines & SPU; payments for enabling packages, MECON & Dastur consultancy, civil works under Expansion and listed AMR areas; project review, asset register, EDC/IDC accounting, establishment, finalisation of OSL', AMAR)], None, O25),
    ('E002177', [('CEC/RA/NTC, change orders, delay analysis, closure of contracts; payments for COB#7, NHSM, COB rebuilding, area drainage, interplant telecom, roads under Expansion and listed AMR areas; income tax & GST, ISA/IUCA clearance, MOD-I, WIP review, capitalisation, closing of accounts & audit; MIS (BG, LC, capital budget, fund utilisation); ERP & DPMS in Project Finance', AMAR)], None, O25),
    ('H000970', [('Payments: ZLD packages, OGOM projects, Lime & Dolomite plants, SMS-II packages, BF#5, Caster#4, New Plate Mill, CCD up-gradation, MSDS, boiler, STG & BPTG, SCADA, SP-III, compressed air, RMHS, pellet plant, SPP heat treatment, turbo blower; listed AMR areas; capital payments (CSR, sports, horticulture, CISF, EDC, imprest); bill pending report, fund requirement, statutory compliance; ERP & DPMS in Project Finance', BEHURIA)], None, O25),
]


def main(master_path, template_path, out_path):
    master = {}
    for row in openpyxl.load_workbook(master_path, read_only=True)['Employees'].iter_rows(min_row=2, values_only=True):
        if row[0]:
            master[str(row[0]).strip()] = {'name': row[1], 'department': row[2], 'designation': row[3]}
    template = openpyxl.load_workbook(template_path, read_only=True)
    code = {}
    for sheet in ['Departments Lookup', 'Designations Lookup']:
        code[sheet] = {name: c for c, name in template[sheet].iter_rows(min_row=2, values_only=True)}
    server_numbers = {str(r[0]) for r in template['Employees Lookup'].iter_rows(min_row=2, values_only=True) if r[0]}
    seen, problems = set(), []
    for number, items, override, _ in PEOPLE:
        if number in seen:
            problems.append('duplicate ' + number)
        seen.add(number)
        for n in [number] + [o for _, o in items if o] + list(override or []):
            if n not in master or n not in server_numbers:
                problems.append(f'{n} not in Employee Master on the server')
    if problems:
        sys.exit('\n'.join(sorted(set(problems))))
    book = openpyxl.Workbook()
    emp = book.active
    emp.title = 'Employees'
    emp.append(['SAIL Personal Number', 'Manager SAIL Personal Number', 'Position', 'Department Code', 'Designation Code', 'Unit Code', 'Project Codes', 'Reporting Officer 2 SAIL Personal Number', 'Remarks / Area'])
    aor = book.create_sheet('Responsibilities')
    aor.append(['SAIL Personal Number', 'Responsibility ID', 'Responsibility', 'KPA Codes', 'Order'])
    review = book.create_sheet('Review')
    review.append(['SAIL Personal Number', 'Name', 'Designation', 'Reporting officer 1', 'Reporting officer 2', 'Other officers (kept in responsibility bullets)', 'Remarks'])
    name = lambda n: master[n]['name'] if n else ''
    for number, items, override, remarks in PEOPLE:
        officers = []
        for _, o in items:
            if o and o != number and o not in officers:
                officers.append(o)
        o1, o2 = override if override else ((officers + [None, None])[:2])
        m = master[number]
        emp.append([number, o1 or '', m['designation'], code['Departments Lookup'][m['department']], code['Designations Lookup'][m['designation']], '', '', o2 or '', remarks])
        many = len(officers) > 1
        for i, (text, o) in enumerate(items, start=1):
            aor.append([number, '', f'{text} (reports to {name(o).title()})' if many and o else text, '', i])
        review.append([number, m['name'], m['designation'], name(o1), name(o2), ', '.join(name(o) for o in officers if o not in (o1, o2)), remarks])
    for ws in book:
        ws.freeze_panes = 'A2'
        for cell in ws[1]:
            cell.fill = PatternFill('solid', fgColor='152C4A')
            cell.font = Font(color='FFFFFF', bold=True)
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 30
        for r in ws.iter_rows(min_row=2):
            for c in r:
                c.alignment = Alignment(vertical='top', wrap_text=True)
    book.save(out_path)
    left_out = sorted(set(master) - seen)
    print(f'{len(PEOPLE)} people, {aor.max_row - 1} responsibilities -> {out_path}')
    print('In Employee Master but not placed:', ', '.join(f'{n} {master[n]["name"]}' for n in left_out) or 'none')


if __name__ == '__main__':
    main(*sys.argv[1:4])
