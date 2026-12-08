# 01 — النطاقات المحددة (Bounded Contexts)

المرجع: ADR-000 إلى ADR-005. ثمانية نطاقات تعيش كوحدات (Modules) داخل **Modular Monolith** واحد. لكل وحدة مخطط PostgreSQL خاص (schema)، ولا تقرأ وحدة جداول وحدة أخرى مباشرة؛ التواصل عبر واجهات Python داخلية وأحداث تُكتب في جدول `domain_events`.

## خريطة السياق
```mermaid
flowchart LR
  subgraph Generic
    IDT[1. Identity & Tenancy]
    MGW[7. Model Gateway]
  end
  subgraph Supporting
    ORG[2. Organization Model]
    AUD[8. Audit & Governance]
  end
  subgraph Core
    FWK[3. Framework Catalog]
    EVL[4. Evidence Ledger]
    GAP[5. Readiness & Gap Engine]
    DRF[6. Drafting & Quality]
  end

  IDT -- "هوية + دور + نطاق (OHS)" --> ORG
  IDT -- "فحص صلاحية" --> EVL
  IDT -- "فحص صلاحية" --> DRF
  ORG -- "مالك المعيار (Customer/Supplier)" --> FWK
  FWK -- "متطلبات الأدلة والأوزان (Customer/Supplier)" --> GAP
  EVL -- "أدلة معتمدة + مؤشرات (Customer/Supplier)" --> GAP
  EVL -- "أدلة المعيار الفرعي المعتمدة" --> DRF
  GAP -- "نتيجة التغطية والفجوات" --> DRF
  DRF -- "طلب توليد (ACL)" --> MGW
  EVL -. "أحداث" .-> AUD
  GAP -. "أحداث" .-> AUD
  DRF -. "أحداث" .-> AUD
  MGW -. "model_invocation" .-> AUD
  IDT -. "أحداث" .-> AUD
  AUD -- "سقف التوكنز من الرخصة" --> MGW
```

**OHS** = Open Host Service. **ACL** = Anti-Corruption Layer: نطاق الصياغة لا يعرف شكل استجابة أي مزود نماذج.

---

## 1. Identity & Tenancy (الهوية والمستأجر): Generic
- **المسؤولية:** المستخدمون، الدخول (كلمة مرور + TOTP)، الأدوار الأربعة، إسناد النطاق (أي معايير)، المستأجر الواحد وإعداداته (تصنيف البيانات، تنسيق الأرقام).
- **اللغة:** مستخدم (User)، دور (Role)، نطاق الإسناد (Scope Assignment)، مستأجر (Tenant)، تصنيف البيانات (Data Classification).
- **الكيانات:** `user`، `role_assignment`، `tenant`، `session`.
- **أحداث صادرة:** `UserCreated`، `RoleAssigned`، `RoleRevoked`، `LoginSucceeded`، `LoginFailed`.
- **بناء أم شراء:** بناء بسيط بمكتبات قياسية (Argon2، pyotp). IdP خارجي (Keycloak) خيار لاحق خلف واجهة `IdentityProvider`.

## 2. Organization Model (الهيكل التنظيمي): Supporting
- **المسؤولية:** شجرة قطاع ← إدارة ← قسم باستيراد CSV؛ ربط المستخدمين بالوحدات.
- **اللغة:** وحدة تنظيمية (Organization Unit)، قطاع (Sector)، إدارة (Department)، قسم (Section).
- **الكيانات:** `organization_unit`.
- **أحداث صادرة:** `OrgStructureImported`.
- **بناء:** نعم، صغير. لا محاكاة ولا Digital Twin (مؤجل).

## 3. Framework Catalog (كتالوج الإطار): Core
- **المسؤولية:** الإطار المرجعي للجائزة بإدخال مُهيكل يدوي: معيار ← معيار فرعي، الأوزان، متطلبات الأدلة، فترات النتائج المطلوبة، مالك المعيار. نسخ مُرقَّمة من الكتالوج.
- **اللغة:** إطار (Framework)، معيار (Criterion)، معيار فرعي (Sub-criterion)، متطلب دليل (Evidence Requirement)، فترة نتائج (Results Period)، وزن (Weight).
- **الكيانات:** `framework`، `framework_criterion`، `evidence_requirement`.
- **أحداث صادرة:** `FrameworkVersionPublished`، `CriterionOwnerAssigned`.
- **قيد:** لا استخراج آلي من دليل الجائزة (ADR-004).

## 4. Evidence Ledger (سجل الأدلة): Core
- **المسؤولية:** رفع الملفات وتخزينها بـ `sha256`، سلاسل المؤشرات بقيمها وفتراتها وخط الأساس، ربط كل دليل بمعيار فرعي، دورة الحالة (`draft` → `submitted` → `approved` | `rejected`)، فصل المهام (الرافع لا يعتمد).
- **اللغة:** دليل (Evidence Item)، سلسلة مؤشر (KPI Series)، قيمة مؤشر (KPI Value)، خط أساس (Baseline)، معتمِد (Approver).
- **الكيانات:** `evidence_item`، `kpi_series`، `kpi_value`، `stored_file`.
- **أحداث صادرة:** `EvidenceSubmitted`، `EvidenceApproved`، `EvidenceRejected`، `KpiSeriesUpdated`.
- **قيد:** كل `kpi_value` له `source_evidence_item_id`.

## 5. Readiness & Gap Engine (الجاهزية والفجوات): Core
- **المسؤولية:** حساب حتمي للتغطية الموزونة لكل معيار فرعي ومعيار، وقائمة الفجوات (دليل ناقص، فترة نتائج غير مكتملة، مؤشر بلا خط أساس، دليل غير معتمد). محرك الفجوات **الوحيد** في المنتج (ADR-004).
- **اللغة:** تغطية (Coverage)، فجوة (Gap)، نوع الفجوة (Gap Type)، لقطة مدخلات (Input Snapshot).
- **الكيانات:** `coverage_result`، `gap`.
- **أحداث واردة:** `EvidenceApproved`، `EvidenceRejected`، `KpiSeriesUpdated`، `FrameworkVersionPublished` (تُعلِّم النتيجة كقديمة).
- **أحداث صادرة:** `CoverageComputed`.
- **قيد:** `input_hash` و `output_hash`؛ المدخل نفسه = الناتج نفسه (A2).

## 6. Drafting & Quality (الصياغة والجودة): Core
- **المسؤولية:** خط المعالجة `draft → text_gate → provenance_check → human_review → approved`؛ بناء سياق الصياغة من الأدلة المعتمدة فقط؛ بوابة النص العربي؛ المدقق الرقمي؛ المراجعة والاعتماد؛ التصدير DOCX/PDF مع ملحق الأدلة.
- **اللغة:** مسودة قسم (Draft Section)، إسناد رقمي (Numeric Citation)، بوابة النص (Text Gate)، مراجعة (Review)، تصدير (Export).
- **الكيانات:** `draft_section`، `numeric_citation`، `review_decision`، `export_job`.
- **أحداث صادرة:** `DraftRequested`، `DraftGenerated`، `DraftRejectedByGate`، `DraftApproved`، `ExportGenerated`.
- **قيد:** وكيل الصياغة بلا أدوات؛ لا انتقال إلى `approved` دون `review_decision` بشري.

## 7. Model Gateway (بوابة النماذج): Generic
- **المسؤولية:** واجهة `generate()` موحدة، محولان (محلي OpenAI-compatible، مستضاف اختياري)، توجيه بالإعداد لكل نوع مهمة، منع `confidential`+ من المستضاف، فحص سقف التوكنز قبل الاستدعاء، المهلات، تسجيل كل استدعاء.
- **اللغة:** محول (Adapter)، نوع مهمة (Task Type)، سقف (Cap)، استدعاء (Invocation).
- **الكيانات:** `model_invocation`، `token_usage_monthly`.
- **أحداث صادرة:** `ModelInvoked`، `ModelUnavailable`، `TokenCapReached`.
- **بناء أم شراء:** طبقة رقيقة فوق HTTP؛ لا LiteLLM ولا Gateway خارجي في MVP `[افتراض: يكفي httpx]`.

## 8. Audit & Governance (التدقيق والحوكمة): Supporting
- **المسؤولية:** سجل تدقيق بسلسلة تجزئة وأداة تحقق؛ التحقق من الرخصة الموقعة (Ed25519) وحالة القراءة فقط؛ تطبيق جدول الاحتفاظ؛ تصدير المستأجر.
- **اللغة:** حدث تدقيق (Audit Event)، سلسلة (Chain)، رخصة (License Claims)، احتفاظ (Retention).
- **الكيانات:** `audit_event`، `license_state`، `retention_run`.
- **أحداث واردة:** كل الأحداث المهمة من النطاقات الأخرى.
- **أحداث صادرة:** `LicenseExpired`، `RetentionRunCompleted`، `AuditChainVerified`.

---

## ما ليس نطاقاً في MVP
Front-Office Concierge، BPR، ISO Pack، Digital Twin، R&D، Benchmarking، الموصلات الحية. كلها مؤجلة (ADR-000، `critical-evaluation.md` §5). عند إضافتها لاحقاً تصبح مصادر إشارات لمحرك الفجوات أو حزماً من Skill Manifest، لا نطاقات موازية.

## تعارضات مسجلة
| # | التعارض | الحالة |
|---|---|---|
| X1 | الرؤية تصف "نواة مشتركة 100%" بين المكتب الأمامي والخلفي؛ ADR-003 يتطلب عزل سياق الصياغة | محسوم لصالح العزل؛ المكتب الأمامي مؤجل |
| X2 | Prompt 0 السابق يطلب من الباني كتابة `docs/architecture/01–03` من الصفر | محسوم: الباني يتحقق من هذه الوثائق ويقترح تعديلاتها بـ PR، لا يعيد كتابتها |
