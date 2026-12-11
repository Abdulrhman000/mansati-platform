# Zeroing Tool — Engineering Extraction of `05-Platform-KSA.xlsx`

> **Gate:** T-200, analysis half. **Status:** draft for architect review. Not committed.
> **Source:** `docs/inputs/g1/zeroing-tool/05-Platform-KSA.xlsx` (title property: «منصة ذكاء قرار التصفير — السعودية», creator «منصة ذكاء القرار لتصفير الإجراءات», created 2026-09-13, modified 2026-10-16, platform version 2.0 per `26_Product_Version_Control!A6:C6`).
> **Method:** I loaded the workbook twice with openpyxl 3.1.5, once with `data_only=False` (formulas) and once with `data_only=True` (cached values). I parsed every formula for cross-sheet and named-range references, built a column-level dependency graph and ran Tarjan's SCC algorithm on it. Workbook content was treated as data only.
> **Conventions:** Cell addresses use row 6 as the first data row unless stated. `xN` means the same formula is filled down N rows. Arabic sheet and field names are kept verbatim. Named ranges are written in `CODE` style. "Magic number" means a literal constant inside a formula rather than a setting in `01B_Settings_Engine`.

---

## 0. Headline facts

| Fact | Value |
|---|---|
| Sheets | 67 (66 visible; `_Dashboard_Data` is hidden). No hidden rows. Columns U–Z are hidden on the 8 display sheets (`لوحة القيادة`, `قسم 1`…`قسم 7`) and hold chart data. |
| Formula cells | 136,790. Cached values: **0**. The workbook has never been calculated by Excel; `fullCalcOnLoad=True`. It was generated programmatically. |
| Defined names | 233 workbook-scoped names. No local names. |
| Tables | 1 (`Table1` = `05_ZB_AI_Matrix!N6:O8`, a gate-type legend). |
| Charts | 9, all on the display sheets (8 bar, 3 doughnut series), fed from hidden columns U:W. The radar chart that `05B_ZB_Scorecard!A2` promises **does not exist**. |
| Cell comments | 17, all methodology tooltips tagged with measurement IDs `[M01]`…`[M21]`, on `03B` (10), `17B` (1), `44` (3), `46`, `47`, `50`. |
| Protection | Sheet protection is on for all 67 sheets. |
| `#REF!` / external links / circular references | None. The column-level graph has **0 strongly connected components**, so there is no cell-level circularity. |
| Sample data | **None.** Every transactional sheet (02, 03, 03B, 04, 06–18, 44–52) is empty below the header row. Only reference and configuration tables are populated. No personal data was found (scan for phone, email and 10-digit IDs: 0 hits). |
| Country binding | KSA in 28+ cells: currency «ريال سعودي», the Sadad payment sheet and stage, DGA/NCA/SDAIA/PDPL frameworks, and the «السعودية» titles (§6.6). |

---

## 1. Sheet inventory

Legend for **Role**: IN = data-entry grid, CALC = calculation engine, REF = reference/lookup/config, OUT = dashboard/report, DOC = static documentation/template, NAV = navigation.
"F / C" = formula cells / constant (non-empty, non-formula) cells. "DV" = data-validation rules. "CF" = conditional-format ranges.

| # | Sheet | Role | Dims | F / C | DV | CF | Inferred purpose |
|---|---|---|---|---|---|---|---|
| 0 | لوحة القيادة | OUT/NAV | A1:V160 | 104 / 84 | 5 | 6 | Main cockpit: KPIs, status lights, top-5 opportunities, 2 charts |
| 1 | قسم 1 الاكتشاف | OUT | A1:V160 | 54 / 60 | 3 | 7 | Section page: discovery and prioritisation |
| 2 | قسم 2 التشخيص | OUT | A1:W160 | 77 / 83 | 3 | 6 | Section page: diagnosis (procedures, patterns, ZB matrix) |
| 3 | قسم 3 التصميم | OUT | A1:V160 | 105 / 113 | 3 | 16 | Section page: future design (journey, data, consents, agent) |
| 4 | قسم 4 التنفيذ | OUT | A1:V160 | 64 / 71 | 3 | 8 | Section page: execution and readiness |
| 5 | قسم 5 الأثر | OUT | A1:W160 | 47 / 57 | 3 | 5 | Section page: impact |
| 6 | قسم 6 التقارير | OUT | A1:V160 | 53 / 55 | 3 | 1 | Section page: reports |
| 7 | قسم 7 الحوكمة | OUT | A1:R160 | 47 / 97 | 3 | 3 | Section page: governance |
| 8 | 00_Country_Profile_Bilingual | REF | A1:D9 | 0 / 26 | 0 | 0 | Country (KSA), sectors, version, evidence snapshot 2026-10-03 |
| 9 | 00_Executive_Landing | OUT | A1:L64 | 50 / 103 | 0 | 6 | Executive landing page fed from `_Dashboard_Data` |
| 10 | 00_Home | NAV/DOC | A1:L73 | 0 / 141 | 0 | 0 | Module map (Module 1…12 → sheets) |
| 11 | 01_Lists_Settings | REF | A1:C263 | 0 / 658 | 0 | 0 | 36 enumerations (§5.1) |
| 12 | 01B_Settings_Engine | REF | A1:H148 | 4 / 394 | 0 | 0 | All weights, thresholds, bands, constants (§5.2) |
| 13 | 22_Masters | REF | A1:F41 | 2 / 181 | 0 | 0 | 8 selection criteria (SEL-01..08) + 22 readiness-gate items (RD-01..22) |
| 14 | 02_Opportunity_Intake | IN+CALC | A1:AO505 | 1001 / 45 | 34 | 2 | Module 1: opportunity register (500 rows) |
| 15 | 03_Selection_Scoring | IN+CALC | A1:Q805 | 5601 / 21 | 2 | 2 | Committee scoring, 8-row bundle per opportunity |
| 16 | 03B_Priority_Engine | CALC | A1:CC505 | 31500 / 95 | 7 | 14 | Module 2: priority, recommendation, confidence, override, portfolio, public value |
| 17 | 04_Initiative_Master | IN+CALC | A1:AC505 | 4500 / 33 | 2 | 4 | Module 3: initiative control centre |
| 18 | 05_ZB_AI_Matrix | REF | A1:O505 | 19 / 210 | 0 | 0 | Module 4: 17 zeroing/agentic criteria with weights and gates |
| 19 | Services-Scorecards Mapping | IN+CALC | A1:AB1705 | 26499 / 32 | 2 | 3 | Maturity radar, 17-row bundle per service |
| 20 | 05B_ZB_Scorecard | CALC | A1:T105 | 1721 / 33 | 0 | 11 | Per-initiative roll-up across 5 dimensions |
| 21 | 06_Baseline_Targets | IN+CALC | A1:P505 | 500 / 20 | 4 | 0 | Baseline/target/actual KPI register |
| 22 | 07_Journey_AsIs_ToBe | IN | A1:R505 | 0 / 22 | 14 | 1 | Module 6: step-level journey map |
| 23 | 07B_Journey_Impact | CALC | A1:V505 | 10000 / 26 | 0 | 6 | As-is vs to-be reductions |
| 24 | 08_NLU_Conversation | IN | A1:P505 | 0 / 20 | 13 | 0 | Conversation design scenarios |
| 25 | 09_Data_Once_Only | IN | A1:P505 | 0 / 20 | 10 | 1 | Once-only data matrix |
| 26 | 09B_Data_Readiness | IN+CALC | A1:U505 | 1500 / 32 | 1 | 1 | Module 7: data readiness, 6 dimensions |
| 27 | 10_Decisions_Consents | IN | A1:P505 | 0 / 20 | 11 | 1 | Consent/decision design per agent action |
| 28 | 10B_AI_Agent_Design | IN+CALC | A1:AF505 | 500 / 36 | 3 | 1 | Module 5: agent design canvas with KPI targets/actuals |
| 29 | 11_Integration_State | IN | A1:P505 | 0 / 20 | 3 | 1 | Integration and state persistence |
| 30 | 12_Actions_Audit_Log | IN | A1:N505 | 0 / 18 | 3 | 1 | Actions performed on behalf of customer |
| 31 | 13_Exceptions_Handoff | IN+CALC | A1:R505 | 500 / 22 | 12 | 1 | Exceptions and human hand-off |
| 32 | 14_Payment_Sadad | IN | A1:P505 | 0 / 20 | 4 | 1 | Payment flow (KSA Sadad) |
| 33 | 15_Testing_Readiness | IN+CALC | A1:R505 | 4000 / 22 | 1 | 1 | 22-item launch gate per initiative |
| 34 | 16_Launch_Adoption | IN | A1:N505 | 0 / 18 | 3 | 1 | Launch and adoption activities |
| 35 | 17_Performance_Impact | IN+CALC | A1:Q505 | 500 / 21 | 10 | 0 | Post-launch KPI readings |
| 36 | 17B_Impact_Engine | IN+CALC | A1:BI505 | 17500 / 65 | 2 | 9 | Operational, financial, citizen and AI impact |
| 37 | 18_Risks_Issues_Decisions | IN | A1:O505 | 0 / 19 | 3 | 1 | RAID log |
| 38 | _Dashboard_Data | CALC (hidden) | A1:T84 | 117 / 167 | 0 | 0 | KPI aggregation layer (`DB_*` names) |
| 39 | 19_Exec_Dashboard | OUT | A1:L55 | 35 / 42 | 0 | 0 | Executive dashboard |
| 40 | 20_Delivery_Dashboard | OUT | A1:D15 | 10 / 37 | 0 | 1 | Delivery blockers |
| 41 | 25_Executive_Report | OUT | A1:D71 | 31 / 57 | 0 | 0 | Auto-built executive report for one initiative |
| 42 | 23_AI_Prompt_Library | REF | A1:M20 | 0 / 212 | 0 | 0 | 15 LLM prompts PRM-01..15 |
| 43 | 24_Governance_Audit | REF+IN | A1:N505 | 984 / 55 | 3 | 1 | Role matrix (rows 6–10) + change audit trail (rows 14–505) |
| 44 | 24B_AI_Audit_Trail | IN+CALC | A1:P505 | 500 / 20 | 1 | 2 | AI run log with human approval |
| 45 | 26_Product_Version_Control | DOC | A1:K30 | 0 / 22 | 1 | 0 | Release log (one row, v2.0, 2026-10-15) |
| 46 | 21_References | DOC | A1:D505 | 0 / 25 | 0 | 0 | References (UAE agentic guide + KSA frameworks) |
| 47 | 27_Access_Roles_Bilingual | DOC | A1:E10 | 0 / 37 | 0 | 0 | Compliance-layer roles (KSA) |
| 48 | 28_Change_Audit_Bilingual | DOC | A1:J7 | 0 / 30 | 0 | 0 | Change log CHG-001..003 (2026-10-05) |
| 49 | 29_National_Global_Frameworks | DOC | A1:I13 | 0 / 66 | 0 | 0 | KSA + global framework mapping |
| 50 | 30_Data_Privacy_Templates | DOC | A1:G12 | 0 / 65 | 0 | 0 | Classification/privacy templates |
| 51 | 31_Offline_API_Implementation | DOC | A1:E10 | 0 / 37 | 0 | 0 | Offline operation and API plan |
| 52 | 32_Field_Training_Bilingual | DOC | A1:F11 | 0 / 50 | 0 | 0 | 7-module training curriculum |
| 53 | 40_Data_Entry_Guardrails | DOC | A1:G9 | 0 / 45 | 0 | 0 | PII and evidence guardrails |
| 54 | 41_Enterprise_Access_Approval | DOC | A1:G11 | 0 / 59 | 0 | 0 | Workbook role scopes |
| 55 | 42_Approval_Workflow | CALC/DOC | A1:H9 | 5 / 36 | 1 | 0 | 5-stage approval workflow with live status |
| 56 | 43_Change_Request_Register | IN | A1:L6 | 0 / 14 | 1 | 0 | Change-request register (empty) |
| 57 | 44_Procedure_Registry | IN+CALC | A1:BL305 | 12900 / 68 | 7 | 0 | Module 12: procedure = unit of analysis; 14 waste patterns |
| 58 | 45_Service_Procedure_Map | IN+CALC | A1:L605 | 4200 / 16 | 2 | 0 | Service ↔ procedure link table |
| 59 | 46_Execution_Readiness | IN+CALC | A1:N305 | 1800 / 18 | 1 | 0 | 6-dimension procedure readiness |
| 60 | 47_Digital_Complexity | IN+CALC | A1:M305 | 1500 / 17 | 2 | 0 | Digital complexity score 0–100 |
| 61 | 48_Pattern_Library | REF | A1:I90 | 60 / 276 | 1 | 0 | WP-01..14 thresholds, keyword dictionary, human-act test |
| 62 | 49_Pattern_Signals | IN+CALC | A1:M305 | 1500 / 17 | 2 | 0 | Human verification of waste signals |
| 63 | 50_Treatment_Engine | CALC+IN | A1:O305 | 3300 / 19 | 1 | 0 | Treatment recommendation per procedure |
| 64 | 51_Agentic_Candidacy | IN+CALC | A1:P305 | 2400 / 20 | 4 | 0 | Smart-agent nomination (6 conditions) |
| 65 | 52_Decision_Trace | IN+CALC | A1:M505 | 1000 / 17 | 1 | 0 | Decision provenance log |
| 66 | 53_Measurement_Library | DOC | A1:H36 | 0 / 245 | 0 | 0 | Measurement catalogue M01..M29 (text only) |

**Common layout (all grid sheets):** A1 = title, A2 = instruction, A3 = guidance, A4 = breadcrumb «◀ القائمة · …», row 5 = column headers, rows 6..N = data. Capacity: 500 rows for opportunity and initiative sheets, 300 for procedure sheets, 600 for the service-procedure map, 800 for committee scoring (100 × 8) and 1,700 for the maturity radar (100 × 17).

**Hidden content:** `_Dashboard_Data` (whole sheet, `state=hidden`). Columns U:Z on sheets 0–7 are hidden. U:W hold chart series, for example `لوحة القيادة!U10:V14` for the top-5 bar chart and `U2:V6` for the recommendation doughnut. There are no hidden rows.

---

## 2. Dependency graph

### 2.1 Sheet categories

| Category | Sheets |
|---|---|
| **Configuration / reference** | `01_Lists_Settings`, `01B_Settings_Engine`, `22_Masters`, `05_ZB_AI_Matrix`, `48_Pattern_Library`, `23_AI_Prompt_Library` |
| **Primary input grids** | `02_Opportunity_Intake`, `03_Selection_Scoring` (G, I–M), `44_Procedure_Registry` (A–T, AZ, BJ, BK), `45_Service_Procedure_Map` (A, C, E–G), `46_Execution_Readiness` (C–H, M–N), `47_Digital_Complexity` (C–J), `49_Pattern_Signals`, `51_Agentic_Candidacy` (D, E, G, H, K–N), `09B_Data_Readiness`, `Services-Scorecards Mapping` (A–D, L, N–S), `04_Initiative_Master`, `07_Journey_AsIs_ToBe`, `15_Testing_Readiness`, `17B_Impact_Engine` (I–N, W–X, AF–AG, AJ–AK, AM–AN, AP–AS, AU–AY), `18_Risks_Issues_Decisions`, `03B_Priority_Engine` (override X–AB, decision AS–AZ, BC, BM–BO) |
| **Design / operational registers (input only, no engine reads them)** | `06`, `08`, `09`, `10`, `10B`, `11`, `12`, `13`, `14`, `16`, `17`, `24`, `24B`, `52`, `43` |
| **Calculation engines** | `03B_Priority_Engine`, `44`…`47`, `49`, `50`, `51`, `Services-Scorecards Mapping`, `05B_ZB_Scorecard`, `07B_Journey_Impact`, `17B_Impact_Engine`, `04_Initiative_Master` (computed columns) |
| **Aggregation** | `_Dashboard_Data` (hidden), `42_Approval_Workflow` (F5:F9) |
| **Output / dashboards** | `لوحة القيادة`, `قسم 1…7`, `00_Executive_Landing`, `19_Exec_Dashboard`, `20_Delivery_Dashboard`, `25_Executive_Report` |
| **Static documentation** | `00_Home`, `00_Country_Profile_Bilingual`, `21`, `26`, `27`–`32`, `40`, `41`, `53` |

### 2.2 Mermaid flowchart (engine-relevant edges only)

```mermaid
flowchart LR
  subgraph CFG[Configuration]
    L[01_Lists_Settings]
    S[01B_Settings_Engine]
    M22[22_Masters]
    ZBM[05_ZB_AI_Matrix]
    PL[48_Pattern_Library]
  end
  subgraph PROC[Procedure layer - sheet-level cycle]
    P44[44_Procedure_Registry]
    P45[45_Service_Procedure_Map]
    P46[46_Execution_Readiness]
    P47[47_Digital_Complexity]
    P50[50_Treatment_Engine]
    P51[51_Agentic_Candidacy]
  end
  subgraph INIT[Initiative layer - sheet-level cycle]
    I04[04_Initiative_Master]
    I17B[17B_Impact_Engine]
    I07B[07B_Journey_Impact]
  end
  OI[02_Opportunity_Intake] --> PRI[03B_Priority_Engine]
  SEL[03_Selection_Scoring] --> PRI
  M22 --> SEL
  M22 --> TR[15_Testing_Readiness]
  DR[09B_Data_Readiness] --> PRI
  S --> PRI
  OI --> P45
  PL --> P44
  S --> P44
  L --> P50
  L --> P51
  P44 <--> P45
  P44 <--> P46
  P44 <--> P47
  P44 <--> P50
  P44 <--> P51
  P46 --> P50
  P47 --> P50
  P51 --> P50
  P44 --> SIG[49_Pattern_Signals]
  PL --> SIG
  SIG --> PRI
  P45 --> PRI
  P44 --> PRI
  P46 --> PRI
  P50 --> PRI
  ZBM --> SSM[Services-Scorecards Mapping]
  S --> SSM
  PRI --> I04
  SSM --> I04
  TR --> I04
  RISK[18_Risks_Issues_Decisions] --> I04
  I04 <--> I17B
  I04 --> I07B
  J07[07_Journey_AsIs_ToBe] --> I07B
  I07B --> I17B
  OI --> I17B
  S --> I17B
  I04 --> SC[05B_ZB_Scorecard]
  SSM --> SC
  PRI --> DB[_Dashboard_Data]
  I04 --> DB
  I17B --> DB
  P44 --> DB
  P50 --> DB
  SSM --> DB
  TR --> DB
  RISK --> DB
  GA[24_Governance_Audit] --> DB
  AIT[24B_AI_Audit_Trail] --> DB
  DB --> OUT[Dashboards: لوحة القيادة, قسم 1-7, 00_Executive_Landing, 19, 20]
  PRI --> RPT[25_Executive_Report]
  I04 --> RPT
  I17B --> RPT
  PRI --> WF[42_Approval_Workflow]
```

Edge weights (formula reference counts, consumer → provider), taken from the graph scan:
`03B → 01B` 53,500; `03B → 02` 51,500; `03B → 45` 5,500; `03B → 03` 3,500; `03B → 49` 2,500; `03B → 09B` 2,000; `44 → 01B` 9,000; `44 → 48` 5,100; `50 → 44` 12,300; `45 → 44` 6,000; `07B → 07` 15,000; `17B → 02` 7,000; `17B → 01B` 7,000; `04 → 15` 5,500; `04 → 18` 4,500; `05B → Services` 4,050; `Services → 05` 13,600; `_Dashboard_Data` reads from 16 sheets.

### 2.3 Topological order

At sheet level the graph has two cycles. Neither is a cell-level circular reference: the column-level graph has 0 SCCs. Each cycle arises because row-aligned sheets mirror each other's ID columns.
- **SCC-P (procedure layer):** {44, 45, 46, 47, 50, 51}. 46, 47, 50 and 51 copy `44!A:B` row by row, and 44 reads back `46!I`, `47!K`, `50!G`, `51!J` and `45!C`.
- **SCC-I (initiative layer):** {04, 17B, 07B}. 17B and 07B look up `04!D` and `04!U`; 04 reads `17B!AD`, `AI` and `T`.

Evaluation order, with the condensed SCCs as single nodes:

1. **L0 (no formula dependencies):** `01_Lists_Settings`, `01B_Settings_Engine`, `22_Masters`, `48_Pattern_Library`, `02_Opportunity_Intake`, `07_Journey_AsIs_ToBe`, `09B_Data_Readiness`, `18_Risks_Issues_Decisions`, `06`, `08`, `09`, `10`, `10B`, `11`, `12`, `13`, `14`, `16`, `17`, `24_Governance_Audit`, `52_Decision_Trace`, all DOC sheets.
2. **L1:** `05_ZB_AI_Matrix` (needs `T_CriticalGate`), `03_Selection_Scoring`, `15_Testing_Readiness`, `24B_AI_Audit_Trail`.
3. **L2:** `Services-Scorecards Mapping`; **SCC-P**. Inside SCC-P the order is 45 B/D → 44 base columns (G, U, V, W, X–AE, AT, BA–BI, BL) → 46 → 47 → 51 → 50 → 44 roll-ups (AB, AF–AL, AN–AY) → 45 I–L.
4. **L3:** `49_Pattern_Signals`.
5. **L4:** `03B_Priority_Engine`.
6. **L5:** **SCC-I**. Inside SCC-I the order is 04 base (I, AA from 03B; Q from Services; R, V, Z) → 07B → 17B → 04 X, Y.
7. **L6:** `05B_ZB_Scorecard`, `_Dashboard_Data`, `42_Approval_Workflow`.
8. **L7:** `لوحة القيادة`, `قسم 1…7`, `00_Executive_Landing`, `19_Exec_Dashboard`, `20_Delivery_Dashboard`, `25_Executive_Report`.

**Inside `03B` (one row):** D–H → I → J, K → L → BH → BI, BJ, BK → BL → BD → M → N, O → T → BE → P → AC → AD → AF–AJ → AK → AL–AO → R, AE → BG → AQ → Q. Then BX → BY, BZ → CA, CB → BS, BT → CC → BU → BV → BR → BW, followed by AR → AW → BA → BB → BP → BQ.

### 2.4 Named-range usage

- **Used by engines:** all `W_*`, `T_Start`/`T_Analyze`/`T_Monitor`/`T_CriticalGate`, `G_*`, `M_*`, `CONF_*`, `C_*` (except `C_Currency`, which is used for display only), the `BND_*` bands, `PV_W_*`, `PF_*`, `PP_W_*`, `CV_*`, `SV_W_*`, `PAT_T1..T14`, `PAT_T3B`, `DC_*`, `TR_*`, `EX_*`, `EV_MinLen`, `SVC_MaxGap`, `AG_MinVolume`, `HC_MinRef`, `HumanActTypes`, `STEP_KW`, `STEP_KW_LABEL`, `SEL_*`, `RD_*`, `ZB_*` (except `ZB_Names`).
- **Defined but never referenced by any formula or validation (28):** `AI_Provider`, `AI_Model`, `AI_Language`, `AI_Temp`, `AI_MaxTokens`, `AI_Mode` (reserved for an external LLM connector); **`PV_CapTime`, `PV_CapSteps`, `PV_CapDocs`, `PV_CapTouch`, `PV_CapVolume`, `PV_CapCost`, `PV_CapAppr`, `PV_CapUsers`, `PV_CapEffort`** (all 9 public-value calibration caps are dead, because public value uses percentile ranks instead); `T_Reject` (text «استبعاد»); `ZB_Names`; the lists `PriorityList`, `ScoreList`, `GateList`, `NominationList`, `RecommendationList`, `ReleaseTypeList`, `DataReadyList`; and `DB_HoursSaved`, `DB_WeightStatus`, `DB_AnnDays`, `DB_AnnValue`.
- **Used only on display sheets (not in engine logic):** `IMP_MaxVerify` (`قسم 5`), `HC_MaxShare` (`قسم 2`), `C_Currency`.

---

## 3. Engines

The workbook contains 14 engines. Each section below lists inputs, verbatim key formulas, pseudo-code, and outputs.

### E1. Opportunity intake completeness engine (`02_Opportunity_Intake`)

**Inputs** (row 6..505):

| Col | Field | Type / allowed |
|---|---|---|
| A | معرف الفرصة | free text ID (key) |
| B | الجهة | text |
| C | القطاع | `SectorList` (12) |
| D | معرف الخدمة/الرحلة | text (joins to `45!A`) |
| E | اسم الخدمة/الرحلة | text |
| F | مرحلة رحلة المتعامل | `JourneyStageList` (8) |
| G, H | problem, desired outcome | text, PII-guard DV |
| I | الفئة المستفيدة | text |
| J, K | annual volume, users | whole 0..10,000,000 |
| L | lead time (working days) | decimal 0..3650 |
| M | annual operating cost | decimal 0..1e10 |
| N, O, P, Q | steps, approvals, documents, touchpoints | whole 0..10,000,000 |
| R–X | معاناة, استراتيجية, قابلية الإلغاء, الأتمتة, AI, جاهزية البيانات, الجدوى | whole 0..5 |
| Y | مانع حاكم؟ | **free text with PII-guard DV only**; the logic tests `="نعم"` |
| Z, AA, AB, AC, AD | blocker description, owner, date, nomination status, evidence link | text (PII-guard DV) |
| AG–AJ | [AI] outputs | text written by an LLM |
| AL | الأولوية الاجتماعية | list «مرتفعة,متوسطة,منخفضة,لا تنطبق» |
| AM | الإلزامية | «إلزامية نظاماً,اختيارية» |
| AN | بديل غير رقمي | «نعم,لا,لا ينطبق» |
| AO | أثر التأخير | «يمنع حقاً أو دخلاً,يؤخر خدمة أساسية,إزعاج محدود» |

**Verbatim formulas**
- `AE6` (x500): `=IF($A6="","",(COUNTA($A6:$B6,$E6,$G6:$H6,$AA6,$AB6,$AD6)+COUNT($J6:$X6))/23)`
- `AF6` (x500): `=IF($A6="","",IF($Y6="نعم","مانع حاكم — لا تُرشَّح",IF($AE6>=1,"مكتمل — جاهزة للترتيب","ناقص: "&TEXT(ROUND(21-21*$AE6,0),"0")&" حقلاً إلزامياً")))`
- PII guard (custom DV on G, H, Y–AD, AG–AJ): `AND(ISERROR(SEARCH("هوية",SUBSTITUTE(SUBSTITUTE(G5,"الهوية الرقمية",""),"هوية رقمية",""))),ISERROR(SEARCH("جواز",G5)),ISERROR(SEARCH("هاتف",G5)),ISERROR(SEARCH("جوال",G5)),ISERROR(SEARCH("بريد",G5)),ISERROR(SEARCH("patient",G5)),ISERROR(SEARCH("medical record",G5)),ISERROR(SEARCH("mrn",G5)),ISERROR(SEARCH("اسم المتعامل",G5)),ISERROR(SEARCH("عنوان المنزل",G5)))`
- `C4` capacity banner: warns above 90 opportunities and flags the overflow above 100 ("committee cannot score past 100").

**Pseudo-code**
```
mandatory = 8 text fields {A,B,E,G,H,AA,AB,AD} + 15 numeric fields {J..X}   # 23
completeness = count_nonblank(text fields) + count_numeric(J..X)) / 23
status = "blocker" if Y == "نعم"
       else "complete" if completeness >= 1
       else "missing " + round(21 - 21*completeness)   # BUG: 21 vs 23
```
**Outputs:** AE → `03B!AF` (confidence factor 1) and `03B!BD`; AF → `_Dashboard_Data!B3`.

### E2. Committee selection scoring (`03_Selection_Scoring` + `22_Masters!A7:D14`)

**Inputs:** A (opportunity ID, entered once per 8-row bundle), B (initiative ID), G score (whole 0..5), I evidence, J assessor, K date, L committee decision (`DecisionList`), M notes.
**Criteria (`SEL_*`):** SEL-01 حجم الأثر على المتعاملين 20; SEL-02 قابلية إلغاء الإجراءات 15; SEL-03 قابلية خفض زمن الإنجاز 15; SEL-04 تبسيط المتطلبات 10; SEL-05 جاهزية البيانات 10; SEL-06 قابلية التطبيق Agentic 15; SEL-07 جاهزية التكامل 10; SEL-08 الاستدامة 5. The sum is 100, checked in `22_Masters!C15:D15`.

**Verbatim**
- `C6`: `=INDEX(SEL_Codes,MOD(ROW()-6,8)+1)` (likewise D = `SEL_Names`, F = `SEL_Weights`)
- `H6`: `=IF($G6="","",$G6*$F6/5)`
- `N7` (rows 7–505): `=IF($A7<>"",$A7,IF(MOD(ROW()-6,8)=0,"",N6))`
- `P6`: `=IF($N6="","",IF(COUNTIFS($N$6:$N$805,$N6,$G$6:$G$805,">=0")=8,"حزمة مكتملة — 8 معايير","حزمة ناقصة: "&TEXT(8-COUNTIFS($N$6:$N$805,$N6,$G$6:$G$805,">=0"),"0")&" معايير غير مقيّمة"))`

**Pseudo-code:** `committee_score(opp) = Σ_i score_i × weight_i / 5`, which ranges 0..100.
**Outputs:** `03B!N` (SUMIFS of H), `03B!O` (count scored), `03B!AH` (evidence share).
**Defect:** the carry-forward formula in `N7`/`O7` only exists on rows 7–505. Rows 506–805 hold `=IF($A506="","",$A506)`, so bundles 63–100 lose their opportunity ID on rows 2–8 of the bundle (§6.2-D1).

### E3. Priority / value engine (`03B_Priority_Engine`) — the core

#### E3.1 Five value axes (0–5)

Banding uses `LOOKUP(x, BND_<axis>, BND_Scores)` over `01B_Settings_Engine!B71:G79`. LOOKUP returns the score of the largest threshold ≤ x.

- `D6` customer impact. Verbatim, abridged only by sheet-prefix repetition:
  `=IF($A6="","",IF(COUNT(02!J6,02!K6,02!R6)=0,0,(IF(ISNUMBER(02!J6),IFERROR(LOOKUP(02!J6,BND_Volume,BND_Scores),0),0)+IF(ISNUMBER(02!K6),IFERROR(LOOKUP(02!K6,BND_Users,BND_Scores),0),0)+IF(ISNUMBER(02!R6),02!R6,0))/COUNT(02!J6,02!K6,02!R6)))`
  (In the file, `02!` is the unquoted prefix `02_Opportunity_Intake!`; see §6.2-D10.)
- `E6` operational burden = mean of the available banded values among L (time), N (steps), O (approvals), P (docs), Q (touch) and M (cost).
- `F6 = 02!S` (strategic), `G6 = 02!T` (zeroability), `H6 = (02!U + 02!V)/2` (automation + AI).

```
D = mean(available{ band(volume), band(users), suffering })
E = mean(available{ band(time), band(steps), band(approvals), band(docs), band(touch), band(cost) })
F = strategic ; G = zeroability ; H = (automation + ai)/2
```

#### E3.2 Value score (0–100) and data score
- `I6`: `=IF($A6="","",IF(W_Total=0,"",($D6*W_Customer+$E6*W_Burden+$F6*W_Strategic+$G6*W_ZB+$H6*W_AI)/W_Total*20))`. The default weights are 25/20/20/20/15.
- `M6`: `=IF($A6="","",IF($S6="نعم",0,IF(NOT(ISNUMBER($I6)),"",ROUND($I6,1))))`

**Worked example (my own, not from the workbook):** volume 3,000 → 3; users 20,000 → 3; suffering 4 → D = 3.33. Time 7 d → 3; steps 8 → 3; approvals 3 → 3; docs 4 → 2; touch 2 → 2; cost 600k → 3, so E = 2.67. F = 3, G = 4, H = 3.5. Then I = (3.33·25 + 2.67·20 + 3·20 + 4·20 + 3.5·15)/100·20 = **65.8**.

#### E3.3 Readiness (0–5)
- `J6 = 02!X` (feasibility).
- `K6`: `=IF($A6="","",IF(COUNTIFS(09B_Data_Readiness!$A$6:$A$505,$A6)>0,AVERAGEIFS(09B_Data_Readiness!$N$6:$N$505,09B_Data_Readiness!$A$6:$A$505,$A6),IFERROR(02_Opportunity_Intake!W6,0)))`. This uses the Module 7 assessment when one exists and otherwise the self-declared value.
- `L6 = ROUND(AVERAGE(J6,K6),2)`.
- `BL6` effective readiness: `=IF($A6="","",IF(NOT(ISNUMBER($L6)),"",IF(ISNUMBER($BJ6),MIN($L6,$BJ6),$L6)))`. This is the minimum of opportunity readiness and the linked procedure's readiness from `46!I`.

#### E3.4 Committee blend and gap governance
- `N6` committee score = `ROUND(SUMIFS(03!H, 03!N, A6),1)`; `O6` = number of criteria scored.
- `T6` gap: `=IF(OR($A6="",$N6="",NOT(ISNUMBER($M6))),"",ROUND(ABS($M6-$N6),1))`
- `BE6`: `=IF($A6="","",IF($N6="","—",IF(NOT(ISNUMBER($T6)),"—",IF($T6>G_MaxCommitteeDelta,"مرفوض — يتجاوز الحد الأقصى",IF($T6>M_GapAlert,IF(AND($BM6<>"",$BN6<>"",$BO6<>""),"مبرَّر ومعتمد","يلزم مبرر موثّق"),"ضمن الحد الحر")))))`
- `P6` final composite: `=IF($A6="","",IF(NOT(ISNUMBER($M6)),"",IF(OR($N6="",$BE6="مرفوض — يتجاوز الحد الأقصى"),$M6,IF(M_Total=0,"",ROUND(($M6*M_Data+$N6*M_Committee)/M_Total,1)))))`
- `U6` alert text: uses `G_MaxDelta` (15) as the reject limit and `M_GapAlert` (10) as the justification limit.

```
gap = |M - N|
gap_status = rejected if gap > 15 (G_MaxCommitteeDelta)
           | needs_justification if gap > 10 (M_GapAlert) and not (BM, BN, BO all filled)
           | justified | free
P = M                          if no committee score or gap rejected
  = (M*60 + N*40)/100          otherwise
```

#### E3.5 Governance-controlled override
- Inputs: X proposed score (decimal 0..100), Y justification, Z approver role (`RoleList`), AA approver name, AB date.
- `AC6`: `=IF($A6="","",IF($X6="","لا يوجد تجاوز",_xlfn.IFS(G_AllowOverride<>"نعم","مرفوض — التجاوز معطّل في الإعدادات",AND(G_NeedReason="نعم",OR($Y6="",$AA6="")),"مرفوض — مبرر أو معتمد ناقص",$Z6="","مرفوض — دور المعتمد غير محدد",ISERROR(SEARCH($Z6,G_Roles)),"مرفوض — دور غير مصرح له بالتجاوز",NOT(ISNUMBER($P6)),"مرفوض — لا توجد درجة محسوبة للمقارنة",ABS($X6-$P6)>G_MaxDelta,"مرفوض — الفارق "&TEXT(ABS($X6-$P6),"0")&" يتجاوز الحد "&TEXT(G_MaxDelta,"0"),TRUE(),"نافذ — معتمد من "&$AA6)))`
- `AD6` effective score: `=IF($A6="","",IF(LEFT($AC6,4)="نافذ",$X6,$P6))`
- Role check is a substring `SEARCH($Z6, "Admin, Executive")`.

#### E3.6 Recommendation confidence (0–1)

| Factor | Cell | Formula | Weight |
|---|---|---|---|
| Data completeness | AF6 | `=IFERROR(02!AE6,0)` | `CONF_Data` 30 |
| Committee completeness | AG6 | `=MIN(1,$O6/8)` | `CONF_Eval` 20 |
| Evidence backing | AH6 | `=IFERROR(COUNTIFS(03!N,$A6,03!I,"<>")/8,0)` | `CONF_Evid` 20 |
| Data-readiness confirmation | AI6 | `=IF(COUNTIFS(09B!A,$A6)>0,MIN(1,$K6/5),MIN(1,$K6/5)*0.6)` | `CONF_Ready` 15 |
| Judgement alignment | AJ6 | `=IF($N6="",0.5,IF(G_MaxDelta=0,0.5,MAX(0,1-MIN(1,$T6/G_MaxDelta))))` | `CONF_Align` 15 |

- `AK6`: `=IF($A6="","",IF(CONF_Total=0,"",ROUND(($AF6*CONF_Data+$AG6*CONF_Eval+$AH6*CONF_Evid+$AI6*CONF_Ready+$AJ6*CONF_Align)/CONF_Total,3)))`
- `AL6` class: high if AK ≥ 0.75, medium if AK ≥ 0.5, otherwise low. The class is **capped at medium** ("مقيّدة بتنبيه حوكمة") when `T > M_GapAlert` or a blocker exists.
- `AM`, `AN`, `AO`: strongest factor, weakest factor and a remediation sentence, using labels from `AF4:AJ4`.
- Magic numbers: 0.6 is the self-declared readiness discount and 0.5 is the neutral alignment when no committee score exists.

#### E3.7 Recommendation gate (the six conditions)
- `BD6` data status: `=IF(COUNT(02!J6,L6,M6,N6,O6,P6)<G_MinQuant,"بلا أرقام كمية",IF(NOT(ISNUMBER($AF6)),"بلا أرقام كمية",IF($AF6>=G_MinComplete,"مكتملة","ناقصة جزئياً")))`. `G_MinQuant` = 3 of the 6 quantitative fields and `G_MinComplete` = 0.8.
- `R6` (automatic, on P) and `AE6` (effective, on AD). These are identical except for P/AD:
  `=IF($A6="","",IF($S6="نعم","استبعاد — مانع حاكم",IF(NOT(ISNUMBER($AD6)),"بيانات ناقصة",IF($BD6="بلا أرقام كمية","غير مقيسة — يلزم القياس قبل التقييم",IF(AND($AD6>=T_Start,$BL6>=G_MinReady,$BD6="مكتملة",$N6<>"",ISNUMBER($AK6),$AK6>=G_MinConfidence,02_Opportunity_Intake!$AA6<>""),"ابدأ فوراً",_xlfn.IFS($AD6>=T_Analyze,"تحليل إضافي",$AD6>=T_Monitor,"مراقبة",TRUE(),"استبعاد"))))))`

```
if blocker:                       "استبعاد — مانع حاكم"
elif score missing:               "بيانات ناقصة"
elif data_status == no_numbers:   "غير مقيسة — يلزم القياس قبل التقييم"
elif score>=75 and eff_ready>=4 and data_status=="مكتملة" and committee_scored
     and confidence>=0.5 and owner(02!AA) present:  "ابدأ فوراً"
elif score>=60: "تحليل إضافي"
elif score>=40: "مراقبة"
else:           "استبعاد"
```
- `BF6` restates the same six conditions to produce an auditable reason string. That makes three copies of the gate (R, AE, BF); see §6.4.
- `BG6` category rank: blocker 0, start 5, analyze 4, monitor 3, not-measured 2, everything else 1.
- `AQ6` unique sort key: `=IF($A6="","",IF(NOT(ISNUMBER($AD6)),"",$BG6*10000+$AD6*10+$L6+(506-ROW())/100000))`
- `Q6` rank: `=IF($A6="","",IF(NOT(ISNUMBER($AQ6)),"",SUMPRODUCT(ISNUMBER($AQ$6:$AQ$505)*($AQ$6:$AQ$505>$AQ6))+1))`
  This is a lexicographic ordering by recommendation class, then effective score, then readiness, then entry order (earlier rows win ties).

#### E3.8 Procedure linkage
- `BH6` linked procedure. Priority order: (1) the procedure of an *approved* signal in `49` whose K = this opportunity; (2) the first procedure of the service in `45` that has ≥1 waste indicator (`45!L>=1`); (3) the first procedure of the service in `45`.
- `BI`, `BJ`, `BK` are lookups of the procedure name (`44!B`), readiness (`46!I`) and treatment (`50!G`).
- `BP6` service-versus-procedure measurement check: `ABS(SUMIFS(45!I, 45!A, 02!D) − 02!N)/MAX(1, 02!N) > SVC_MaxGap(0.2)` → «تعارض…». Otherwise «متطابق ضمن السماح».
- `BR6` = count of approved signals linked to the opportunity.

#### E3.9 Zeroing decision package and executive gate
- Inputs: AS legal/policy requirement (text), AT decision owner (text), AU/AV pre/post risk (Low…Critical), AX evidence status (5 bilingual values), AY decision («إلغاء / Abolish,دمج / Consolidate,أتمتة / Automate,استرجاع بيانات / Reuse data,نقل مسؤولية / Shift ownership,مساعد بشري / Human-assisted,إيقاف / Stop,تأجيل / Defer»), AZ stop criterion, BC decision ID (list from `52_Decision_Trace!A6:A505`).
- `AR6` intervention type = `BK & " — من محرك العلاج (المصدر النافذ)"`, or a "no treatment" message.
- `AW6` required evidence, keyed by keyword in AR: إزالة → "قرار الإزالة + الوضع قبل/بعد + موافقة المالك النظامي"; دمج, تبسيط, إعادة استخدام, وكيل, أتمتة and a default each have their own evidence text.
- `BA6`: `=IF($A6="","",IF(OR($AS6="",$AT6="",$AU6="",$AV6="",$AW6="",$AX6<>"مكتمل / Complete",$AY6="",$AZ6=""),"محجوب — استكمل المتطلب/المالك/الخطر/الدليل/القرار/الإيقاف",IF(OR($S6="نعم",$AC6<>""),"مراجعة تنفيذية مشروطة — لا إطلاق تلقائي","جاهز للاعتماد التنفيذي")))`
  **Defect:** `AC6` is never blank for a populated row (it returns «لا يوجد تجاوز»). The branch «جاهز للاعتماد التنفيذي» is therefore unreachable, and `BB6` can never emit a "decision package ready" result (§6.2-D2).
- `BQ6` aggregate status: blocked by the gate, else «ابدأ فوراً — بتحفظ: تعارض قياس» when the measurement check fails, else AE.

#### E3.10 Public-value / burden lenses and portfolio track (KPI-heavy; this is the "Standard Cost Model")
- `BX6` customer minutes per transaction = `N×CV_MinPerStep(15) + Q×CV_MinPerVisit(45) + P×CV_MinPerDoc(20)`.
- `BY6` annual administrative burden on customers = `ROUND(J × (BX/60) × CV_CitizenHour(60), 0)` (currency).
- `BZ6` government burden = `02!M` (annual operating cost).
- Percentile ranks inside the portfolio: `CA` (users), `CB` (BX), `BS` (BY), `BT` (BZ), each as `COUNTIFS(range,"<="&x)/COUNT(range)*100`.
- `CC6` customer-burden lens = `(BS×CV_W_Aggregate(50) + CB×CV_W_Individual(50)) / 100`.
- `BU6` social lens. Verbatim core:
  `ROUND((N($CA6)*SV_W_Breadth+100*_xlfn.IFS(AL="مرتفعة",1,AL="متوسطة",0.6,AL="منخفضة",0.3,TRUE(),0)*SV_W_Priority+100*IF(AM="إلزامية نظاماً",1,IF(AM="اختيارية",0.4,0))*SV_W_Mandatory+100*_xlfn.IFS(AN="لا",1,AN="نعم",0.3,TRUE(),0)*SV_W_Access+100*_xlfn.IFS(AO="يمنع حقاً أو دخلاً",1,AO="يؤخر خدمة أساسية",0.6,AO="إزعاج محدود",0.3,TRUE(),0)*SV_W_Delay)/MAX(1,<weights of answered factors>),1)`
  The weights are Breadth 25, Priority 25, Mandatory 15, Access 20, Delay 15. Unanswered factors drop out of the denominator. The value maps (1/0.6/0.3, 1/0.4, 1/0.3) are magic numbers.
- `BV6` public value = `(CC×PV_W_Customer(40) + BT×PV_W_Gov(35) + BU×PV_W_Social(25)) / Σ weights of available lenses`.
- `BW6` portfolio track:
```
if blocker:                         "خارج المحفظة — مانع حاكم"
elif not measured:                  "خارج المحفظة — غير مقيسة"
elif AD>=T_Start and volume>=PF_MinVolume(5000) and approved_signals>=PF_MinSignals(2)
     and eff_ready>=G_MinReady:     "تصفير استراتيجي"
elif eff_ready>=4 and proc_ready(BJ)>=4 and treatment in {إزالة,دمج,تبسيط,إعادة استخدام}:
                                    "تصفير سريع"
elif AD>=T_Start and eff_ready<4:   "تهيئة للتصفير"
elif public_value>=PF_MinPublicValue(50) and AD>=T_Monitor: "تهيئة للتصفير"
else:                               "خارج المحفظة — مراقبة أو استبعاد"
```
**Outputs of E3:** AD/AE → `04!AA`/`04!I`; AE, AK, AL, AQ, AC, U, BW, BV, BU, BY → `_Dashboard_Data`; BE → `42!F7`; AP/V/W → `25_Executive_Report`.

### E4. Procedure diagnostic / waste-pattern engine (`44_Procedure_Registry` + `48_Pattern_Library`)

**Inputs** (rows 6..305): A ID, B name, C type (`ProcTypeList` 8), D owner entity, E owner, F maturity (`MaturityList`, «0 — يدوي بالكامل» … «6 — أُلغي أو دُمج»), I volume, J steps, K documents, L documents available in government registries, M approvals, N real decision points, O touchpoints, P entities involved, Q waiting days, R processing effort (min/txn), S exception rate (0..1), T re-entry count, AZ analyst-confirmed step pattern (`StepPatternList`), BJ human-act constraint (`HumanActList`), BK constraint reference text.

**Derived:**
- `G6` maturity number = `VALUE(LEFT(F6,1))`.
- `H6` linked services = `COUNTIF(45!C, A6)`.
- `U6` = descriptive completeness `COUNTA(A:F)/6`.
- `V6` = quantitative completeness `COUNT(I,J,K,M,O,Q,R)/7`.
- `W6` processing share: `=IF(OR($A6="",NOT(ISNUMBER($Q6)),NOT(ISNUMBER($R6)),$Q6=0),"",ROUND($R6/($Q6*480),4))`. Here 480 = 8 h × 60 is a magic number.

**Measured waste patterns (X–AE).** Each returns a label or «—».

| Pattern | Cell | Rule (verbatim condition) | Threshold |
|---|---|---|---|
| WP-01 مستند حكومي | X6 | `AND(ISNUMBER($L6),$L6>=PAT_T1)` | 1 |
| WP-02 موافقة بلا قرار | Y6 | `$M6-$N6>=PAT_T2` | 1 |
| WP-03 فجوة انتظار | Z6 | `$W6<PAT_T3`, else `NOT(ISNUMBER($R6)) AND N($Q6)>=PAT_T3B` | 0.2 / 5 days |
| WP-04 نقاط تواصل | AA6 | `$O6>=PAT_T4` | 2 |
| WP-05 أتمتة غير مستغلة | AB6 | `46_Execution_Readiness!$C6>=PAT_T5 AND $G6<=3` | 4 |
| WP-06 استثناء متضخم | AC6 | `$S6>PAT_T6` | 0.15 |
| WP-07 إعادة إدخال | AD6 | `$T6>=PAT_T7` | 1 |
| WP-08 تشتت الجهات | AE6 | `$P6>=PAT_T8` | 3 |

**Step-description patterns (BA–BI).**
- `BA6` suggested pattern from the keyword dictionary (first match top-down): `=IF($A6="","",IFERROR(INDEX(STEP_KW_LABEL,MATCH(1,INDEX((STEP_KW<>"")*ISNUMBER(SEARCH(STEP_KW,$B6)),0),0)),"لا نمط مقترح"))`
- `BB6` effective pattern = the analyst value in AZ if present («بلا نمط هدر» becomes «لا نمط»), otherwise BA.
- `BD`…`BI` (WP-09…WP-14) fire when `LEFT(BB,5)` equals the code and the count of procedures in the same service carrying that code is ≥ `PAT_T9..T14`. When no service is linked the count is 1. Verbatim `BE6` (WP-10, threshold 2 per service): `=IF($A6="","",IF(LEFT($BB6,5)<>"WP-10","—",IF(IF($BC6="",1,COUNTIFS($BC$6:$BC$305,$BC6,$BB$6:$BB$305,"WP-10*"))>=PAT_T10,"تدقيق متكرر"&" ("&TEXT(…)&" في الخدمة)"&IF($AZ6=""," — مقترح من الوصف"," — مؤكد من المحلل"),"—")))`

**Roll-ups**
- `AF6` indicator count: `=IF($A6="","",COUNTIF($X6:$AE6,"<>—")-COUNTBLANK($X6:$AE6)+COUNTIF($BD6:$BI6,"<>—")-COUNTBLANK($BD6:$BI6))`
- `AG6` = first fired indicator in column order.
- `AH6` procedural complexity: `=IF($A6="","",ROUND(MIN(100,$AF6/8*100),0))`. The divisor is still 8 although there are 14 patterns (§6.2-D6).
- `AI`, `AJ`, `AK`, `AL` mirror `46!I`, `47!K`, `50!G`, `51!J` (row-aligned).
- `AM6` sensitive-data detector on B: «@» → email; ≥7 digits → possible ID or phone. The same detector appears in `49!M`, `50!O`, `51!P`, `52!M`.
- Burden and value: `AT` (customer minutes, same formula as `03B!BX`), `AU` (annual burden), percentiles `AN` (AU), `AO` (R), `AV` (AF), `AW` (I), `AX` (AT); `AY` customer lens = 50/50 of AN and AX; `AP` procedure public value = `(AY×40 + AO×35)/Σ available`. There is no social lens at procedure level.
- `AR6` procedure precedence: `ROUND((AV×PP_W_Waste(30)+AW×PP_W_Volume(25)+MIN(100,AH)×PP_W_Complexity(20)+AP×PP_W_Value(25))/Σ available weights,1)`, computed only when ≥2 components exist. `AS6 = RANK(AR, AR6:AR305, 0)`.
- `AQ6` procedure portfolio track:
```
if maturity==6:                         "خارج المحفظة — أُلغي"
elif signals>=2 and volume>=5000 and readiness>=4: "تصفير استراتيجي"
elif readiness>=4 and signals>=1 and (complexity<35 or blank)
     and treatment in {إزالة,دمج,تبسيط,إعادة استخدام البيانات}: "تصفير سريع"
elif readiness<4 and (signals>=2 or public_value>=50): "تهيئة للتصفير"
else:                                   "خارج المحفظة — مراقبة"
```
- `BL6` effective human-act constraint: `=IF($A6="","",IF(OR($BJ6="",$BJ6="لا قيد"),"—",IF(LEN(TRIM($BK6))<HC_MinRef,"غير نافذ: أضف مرجع القيد ودليله",$BJ6)))`. A reference shorter than 15 characters makes the constraint ineffective.

**Keyword dictionary** (`48_Pattern_Library!A24:C83`, 53 phrases populated, 7 blank slots). WP-11 has 7 phrases (بنتيجة, إبلاغ, إشعار, إرسال رابط…), WP-09 has 8 (إحالة, تحويل الطلب, رفع المعاملة, مخاطبة…), WP-12 has 11 (زيارة, الحضور, مراجعة البنك, دفع نقدي, إيداع, تسليم الأصل…), WP-10 has 8 (تدقيق, مطابقة, التحقق من…), WP-13 has 13 (تجهيز المستندات, إرفاق, تصديق, طباعة, صورة من…) and WP-14 has 6 (تأكيد البيانات, الدخول على…). The first match wins, so dictionary order is significant: «الانتظار» (WP-12) precedes WP-10, and «رفع الطلب» is ambiguous between upload and escalation.

**Outputs:** AF and pattern columns → `49!F`, `50!G/H`, `45!L`; AQ, AR → `_Dashboard_Data!B65:B68`.

### E5. Execution readiness engine (`46_Execution_Readiness`)
- Inputs C–H (whole 0..5): data, integration, systems, organisational, approvals, change management readiness.
- `I6 = ROUND(AVERAGE(C:H),2)` when at least one dimension exists. `J6 = COUNTIF(C:H,">=4")`. `K6` = weakest dimension label.
- `L6`: `=IF(OR($A6="",COUNT($C6:$H6)=0),"",IF(COUNT($C6:$H6)<EX_MinDims,"تقييم ناقص: "&TEXT(COUNT($C6:$H6),"0")&" من 6 أبعاد — استكمل قبل الحكم بالكفاية",IF($I6>=EX_MinReady,"الجاهزية كافية للتنفيذ — لا إجراء مطلوب","ارفع "&$K6&" من "&TEXT(MIN($C6:$H6),"0")&" إلى "&TEXT(EX_MinReady,"0")&" على الأقل — وهو البُعد الحاكم")))`
- **Note:** `EX_MinDims` (4) gates only this message. `I6` is still consumed downstream (by 44 AI, 50 E, 03B BJ and BL, and AQ) even when only one dimension has been scored.

### E6. Digital complexity engine (`47_Digital_Complexity`)
- Inputs: C digitised? (`YesNoList2` نعم/لا/غير محدد), D screens, E fields, F back-office approvals, G manual interventions, H re-requests of available data, I systems used, J internal waiting minutes (all whole 0..10,000).
- `K6`: `=IF(OR($A6="",$C6<>"نعم"),"",ROUND(MIN(100,MIN(20,$D6*4)+MIN(20,$E6/2)+MIN(20,$F6*7)+MIN(15,$G6*5)+MIN(15,$H6*7)+MIN(10,($I6-1)*5)),0))`

```
score = min(20, 4·screens) + min(20, fields/2) + min(20, 7·backApprovals)
      + min(15, 5·manualInterventions) + min(15, 7·dataReRequests) + min(10, 5·(systems−1))
      capped at 100.   J (internal waiting) is NOT used.
```
- `L6` verdict: not digitised → «غير مرقمن — القضية ليست رقمية»; K ≥ `DC_High` (60) → «رقمي ومعقّد — التعقيد انتقل خلف الشاشة»; ≥ `DC_Mid` (35) → «رقمي ومتوسط التعقيد»; otherwise «رقمي ومبسّط».
- `M6` remedy: K < 35 (hard-coded literal) → none; else F ≥ 2 → remove back-office approvals; H ≥ 2 → registry linkage; I ≥ 2 → unify systems; otherwise reduce screens and fields.
- **Defect:** with C = «نعم» and D–I blank, `(I−1)*5 = −5` gives K = −5. The verdict becomes «رقمي ومبسّط», and «بيانات التعقيد ناقصة» is unreachable (§6.2-D5).
- Output: K → `50!F` (simplification trigger), `44!AJ` → `44!AQ` quick-track condition.

### E7. Treatment (processing) engine (`50_Treatment_Engine`)
- Mirrors: A, B ← 44; C ← `44!G` maturity; D ← `44!AF`; E ← `46!I`; F ← `47!K`.
- `G6` proposed treatment. Verbatim:
  `=IF($A6="","",IF($C6=6,"لا علاج — الإجراء لم يعد قائماً",IF(OR('44_Procedure_Registry'!$Y6<>"—",'44_Procedure_Registry'!$BD6<>"—",'44_Procedure_Registry'!$BF6<>"—",'44_Procedure_Registry'!$BG6<>"—"),"إزالة",IF('44_Procedure_Registry'!$BE6<>"—","دمج",IF(OR(AND(ISNUMBER($F6),$F6>=TR_SimplifyComplexity),'44_Procedure_Registry'!$BI6<>"—"),"تبسيط",IF(OR('44_Procedure_Registry'!$X6<>"—",'44_Procedure_Registry'!$AD6<>"—",'44_Procedure_Registry'!$BH6<>"—",'44_Procedure_Registry'!$AE6<>"—"),"إعادة استخدام البيانات",IF('44_Procedure_Registry'!$AA6<>"—","دمج",IF(ISNUMBER(MATCH('44_Procedure_Registry'!$BL6,HumanActTypes,0)),"تحليل إضافي",IF(AND(ISNUMBER($E6),$E6>=TR_AutoReady,ISNUMBER($C6),$C6<=TR_AutoMaturity),"أتمتة",IF('51_Agentic_Candidacy'!$J6="مرشح","وكيل ذكي","تحليل إضافي"))))))))))`

```
if maturity == 6:                                   none (abolished)
elif WP-02 or WP-09 or WP-11 or WP-12 fired:         إزالة   (remove)
elif WP-10 fired:                                   دمج     (merge)
elif complexity >= 60 or WP-14 fired:               تبسيط   (simplify)
elif WP-01 or WP-07 or WP-13 or WP-08 fired:        إعادة استخدام البيانات (reuse data)
elif WP-04 fired:                                   دمج
elif effective human-act constraint:                تحليل إضافي   (blocks automation/agent only)
elif readiness >= 4 and maturity <= 4:              أتمتة   (automate)
elif agent candidacy == "مرشح" (all 6 conditions):   وكيل ذكي (smart agent)
else:                                               تحليل إضافي
```
- WP-03 (waiting gap), WP-05 (unused automation) and WP-06 (exception inflation) **never select a treatment directly**. They only count toward AF.
- `H6` reason text quotes the triggering indicator. When a human-act constraint coexists with remove/merge/simplify/reuse it appends «القيد البشري المسجّل لا يمنع هذا العلاج».
- `I6` precondition text per treatment, for example reuse → «اتفاقية مشاركة بيانات + جاهزية تكامل ≥ 4».
- Human decision: J approved treatment (`TreatmentList`), K justification, L approver, M date. `N6` → «لم يُعتمد بعد» / «معتمد مطابق للمقترح» / «مخالف للمقترح بلا مبرر — غير نافذ» / «مخالف بمبرر موثّق».
- **Note:** `03B!BK` and `44!AK` read the *proposed* G, not the human-approved J. Treatment approval therefore has no downstream effect.

### E8. Smart-agent nomination engine (`51_Agentic_Candidacy`)
- Conditions:
  - C high volume = `44!I >= AG_MinVolume (5000)` → نعم/لا/غير محدد (computed).
  - D repetitive fixed pattern (input `YesNoList2`).
  - E clear, non-discretionary rules (input).
  - F structured data = `46!C >= 4` (computed; the 4 is a magic number).
  - G acceptable risk (input).
  - H reversibility (`ReversibleList`: قابل للرجوع / جزئياً / غير قابل / غير محدد).
- `I6 = COUNTIF(C:G,"نعم") + IF(H="قابل للرجوع",1,0)`, which ranges 0..6.
- `J6`: `=IF($A6="","",IF(44_Procedure_Registry!$G6=6,"غير منطبق — الإجراء أُلغي",IF(ISNUMBER(MATCH('44_Procedure_Registry'!$BL6,HumanActTypes,0)),"غير مرشح — فعل بشري: "&'44_Procedure_Registry'!$BL6,IF($I6<4,"غير مرشح",IF($H6="غير قابل للرجوع","مرشح مشروط — قرار غير قابل للرجوع",IF($I6=6,"مرشح","مرشح مشروط"))))))`

```
abolished → n/a ; human-act constraint → not nominated
met < 4 → not nominated ; irreversible → conditional ; met == 6 → nominated ; else conditional
```
- Agent spec inputs: K goal, L permissions, M decision limits, N human escalation point. `O6` governance requirement: incomplete if any of K–N is blank. When the decision is irreversible a prior human approval per decision is required; otherwise an audit log plus human approval of critical outputs.
- Outputs: `J` → `50!G` (only the exact value «مرشح» yields «وكيل ذكي»), `44!AL`, `قسم 3`, `25_Executive_Report`.

### E9. Waste-signal verification engine (`49_Pattern_Signals`)
- Inputs: A signal ID, B procedure ID, D pattern code (`PatternCodeList`), G verification state (`VerifyStateList` محتمل/معتمد/مرفوض), H rejection reason, I verifier, J date, K resulting opportunity ID.
- `F6` computed evidence is a 2-D INDEX into `44!X:AE` (pattern positions 1–8) or `44!BD:BI` (positions 9–14).
- `L6`: «المؤشر غير منطبق» if F = «—»; approved + K blank → «معتمد — يلزم تسجيل الفرصة الناتجة»; approved + K → «معتمد ومربوط بفرصة»; rejected without a reason → «غير مقبول للتدقيق»; otherwise pending.
- Output: approved signals with K → `03B!BH` (procedure link) and `03B!BR` → portfolio track (`PF_MinSignals`).

### E10. Zeroing / agentic maturity engine (`05_ZB_AI_Matrix` → `Services-Scorecards Mapping` → `05B_ZB_Scorecard`)
- 17 criteria, `ZB_*` = `05!A6:K22`. Each criterion has a dimension, question, evidence, weight, gate (حرج / مُسجّل بالنقاط) and target 0–5.
- Radar inputs per 17-row bundle: A opp ID, B initiative ID (first row), L maturity 0..5, N readiness (`ReadinessList`), O gap action, P owner, Q due date, R evidence link, S updated.
- `M6` weighted points: `=IF($L6="","",$L6*$J6/500)`. The sum over 17 rows lies in 0..1 (0..100%).
- `U6` gap = `MAX(0, T−L)`; `W6` weighted gap = `U×J`.
- `V6` critical gate: `=IF($Z6="","",IF($K6<>"حرج","—",IF($L6="","لم تُقيَّم بعد",IF($L6<T_CriticalGate,"غير مجتاز — الدرجة دون الحد",IF($N6<>"مكتمل","غير مجتاز — حالة الجاهزية غير مكتملة",IF(LEN($R6)<EV_MinLen,"غير مجتاز — دليل ناقص","مجتاز"))))))`. A critical criterion passes only with score ≥ 4, status «مكتمل» and an evidence link of ≥ 8 characters.
- `X6` priority: weighted gap 0 → none; critical with gap > 0 → «أولوية قصوى»; W ≥ 30 → high; W ≥ 12 → medium; otherwise low (30 and 12 are magic numbers).
- `05B` per initiative (rows 6–60 and 71–105): `C:G` current average maturity per dimension, `H:L` target average; `M` = SUMIFS(M) is the current zeroing score; `N` = `SUMPRODUCT((Y=id)*T*J)/500` is the target; `O = (N−M)×100` is the transformation potential in percentage points; `P` counts failing critical criteria; `Q` «محجوبة»/«مجتازة»; `R`, `S` give the largest weighted-gap criterion; `T` completeness (requires 17 rows and no blank L).
- Outputs: `04!Q` (= SUMIFS of M by initiative), `04!AB` alerts, `_Dashboard_Data!B27` (`DB_CritFail`), `قسم 2`.

### E11. Journey transformation engine (`07_Journey_AsIs_ToBe` → `07B_Journey_Impact`)
- Step inputs: A initiative, B service, C agentic stage (`AgenticStageList`, 8 stages), D order, E current customer action, F future assistant action, G system, H data, I approval point (free text compared to «نعم»), J output, K/L current/target minutes, M design status, P future step class (`StepClassList`), Q/R current/future actor (`ActorList`).
- 07B per initiative:
  - C = steps with E non-blank; D–H = counts by class; `I = E+F+G+H` (future steps; «ملغاة» excluded); `J = (C−I)/C`.
  - K, L = Σ minutes; `M = (K−L)/K`.
  - N, O = steps where the actor = «المتعامل» now and in future; `P = (N−O)/N`.
  - Q = approval points now; `R6` = `COUNTIFS(I="نعم", P<>"ملغاة") − COUNTIFS(I="نعم", P="مؤتمتة بالكامل")`; `S = (Q−R)/Q`.
  - `T6 = AVERAGE(J, M, P, S)` (blanks ignored) is the overall transformation index.
  - `U6` = design completeness (any blank P makes the ratios provisional).
- Output: `07B!I` → `17B!U` consistency check; T → the cockpit (`لوحة القيادة!J18`).

### E12. Impact engine (`17B_Impact_Engine`)
- Before values D–H, the volume V and the operating cost BB are pulled from `02` through `04!U`. After values I–M, the effort W/X (staff min/txn), the customer effort AF/AG, satisfaction AJ/AK, complaints AM/AN, AI metrics AP–AS, source AU, method AV, period AW, verifier AX and verification state AY (`VerifyList`) are inputs.
- Reductions O–S = `(before−after)/before`, with before = 0 giving 0.
- `T6` operational zeroing index = mean of the reductions whose before value is > 0.
- `U6` consistency with the journey map. It compares J to `07B!I`, but looks it up in the truncated range `07B!A6:A60` (§6.2-D3).
- Financial chain:
```
Y  staff_hours_saved = max(0, W−X)/60 × volume
Z  = Y × C_HourCost
AA = max(0, H−M) × volume × C_VisitCost
AB = max(0, G−L) × volume × C_DocCost
AC = volume × C_AICost
AD net_saving = Z + AA + AB − AC
AE FTE = Y / (C_HoursDay × C_DaysYear)       # 8 × 240
AH customer_hours_saved = max(0, AF−AG)/60 × volume
```
- `BC6` plausibility: `=IF($A6="","",IF(AND(ISNUMBER($AD6),ISNUMBER($BB6),$BB6>0,$AD6>$BB6),"الوفر يتجاوز التكلفة التشغيلية — يلزم مراجعة الافتراضات",IF(AND(ISNUMBER($AD6),ISNUMBER($AA6),$AD6>0,$AA6/MAX($AD6,1)>0.5),"بند واحد يتجاوز نصف الوفر — يلزم إسناده","سليم")))`. It checks only AA (visits) for concentration, 0.5 is a magic number, and `IMP_MaxVerify` (1.5) is not used.
- `AI6` financial approval status:
```
C_HourCost==0 → "غير معتمد — لم تُدخل تكلفة ساعة العمل"   # default B33 = 0 ⇒ always this
W or X blank → not approved ; AU or AV blank → not approved
U starts "تعارض" → under verification ; BC != "سليم" → under verification
AY == "معتمد" → "معتمد — قابل للعرض القيادي" else "قيد التحقق — لا يُعرض قيادياً"
```
- Annual societal outputs: BD visits avoided, BE documents no longer required, BF fewer steps, BG waiting days saved (all `max(0,before−after)×volume`).
- `BH6` customer hours = standard minutes (steps×15 + visits×45 + docs×20)/60, capped at `(D−I)×24` hours when lead times exist, × volume. `BI = BH × CV_CitizenHour`.
- `AT6` AI performance = mean(AP, AQ, AS, 1−AR) over available values. `AL` = satisfaction delta. `AO` = complaint reduction.
- Outputs: `04!X` (AD only when approved), `04!Y` (T), `_Dashboard_Data!B20:B26, B73:B78`.

### E13. Launch gate / initiative control engine (`15_Testing_Readiness` + `04_Initiative_Master`)
- 15 is a 22-row bundle per initiative from `RD_*` (C–H). Inputs: J status (`ReadinessList`), I evidence link, K N/A reason.
- `R6`: `=IF($Q6="","",IF($J6="","لم تُقيَّم",IF($J6="مكتمل",IF(LEN($I6)<EV_MinLen,"مكتمل بلا دليل مقبول — غير مقبول","مكتمل — دليل مرفق"),IF($J6="لا ينطبق",IF($K6="","لا ينطبق بلا مبرر — غير مقبول","لا ينطبق — مبرر موثق"),"غير مكتمل — فجوة مفتوحة"))))`
- `04` computed columns:
  - `I` priority, which actually returns the 03B recommendation text with a fallback score band (عالية/متوسطة/منخفضة).
  - `Q` zeroing score.
  - `R` readiness % = complete/(complete + incomplete).
  - `V` risk level, the highest open level from `18` (حرج > عالٍ > متوسط, else منخفض).
  - `X` approved net saving or «غير معتمد».
  - `Y` operational index.
  - `Z` gate status: «لم تبدأ البوابة» / «محجوبة — بنود غير مقبولة» / «مفتوحة — فجوات قائمة» / «مجتازة».
  - `AA` effective score.
  - `AB` alerts: concatenation of critical-criteria failure, blocked gate, «إنجاز مرتفع دون اجتياز البوابة» (N > 0.8 and Z ≠ مجتازة) and rejected override.

### E14. Governance, AI audit and decision-trace engines
- `24_Governance_Audit!A14 = "LOG-"&TEXT(ROW()-13,"0000")`. `N14` flags «مخالفة» when the change type is «تغيير قيمة حاكمة» and the reason or approver is missing.
- `24B_AI_Audit_Trail!P6`: approved without approver → «غير مقبول»; rejected → unusable; pending with input confidence K < `CONF_Med` → «بانتظار الاعتماد — ثقة مدخلات منخفضة».
- `52_Decision_Trace!L6`: incomplete unless source, owner, date and assumption are all present. A missing measurement date gives «قد يكون قديماً»; a post-approval edit without a date → «غير مقبول للتدقيق».
- `42_Approval_Workflow!F5:F9`: live stage status from 02, 03B (N, BE), 04 (Z) and 17B (AI).
- `13_Exceptions_Handoff!O6 = N6 − M6` (resolution time).
- `10B_AI_Agent_Design!AA6`: `=IF($A6="","",IFERROR(ROUND(AVERAGE($W6-$R6,$X6-$S6,$Y6-$T6,$U6-$Z6)*100,1),""))` (target attainment gap in percentage points; positive means better than target).
- `06!I6` and `17!I6` improvement % = `(F−H)/F` for «خفض» or `(H−F)/F` for «رفع»; F = 0 is undefined.

### E15. Conversation-design and LLM prompt layer (`08_NLU_Conversation`, `23_AI_Prompt_Library`)
- `08` is a **pure input template** (no formulas). Columns: scenario ID, type, natural-language request, intent, context, a single clarifying question, data retrieved, data requested with reason, assistant reply/plan, next action, consent required (`YesNoList`), test scenario, result and evidence. The only logic lives in `قسم 3` (scenarios without test result → «انتباه»).
- `23` holds 15 prompts (PRM-01..15). Each has a target sheet and column, input columns (`{{X}}` placeholders), a system prompt, a user template, the output format, a maximum length of 200–600, acceptance criteria, the human-review requirement and the version.
- 13 prompts share an identical system prompt with 6 binding rules: no invented numbers or sources; declare missing data; separate facts from assumptions under «يحتاج تحققاً»; legal-basis caveat before proposing abolition; advisory only; respect the length limit. PRM-05 and PRM-13 have custom system prompts.
- Targets: `02!AG:AJ` (PRM-01..04), `03B!V:W` (05–06), `Services!X:Y` (07–08, **mis-targeted**, §6.2-D8), `09B!U` (09), `10B!AE:AF` (10–11), `07B!V` (12), `17B!AZ:BA` (13–14), `25_Executive_Report` (15).
- AI governance settings (`AI_*`, `01B!B48:B53`): provider «OpenAI», model blank, temperature 0.2, max 900 tokens, mode «مساعد — المخرجات استرشادية وتخضع لاعتماد بشري». None of these settings is referenced by a formula.

### E16. Dashboard status-light engine (display sheets)
Every section card computes a status string with prefix «○» (no data), «● حرج», «● انتباه» or «● سليم». CF on `D1:Q80` colours by `SEARCH`. Representative rules:
- Cockpit `لوحة القيادة!D20` (discovery): no opportunities → ○; rejected overrides > 0 → critical; incomplete opportunities → attention; otherwise healthy.
- `لوحة القيادة!G20` (diagnosis): `DB_CritFail > 0` → critical; no strategic or quick procedure → attention.
- `لوحة القيادة!M20` (execution): blocked + critical risks → critical; late + open readiness → attention.
- `لوحة القيادة!J27` (governance): `W_Total<>100` → critical; pending AI outputs → attention.
- `قسم 3` agent card: `AVERAGE(10B!AA) > 10` → «● انتباه · الوكلاء دون مستهدفاتهم». **The sign is inverted** (§6.2-D9).
- `قسم 3` once-only card: any field that is available in government and still requested from the customer (`09!G="نعم"` and `K="نعم"`) → critical.
- `قسم 3` payment card: payments without explicit consent reference → critical.
- Many branches are generator placeholders `IF(FALSE,…)`, i.e. a level is never used.

---

## 4. `_Dashboard_Data` KPI layer (hidden)

There are 84 rows of named KPIs (`DB_*`, column B, key name in column C). Representative definitions:

| Name | Cell | Definition |
|---|---|---|
| DB_Opps | B2 | `COUNTA(02!A6:A505)` |
| DB_OppsComplete | B3 | `COUNTIF(02!AF,"مكتمل*")` |
| DB_ZBScore | B8 | `AVERAGE(04!Q)` |
| DB_ReadyPct | B9 | complete/(complete + incomplete) in `15!J` |
| DB_RecStart | B13 | `SUMPRODUCT((03B!AE="ابدأ فوراً")*(COUNTIFS(04!U,03B!A)=0))`, i.e. start-now items **not yet** converted to initiatives |
| DB_Savings | B20 | `SUMIFS(17B!AD,17B!AI,"معتمد*")` |
| DB_FTE | B22 | `SUMIFS(17B!AE,…approved)` |
| DB_AvgScore | B32 | `AVERAGEIFS(03B!AD, A,"?*", BD,"<>بلا أرقام كمية")` |
| DB_Realization | B35 | approved savings / `SUM(04!AC)` |
| DB_LastUser / DB_LastDate | B44/B45 | last entry of `24_Governance_Audit!C18:C505` / `B18:B505` (offset bug, §6.2-D4) |
| DB_RecTotal | B50 | `SUM(B13:B16)+B49` (reconciliation check) |
| Top-5 | T2:T6, N:R | `LARGE(03B!AQ,k)`, then INDEX/MATCH name, score, recommendation, confidence, reason |
| DB_BurdenTotal | B69 | `SUM(03B!BY)` |
| DB_StepSignals | B79 | `SUMPRODUCT((44!BD6:BI305<>"—")*(44!BD6:BI305<>""))` |
| DB_HumanActShare | B84 | `DB_HumanAct/MAX(1,count of procedures)` (compared to `HC_MaxShare` 25% in `قسم 2!Q32`) |

---

## 5. Reference data

### 5.1 Enumerations (`01_Lists_Settings`, 36 lists, 241 values)

| List | Rows | n | Values (abridged) |
|---|---|---|---|
| StatusList | 6–11 | 6 | لم يبدأ, قيد التنفيذ, قيد المراجعة, مكتمل, متأخر, متوقف |
| StageList | 13–23 | 11 | ترشيح … بوابة الجاهزية, الإطلاق, قياس الأثر, إغلاق/استدامة |
| PriorityList | 25–28 | 4 | عالية جداً, عالية, متوسطة, منخفضة (**unused**) |
| ReadinessList | 30–32 | 3 | مكتمل, غير مكتمل, لا ينطبق |
| RiskLevelList | 34–37 | 4 | حرج, عالٍ, متوسط, منخفض |
| YesNoList / YesNoList2 | 39–40 / 248–250 | 2 / 3 | نعم, لا (+ غير محدد) |
| ScoreList | 42–47 | 6 | 0..5 (**unused**; whole-number DVs are used instead) |
| GateList | 49–50 | 2 | حرج, مُسجّل بالنقاط (**unused**) |
| DecisionList | 52–56 | 5 | اعتماد, اعتماد مشروط, دراسة إضافية, تأجيل, استبعاد |
| ImpactTypeList | 58–68 | 11 | زمن, خطوات, متطلبات … إتمام دون تدخل بشري, زمن حل الاستثناء, أخرى |
| ExceptionTypeList | 70–78 | 9 | تعطل نظام, تعارض بيانات, عدم أهلية … فشل دفع |
| AgenticStageList | 82–89 | 8 | 01 بدء الرحلة … **07 الدفع عبر سداد** … 08 النتيجة والاعتراض ونبض المتعامل |
| SectorList | 92–103 | 12 | خدمات اجتماعية … **أوقاف وشؤون دينية** … خدمات مشتركة/داخلية |
| JourneyStageList | 105–112 | 8 | اكتشاف الخدمة … ما بعد الخدمة |
| NominationList | 114–119 | 6 | مسودة … مستبعدة (**unused**; `02!AC` has no list DV) |
| RecommendationList | 121–124 | 4 | ابدأ فوراً, تحليل إضافي, مراقبة, استبعاد (**unused**; the engine hard-codes the strings) |
| RoleList | 126–130 | 5 | Admin, Process Owner, Reviewer, Executive, Viewer |
| AutonomyList | 132–135 | 4 | اقتراح فقط … تنفيذ ذاتي ضمن حدود معتمدة |
| AgentStatusList | 137–142 | 6 | تصميم … تشغيل كامل, متوقف |
| StepClassList | 144–148 | 5 | ملغاة, مؤتمتة بالكامل, ينفذها المساعد, تبقى بشرية, خطوة جديدة |
| ActorList | 150–154 | 5 | المتعامل, موظف, المساعد الذكي, نظام/تكامل, جهة خارجية |
| VerifyList | 156–159 | 4 | لم يبدأ, قيد التحقق, معتمد, مرفوض |
| ChangeTypeList | 161–166 | 6 | تغيير قيمة حاكمة … تصحيح خطأ |
| AuditStatusList | 168–171 | 4 | غير مدقق … مرفوض |
| DataReadyList | 173–175 | 3 | جاهز, جاهز جزئياً, غير جاهز (**unused**) |
| AIApprovalList | 177–180 | 4 | بانتظار الاعتماد, معتمد, معتمد مع تعديل, مرفوض |
| ReleaseTypeList | 182–186 | 5 | (**unused**) |
| ProcTypeList | 189–196 | 8 | تحقق وتدقيق, موافقة واعتماد, دفع وتحصيل, تفتيش ومعاينة … |
| MaturityList | 198–204 | 7 | «0 — يدوي بالكامل» … «5 — يعمل بوكيل ذكي», «6 — أُلغي أو دُمج — لم يعد الإجراء قائماً» |
| ReversibleList | 206–209 | 4 | قابل للرجوع, قابل للرجوع جزئياً, غير قابل للرجوع, غير محدد |
| TreatmentList | 211–217 | 7 | إزالة, دمج, تبسيط, إعادة استخدام البيانات, أتمتة, وكيل ذكي, تحليل إضافي |
| PatternCodeList | 219–232 | 14 | WP-01 … WP-14 |
| VerifyStateList | 234–236 | 3 | محتمل, معتمد, مرفوض |
| DecisionTypeList | 238–243 | 6 | ترشيح فرصة, اعتماد علاج, اعتماد وكيل, تجاوز حوكمي, تعديل عتبة, اعتماد خط أساس |
| MandatoryList | 245–246 | 2 | إلزامي, اختياري |
| StepPatternList | 252–258 | 7 | «WP-09 تسليم داخلي» … «WP-14 تأكيد زائد», بلا نمط هدر |
| HumanActList / HumanActTypes | 260–263 / 261–263 | 4 / 3 | لا قيد, فحص أو معاينة حسية في الموقع, حكم تقديري بمسؤولية شخص محدد, حضور أو توقيع شخصي يفرضه نص نظامي |

Inline DV lists that are not centralised: `02!AL:AO` (social lens answers), `03B!AU:AV` (bilingual risk), `03B!AX` (evidence status), `03B!AY` (8 zeroing decisions), `06!J`/`17!J` («خفض,رفع»), `42!F5:F100`, `43!I5:I100`.

### 5.2 Settings engine (`01B_Settings_Engine`) — all governing parameters

| Section | Name (cell) | Default | Meaning |
|---|---|---|---|
| أ Value weights | `W_Customer` B6 / `W_Burden` B7 / `W_Strategic` B8 / `W_ZB` B9 / `W_AI` B10 | 25/20/20/20/15 | `W_Total` B11 = SUM; `W_Status` B12 checks = 100 |
| ب Start-now gate | `G_MinReady` B15 | 4 | min readiness 0–5 |
| | `G_MinComplete` B16 | 0.8 | min data completeness |
| | B17 | text | readiness = mean(feasibility, data readiness) — informational |
| | `G_MinQuant` B18 | 3 | min quantitative fields out of 6 |
| ج Blend | `M_Data` B20 / `M_Committee` B21 / `M_Total` B22 | 60/40/100 | |
| | `M_GapAlert` B23 | 10 | justification threshold (points) |
| د Thresholds | `T_Start` B26 / `T_Analyze` B27 / `T_Monitor` B28 | 75/60/40 | out of 100 |
| | `T_Reject` B29 | «استبعاد» | text, unused |
| | `T_CriticalGate` B30 | 4 | min maturity for critical criteria |
| هـ Financial | `C_HourCost` B33 | **0** | must be replaced; 0 blocks all financial approval |
| | `C_HoursDay` B34 / `C_DaysYear` B35 | 8 / 240 | |
| | `C_VisitCost` B36 / `C_DocCost` B37 / `C_AICost` B38 | 0/0/0 | |
| | `C_Currency` B39 | **ريال سعودي** | KSA |
| و Override | `G_AllowOverride` B42 / `G_MaxDelta` B43 / `G_Roles` B44 / `G_NeedReason` B45 | نعم / 15 / "Admin, Executive" / نعم | |
| ز AI | `AI_Provider` B48 … `AI_Mode` B53 | OpenAI / blank / العربية / 0.2 / 900 / مساعد | all unused |
| ط Confidence | `CONF_Data` B56 / `CONF_Eval` B57 / `CONF_Evid` B58 / `CONF_Ready` B59 / `CONF_Align` B60 | 30/20/20/15/15 | `CONF_Total` B61 |
| | `CONF_High` B62 / `CONF_Med` B63 | 0.75 / 0.5 | |
| ح Bands | B71:G79 | see below | score 0..5 per row |
| ك Governance/ops | `G_MaxCommitteeDelta` B87 | 15 | |
| | `G_MinConfidence` B88 | 0.5 | |
| | `AG_MinVolume` B89 | 5000 | agent high volume |
| | `DC_High` B90 / `DC_Mid` B91 | 60 / 35 | |
| | `TR_SimplifyComplexity` B92 / `TR_AutoReady` B93 / `TR_AutoMaturity` B94 | 60 / 4 / 4 | |
| | `EX_MinReady` B95 | 4 | |
| | `IMP_MaxVerify` B96 | 1.5 | display only |
| | `SVC_MaxGap` B97 | 0.2 | |
| | `EV_MinLen` B98 | 8 | evidence link min length |
| ل Public value | `PV_W_Customer` B102 / `PV_W_Gov` B103 / `PV_W_Social` B104 | 40/35/25 | |
| | `PV_Cap*` B105:B113 | 30, 25, 12, 8, 50000, 5,000,000, 8, 100000, 120 | **all unused** |
| م Portfolio | `PF_MinSignals` B116 / `PF_MinVolume` B117 / `PF_MinPublicValue` B118 | 2 / 5000 / 50 | |
| ن Precedence | `PP_W_Waste` B121 / `PP_W_Volume` B122 / `PP_W_Complexity` B123 / `PP_W_Value` B124 | 30/25/20/25 | |
| س Standard cost | `CV_CitizenHour` B128 / `CV_MinPerStep` B129 / `CV_MinPerVisit` B130 / `CV_MinPerDoc` B131 | 60 / 15 / 45 / 20 | |
| ع Social lens | `CV_W_Aggregate` B134 / `CV_W_Individual` B135 | 50 / 50 | the label says "social lens", but these are customer-lens weights |
| | `SV_W_Breadth` B136 / `SV_W_Priority` B137 / `SV_W_Mandatory` B138 / `SV_W_Access` B139 / `SV_W_Delay` B140 | 25/25/15/20/15 | the descriptions at D136:D139 are swapped (§6.4) |
| ف Waste | `PAT_T3B` B143 / `EX_MinDims` B144 | 5 days / 4 of 6 | |
| ق Human act | `HC_MinRef` B147 / `HC_MaxShare` B148 | 15 chars / 0.25 | |

**Banding table** (`BND_*`, score 0..5 at thresholds B..G):

| Metric | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| Volume (txn/yr) | 0 | 1 | 500 | 2,000 | 10,000 | 50,000 |
| Users | 0 | 1 | 1,000 | 10,000 | 100,000 | 500,000 |
| Lead time (days) | 0 | 0.5 | 2 | 5 | 10 | 20 |
| Steps | 0 | 1 | 4 | 7 | 10 | 15 |
| Approvals | 0 | 1 | 2 | 3 | 5 | 8 |
| Documents | 0 | 1 | 3 | 5 | 8 | 12 |
| Touchpoints | 0 | 1 | 2 | 3 | 5 | 8 |
| Annual cost | 0 | 1 | 100,000 | 500,000 | 2,000,000 | 10,000,000 |

### 5.3 Selection criteria (`22_Masters!A7:D14`)
8 rows, weights 20/15/15/10/10/15/10/5 (listed in E2). Each row has a reference description, for example SEL-04 «إمكانية استرجاع البيانات من سجلات موثوقة بدل طلبها من المتعامل».

### 5.4 Launch-readiness gate items (`22_Masters!A20:F41`, `RD_*`)
22 rows across 8 test types: حوكمة 3, تصميم 4, بيانات 1, وظيفي 7, قياس 1, ذكاء اصطناعي 3, أمن 2, قبول 2. Examples:
- RD-01 الحوكمة والصلاحيات (agent permission matrix, one-step revocation).
- RD-10 الدفع (fees shown, payment "via the approved channel" after explicit consent).
- RD-15 اختبار الحسابات (independent verification of every formula).
- RD-22 written launch sign-off by process owner and executive owner.

### 5.5 Zeroing/agentic criteria (`05_ZB_AI_Matrix!A6:K22`)

| Dimension | Codes | Σ weight | Critical | Targets |
|---|---|---|---|---|
| التبسيط والتصفير | ZB-01 (10, حرج), ZB-02 (8), ZB-03 (8, حرج), ZB-04 (4, حرج) | 30 | 3 | 5,4,5,5 |
| كفاءة الخدمة | ZB-05 (15) | 15 | 0 | 4 |
| البيانات والتكامل الحكومي | ZB-06 (8, حرج), ZB-07 (7, حرج) | 15 | 2 | 5,5 |
| التجربة المساعدة Agentic | AG-01 (4), AG-02 (4), AG-03 (4, حرج), AG-04 (4, حرج), AG-05 (4, حرج), AG-06 (3), AG-07 (3, حرج), AG-08 (2, حرج), AG-09 (2) | 30 | 5 | 4,4,5,5,5,4,5,5,4 |
| الأثر والاستدامة | IMP-01 (10, حرج) | 10 | 1 | 5 |

That gives 17 criteria, Σ = 100, 11 critical and 6 scored. All rows use the same maturity scale: «0=غير متحقق | 1=فكرة | 2=تصميم موثق | 3=تجربة واختبار | 4=مطبق ومثبت | 5=مطبق بأثر مستدام وقابل للتوسع». The «تبسيط» weight here is 30, but `قسم 2!D57` labels it from `SUMIF` (dynamic, consistent).

### 5.6 Waste-pattern library (`48_Pattern_Library!A6:I19`)
14 rows. Columns: code, name, problem, threshold, unit, detection rule, verification evidence, rule limits and confidence (عالية/متوسطة). Examples:
- WP-02 «موافقة بلا قرار», threshold 1, evidence «عينة 30 معاملة وقياس نسبة الرفض عند كل موافقة», confidence متوسطة.
- WP-03 «فجوة الانتظار», 0.2 ratio, limit «بعض الانتظار نظامي (مهلة اعتراض)».
- WP-12 «حضور خارج القناة», limit mentions بصمة (biometric) attendance.

The human-act test (`48!A87:H90`) has 3 constraint types, each with "applies when", positive and negative examples, what remains open to zeroing, and the reference required (law, article number).

### 5.7 Measurement library (`53_Measurement_Library`)
29 entries M01..M29: ID, indicator, type (مركّب/محسوب/مُدخل), methodological source, formula in words, governing parameters, where used and domain. It is static text despite the claim at A3 that weights are read live (§6.4).

### 5.8 Prompt library (`23_AI_Prompt_Library`)
15 rows (see E15). Maximum lengths: PRM-01 200, PRM-02 350, PRM-03 400, PRM-04 400, PRM-05 350, PRM-06 250, PRM-07 300, PRM-08 220, PRM-09 300, PRM-10 600, PRM-11 450, PRM-12 320, PRM-13 400, PRM-14 350, PRM-15 500.

### 5.9 Role matrices
- `24_Governance_Audit!A6:F10`: 5 engine roles (Admin, Process Owner, Reviewer, Executive, Viewer) with override rights (Admin and Executive = نعم).
- `41_Enterprise_Access_Approval`: 7 workbook roles.
- `27_Access_Roles_Bilingual`: 6 compliance roles (Platform Owner … Offline Operator).

These three role models overlap but are not reconciled.

---

## 6. Assumptions, defects and inconsistencies

### 6.1 Magic numbers (literals in formulas that should be settings)

| Location | Literal | Meaning |
|---|---|---|
| `03B!I6` | `*20` | 0–5 → 0–100 scale |
| `03B!AI6` | `0.6` | discount on self-declared readiness |
| `03B!AJ6` | `0.5` | neutral alignment with no committee score or `G_MaxDelta=0` |
| `03B!AG6`, `AH6` | `/8` | number of criteria (should derive from `SEL_Codes`) |
| `03B!AQ6` | `10000`, `10`, `(506-ROW())/100000` | sort-key packing; tie-break depends on row position |
| `03B!BU6` | 1 / 0.6 / 0.3; 1 / 0.4; 1 / 0.3 | social-lens answer values |
| `02!AE6` / `AF6` | `/23` vs `21` | mandatory-field count (inconsistent) |
| `03!C4`, `Services!C4`, `05B!C4` | 100, 90, 792, 720, 1683, 1530, 99 | capacity banners |
| `44!W6` | `480` | minutes per working day (ignores `C_HoursDay`) |
| `44!Y6`…`AE6` (WP-05) | `$G6<=3` | maturity ceiling for "unused automation" |
| `44!AH6` | `/8` | pattern count (now 14) |
| `47!K6` | caps 20/20/20/15/15/10, multipliers 4, ½, 7, 5, 7, 5 | complexity weights |
| `47!M6` | `35`, `2` | remedy thresholds (duplicates `DC_Mid`) |
| `51!F6` | `>=4` | structured-data threshold |
| `09B!O6` | `4`, `2.5` | readiness bands |
| `Services!X6` | `30`, `12` | gap priority bands |
| `Services!M6`, `05B!N6` | `/500` | 5 × 100 normalisation |
| `17B!BC6` | `0.5` | single-item concentration |
| `17B!BH6` | `*24` | days → hours cap (24 h, not `C_HoursDay`) |
| `04!AB6` | `0.8` | "high progress" threshold |
| `قسم 3` agent card | `>10` | attainment-gap alert |

### 6.2 Defects (likely bugs)

| ID | Severity | Location | Defect |
|---|---|---|---|
| D1 | High | `03_Selection_Scoring!N506:O805`; `Services-Scorecards Mapping!C506:D1705, Y506:Z1705`; `15_Testing_Readiness` capacity | Carry-forward formulas stop at row 505. Real capacity is 62 opportunities (not 100) for committee scoring and 29 services (not 100) for the radar. `15_Testing_Readiness` holds only 22.7 initiatives (500/22) and has no banner. |
| D2 | High | `03B!BA6` | `OR($S6="نعم",$AC6<>"")`, but `AC6` is always non-blank («لا يوجد تجاوز»), so «جاهز للاعتماد التنفيذي» is unreachable and `BB6` never emits a ready package. The intended test is probably `LEFT(AC6,4)="نافذ"`. |
| D3 | Medium | `17B!U6` | Looks up `07B_Journey_Impact!$A$6:$A$60` (55 rows) instead of A6:A505. |
| D4 | Medium | `_Dashboard_Data!B44:B46` | Read `24_Governance_Audit!C18:C505` / `B18:B505`, but the log starts at row 14. The last-user and last-date values are also wrong if there are gaps. |
| D5 | Medium | `47!K6` | Blank inputs with «نعم» give −5 (`MIN(10,($I6-1)*5)`). «بيانات التعقيد ناقصة» is unreachable. The internal waiting column J is ignored although `53!E20` lists it as a component. |
| D6 | Low | `44!AH6` | `AF/8*100` although there are 14 patterns, so it saturates at 8. |
| D7 | Medium | `05B_ZB_Scorecard` rows 61–70 | Formulas are missing; the radar data block `A64:C70` collides with table rows. Capacity is 90, not 100. The promised radar chart does not exist. |
| D8 | Medium | `23_AI_Prompt_Library!C12:D13` | PRM-07/08 target `Services-Scorecards Mapping` columns X and Y, which hold formulas (gap priority, effective initiative ID). The [AI] columns are AA and AB, so an LLM writer would overwrite engine formulas. |
| D9 | Medium | `قسم 3 التصميم` agent card | `AVERAGE(10B!AA)>10` → «الوكلاء دون مستهدفاتهم». AA > 0 means *above* target (CF on `10B!AA` is green for ≥ 0), so the alert is inverted. |
| D10 | High (verify) | ~130k refs | Sheet names starting with a digit are referenced **unquoted** (`02_Opportunity_Intake!A6`) in 59,704 + … refs, mixed with quoted forms (`'44_Procedure_Registry'!`). Excel normally requires quotes for names starting with a digit. Because there are no cached values and `fullCalcOnLoad=True`, the file may trigger a repair or fail to evaluate in Excel. **Unverified**: no Excel or LibreOffice was available in the analysis environment. |
| D11 | Low | `02!AF6` | Missing-field count uses 21 while completeness divides by 23. |
| D12 | Low | `03B!U6` CF | The rule searches «فجوة حكم», which U6 never emits (it emits «انحراف…»). Dead rule. |
| D13 | Low | `04!H`, `07!M`, `09!P`, `10!N`, `11!O`, `12!L`, `13!P`, `14!N`, `16!I`, `18!L` CFs | Rules for «غير مكتمل» or «حرج» on StatusList-validated columns can never match. On `04!H` the range `H6:H14 H16:H502` skips row 15 and rows 503–505. |
| D14 | Low | `42_Approval_Workflow!F5:F9` | Formulas emit «مكتمل — n فرصة مسجلة» and similar while the DV on F5:F100 allows only the bilingual list values. The formula output violates its own validation. |
| D15 | Low | `02!Y` | «مانع حاكم؟» has no Yes/No list, only the PII text guard. Any value other than «نعم» is treated as no blocker. `02!AC` (nomination status) likewise lacks `NominationList`. |
| D16 | Low | `02!AM:AO` | The same three list DVs are defined 5 times (duplicate validation objects). |
| D17 | Low | `Services!C7`, `D7` | `IF($B7<>"","",…)` blanks the service name and entity on any row where an initiative ID is typed. This only makes sense on bundle-start rows. |
| D18 | Info | Whole workbook | No cached values exist. None of the reconstructed logic has been executed. The numeric behaviour must be validated by recalculation before it is used as a specification oracle. |

### 6.3 Circular references and unused sheets
- **Circular:** none at cell level. Sheet-level cycles exist (SCC-P and SCC-I, §2.3) because of row-aligned mirroring. This positional coupling is fragile: `46`, `47`, `50` and `51` assume row *n* is the same procedure as `44` row *n*, and `44!AB6` reads `46_Execution_Readiness!$C6` by position.
- **Not referenced by any formula (only by hyperlinks):** `27`, `28`, `29`, `30`, `31`, `32`, `40`, `41`, `42`, `43`.
- **Referenced only by a display page, never by an engine:** `06`, `08`, `09`, `10`, `11`, `12`, `14`, `16`, `17`, `52`, `53`. These are design or evidence registers whose content does not influence any score.
- `10B` and `13` feed only KPI counts.

### 6.4 Duplicated or conflicting logic
1. **Six-condition start-now gate** is written three times: `03B!R6` (on P), `03B!AE6` (on AD) and `03B!BF6` (reason). A change to one will diverge from the others.
2. **Two delta limits for the same concept.** `U6` and `AJ6` use `G_MaxDelta` (override limit) for committee-gap rejection, while `BE6` and `P6` use `G_MaxCommitteeDelta`. Both are 15 today. The settings note (`D87`) says they are independent.
3. **Customer-burden lens** (minutes × volume × hourly value, percentile, 50/50 blend) is implemented twice: `03B!BX:CC` for opportunities and `44!AT:AY` for procedures. The procedure version has no social lens.
4. **Portfolio track** is implemented twice with different rules: `03B!BW` uses score and approved signals, `44!AQ` uses signal count and complexity.
5. **Readiness** exists in three forms: `03B!L` (mean of feasibility and data readiness), `46!I` (mean of 6 procedure dimensions) and `09B!N` (mean of 6 data dimensions), reconciled by `MIN` in `03B!BL`.
6. **Priority vs recommendation:** `04!I` («الأولوية») shows the recommendation text, while `PriorityList` («عالية جداً…») is unused.
7. **Documentation vs formulas.** `53_Measurement_Library` mismatches the engine:
   - M01 lists `W_Strategy`, `W_Zero`, `W_Auto`, which do not exist.
   - M15 claims 7 components (6 are used).
   - M20 lists `C_TouchCost` (the actual name is `C_VisitCost`).
   - M21 claims `IMP_MaxVerify` (not used).
   - M17 omits the second «دمج» branch (WP-04) in the cascade.
8. **Settings descriptions:** `01B!D136` (Breadth) and `D138` (Mandatory) carry the same text, and `D137`/`D139` likewise. Section ع is titled «العدسة المجتمعية» but B134:B135 are customer-lens weights.
9. **Approved treatment ignored:** downstream sheets read `50!G` (proposed), never `50!J` (approved).
10. **Three role models** (`24`, `27`, `41`) are not reconciled with `RoleList`/`G_Roles`.

### 6.5 Hard-coded assumptions (by design)
- Financial constants default to 0 (`C_HourCost`, `C_VisitCost`, `C_DocCost`, `C_AICost`). As a result `17B!AI` is «غير معتمد» everywhere and no money figure is ever shown. This is deliberate («القيمة الحالية افتراضية للعرض»).
- The bands, standard-cost minutes (15/45/20), citizen hour value 60 and all thresholds are flagged in the workbook as uncalibrated defaults that must be calibrated to the entity (`01B!A82`, `21_References!A8`).
- Confidence is defined as **input quality, not model self-confidence** (`01B!A66`). This is an explicit design principle worth preserving.
- Human-act constraints block only automation and agent treatments, never removal, merging, simplification or reuse (`48!A86`).
- The workbook is an "offline/local decision kit" and must not be treated as a system of record, a PHI store or IAM (`40!A9:G9`, `00_Country_Profile_Bilingual!B9`).

### 6.6 KSA-specific content (not translated; flag for UAE re-targeting)

| Item | Location |
|---|---|
| Country «المملكة العربية السعودية / Saudi Arabia» | `00_Country_Profile_Bilingual!B5:C5`; `B8` of all 8 display sheets (`IFERROR('00_Country_Profile_Bilingual'!B5,"المملكة العربية السعودية")`) |
| Workbook title «… — السعودية» | document properties |
| Currency «ريال سعودي» | `01B!B39` (`C_Currency`) |
| Sadad payment rail | sheet name `14_Payment_Sadad` (A1 title), `AgenticStageList` «07 الدفع عبر سداد» (`01_Lists!B88`), `قسم 3!B31, J69:J74`, `00_Home!A64` |
| DGA Digital Transformation Basic Standards V4.0, Cloud First Policy | `21_References!A12`, `29!C5, C8` |
| NCA ECC-2:2024 | `21!A13`, `29!C6` |
| SDAIA PDPL + Implementing Regulation | `21!A14`, `29!C7` |
| «Saudi Arabia» in role and guardrail titles | `27!A2`, `32!A2`, `40!A1`, `41!A1`, `قسم 7!G39` |
| Sector list for KSA edition (Government, Municipal, Health, Education) | `00_Country_Profile_Bilingual!B6` |
| Sector «أوقاف وشؤون دينية» | `SectorList` (also plausible in the UAE) |
| Localization scope note: compliance layer KSA-localised; decision engine "built on a general methodological reference" | `21_References!A8` |
| Agentic design reference is UAE-origin (`uaemodel.egsep.ae`), explicitly "not a Saudi national framework" | `21_References!A6:D6` |
| Biometric/«بصمة» attendance examples | `48!H9`, `48!H17` |

The decision engine itself (weights, bands, 17 criteria, 14 patterns) contains **no KSA-specific logic**. Only labels, currency, the payment rail and the compliance/reference layer are KSA-bound.

### 6.7 Sample or real data
- **No service, opportunity, procedure or person data is present.** All transactional grids are empty, so the workbook is a blank template.
- Populated content is limited to configuration, reference tables, documentation and a few illustrative examples, for instance `30_Data_Privacy_Templates!D5` «سجل تراخيص المنشآت» and `D9` «طلب DSAR-001».
- PII scan (phone patterns 05xxxxxxxx, +9665…, +9715…, any 10-digit run, emails): **0 hits**. There are no personal names; role titles are generic.

---

## 7. Open questions

1. **D10 quoting:** does the file open cleanly in Excel 365 without repair, and do the 130k unquoted `02_…!` references evaluate? Recalculate once in Excel or LibreOffice and diff the cached values before using the workbook as a test oracle.
2. **D1 capacity:** is the intended capacity 100 opportunities and 100 services as the banners say, or the effective 62 and 29? This decides whether the platform must reproduce the bundle-row layout or (preferably) model bundles as child records.
3. **D2:** should an approved («نافذ») override, rather than any override row, demote the executive gate to «مراجعة تنفيذية مشروطة»?
4. Which delta governs committee-gap rejection: `G_MaxDelta` (U, AJ) or `G_MaxCommitteeDelta` (BE, P)?
5. Should the *approved* treatment (`50!J`) replace the proposed one (`50!G`) downstream once it is approved?
6. WP-03, WP-05 and WP-06 never drive a treatment. Is that intended (diagnostic-only), or is a mapping missing (for example WP-03 → دمج/إزالة, WP-05 → أتمتة, WP-06 → تبسيط)?
7. Should the 9 `PV_Cap*` calibration caps drive an absolute public-value scale? Percentile ranks are unstable with fewer than 3 measured items (the warning sits in `19_Exec_Dashboard` when `DB_Measured<3`).
8. For a UAE federal entity: replace Sadad with the UAE payment rail, «ريال سعودي» with AED, and DGA/NCA/SDAIA/PDPL with the UAE equivalents. Which UAE frameworks are in scope?
9. Do the 6 `AI_*` settings and the prompt library become platform configuration (provider-agnostic)? The provider default is «OpenAI».
10. Should risk level (`18!H`) be derived from likelihood × impact (F, G) instead of being typed in?
11. `17B!BH` caps customer time at `(lead-time days × 24)` hours. Is a 24-hour day intended for elapsed time, versus `C_HoursDay=8` for staff time?
12. Should `EX_MinDims` (4 of 6) also block `46!I` from feeding the engines, not only the advisory message?
13. How should the three role models (`24!A6:F10`, `27`, `41`) map to the platform's RBAC?
14. Is the keyword dictionary order (`48!A24:C83`) normative? Several phrases are ambiguous («رفع الطلب», «الانتظار», «مراجعة البيانات» vs «مراجعة الطلب»).

---

*Analysis scripts (scratchpad, not part of the deliverable): `C:\Users\abdel\AppData\Local\Temp\claude\s\560249557932\scratchpad\xl\` — `inv.py`, `dump.py`, `graph.py`, `unk.py`, `sample.py`, `ksa.py`, `misc.py`, `ch.py`, `pr.py`, `inb.py`.*
