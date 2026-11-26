# Online A/T Register — requirement (from the user, 2026-11-16)

Module: Project Material Management (Project MM) / Contract Management. Capture, track, edit, search,
filter, export and report all tender-to-A/T (Acceptance of Tender) records.

## Main register — columns in this exact sequence
1. Sl. No. (auto-generated)
2. Indent No.
3. Indenting Department
4. Tender No.
5. Tender Date
6. Type of Bidding (1 Part / 2 Part / 3 Part)
7. Last Date of Receipt of Tender
8. Description
9. Estimate – Net of ITC (₹)
10. Gross Estimate – Including GST (₹)
11. Type of Sanction
12. Mode of Tender
13. No. of Bids Received
14. No. of Parties Not Qualified After Technical Evaluation
15. No. of Price Bids Opened
16. Whether Contract Awarded to L-1? (Yes / No)
17. A/T No.
18. A/T Date
19. Contractor / Supplier Name
20. Order Value – Net of ITC (₹)
21. Gross Order Value – Including GST (₹)
22. Delivery / Contract Validity Date
23. Negotiation Conducted? (Yes / No)
24. Savings Obtained Through Negotiation (₹)
25. MSME Applicable? (Yes / No)
26. Integrity Pact Signed / No. of Bidders

## Add New A/T Record form
All fields mandatory except those genuinely not applicable. Date pickers for dates, dropdowns for standard
selections, number-only bid counts, INR formatting for estimate / order value / savings.

Dropdowns:
- Type of Sanction: AMR, Corporate AMR, KFW, Non-Plan, Revenue
- Mode of Tender: OTE, LTE, STE-P, STE-NP, Nomination, IPTR, Regularising Order
- Type of Bidding: 1 Part, 2 Part, 3 Part
- L-1 Awarded / Negotiation / MSME: Yes, No

## Business rules
- Sl. No. generated automatically.
- Tender Date ≤ Last Date of Receipt of Tender.
- A/T Date ≥ Tender Date.
- Price Bids Opened ≤ Bids Received; Technically Disqualified ≤ Bids Received.
- Negotiation Savings shown only when Negotiation = Yes (otherwise zero/blank).
- Highlight records where A/T No. or A/T Date is pending.
- Savings against Estimate = Estimate Net of ITC − Order Value Net of ITC (calculated, displayed).
- Separate Negotiation Savings field entered by the dealing officer.
- Keep created date, last modified date, last modified by, and full change history per record.
- No permanent deletion: archive / inactive status with audit trail.

## Main dashboard
- Total A/Ts issued; total gross order value; total savings against estimate; total negotiation savings
- Tender-wise status: Tendered, Technical Evaluation, Price Bid Opened, A/T Issued
- Department-wise and mode-of-tender-wise summary
- Monthly A/T issue trend
- Pending A/T records; overdue delivery / contract validity records

## Filters
Indenting Department, Tender Date range, A/T Date range, Mode of Tender, Type of Sanction,
Contractor/Supplier, MSME, L-1 status, Integrity Pact status.

## Export and access
- Export to Excel and PDF.
- Roles: Data Entry User, Dealing Officer, Department Head, Admin.
- Department Head sees consolidated reports; each Dealing Officer sees and updates only their assigned records.

## Related earlier rule (2026-11-16)
Project MM is visible to all employees reporting to department PROJECTS-COMML; an individual sees their own
records and their peers' (consolidated).
