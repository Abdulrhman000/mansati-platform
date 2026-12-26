# 03 — عقود البيانات

JSON Schema draft 2020-12، ملف لكل كيان. العقد يحكم: كود الباني يتحقق من مطابقة الكيانات المُخزنة والمُعادة من الـ API لهذه المخططات في الاختبارات.

## تصنيف الحساسية لكل حقل
كل خاصية **في المستوى الأعلى** تحمل الوسم الإضافي `x-sensitivity` (كلمة توضيحية، يتجاهلها المُحقق). **الخصائص المتداخلة ترث وسم أبيها**، عدا البيانات الشخصية: أي حقل متداخل يحمل بيانات شخصية (بريد، أو عنوان IP، أو هاتف، أو هوية) يُوسم `personal` صراحة. كلا القاعدتين يفحصهما `tests/unit/test_contracts.py`. القيم:
| القيمة | المعنى |
|---|---|
| `public` | يمكن عرضه خارج الجهة |
| `internal` | داخلي للجهة |
| `confidential` | سري؛ يتبع تصنيف المستأجر ولا يصل إلى نموذج مستضاف إن كان المستأجر `confidential`+ |
| `personal` | بيانات شخصية؛ تخضع لجدول الاحتفاظ وإخفاء الهوية (ADR-005) |

## سياسة الإصدار
- كل مخطط له `$id` بالصيغة `urn:mansati:contracts:<name>:v<major>`، والإصدار الكامل بصيغة SemVer في `x-version` (رقمه الرئيسي يطابق `$id`). تغيير الوصف أو الوسوم فقط = PATCH.
- **الأرقام في القيود سقوف صلبة:** الحد الفعلي إعداد في `config/` (P-01) لا يتجاوز السقف.
- **تغيير متوافق (MINOR):** إضافة حقل اختياري، توسيع `enum` في الاستجابات فقط.
- **تغيير كاسر (MAJOR):** حذف حقل، تغيير نوع، جعل حقل إلزامياً، تضييق قيد. يتطلب ملف مخطط جديد (`v2`) وفترة دعم للإصدارين، و PR مستقلاً يراجعه الـ Consultant.
- `additionalProperties: false` في كل الكيانات لمنع الحقول غير الموثقة.

## الفهرس
| الملف | الكيان | النطاق |
|---|---|---|
| [organization-unit.schema.json](organization-unit.schema.json) | وحدة تنظيمية | Organization Model |
| [organization-position.schema.json](organization-position.schema.json) | وظيفة في وحدة بخط رفعها | Organization |
| [person-profile.schema.json](person-profile.schema.json) | شخص بوظيفته ومستواه القيادي (الاسم شخصي) | Organization |
| [organization-sop.schema.json](organization-sop.schema.json) | دليل إجراء بخطواته وتصنيفها و RACI (R واحد، A واحد على الأقل) وعلامات المراجعة | Organization |
| [lexicon-entry.schema.json](lexicon-entry.schema.json) | مدخل القاموس المؤسسي: مصطلح وتعريفه ومرادفاته | Organization |
| [lesson.schema.json](lesson.schema.json) | درس مستفاد بأسبابه ومصدره | Organization |
| [executive-persona.schema.json](executive-persona.schema.json) | الملف القيادي: تفضيلات صريحة (شخصية) | Organization |
| [framework-criterion.schema.json](framework-criterion.schema.json) | معيار أو معيار فرعي | Framework Catalog |
| [framework-pack-manifest.schema.json](framework-pack-manifest.schema.json) | بيان حزمة مرجعية: المصادر وبصماتها، والإصدار، وحالة الأوزان | Framework Catalog |
| [gap.schema.json](gap.schema.json) | فجوة بنوعها وشدتها وسجلات مصدرها | Readiness & Gap Engine |
| [evidence-item.schema.json](evidence-item.schema.json) | دليل | Evidence Ledger |
| [kpi-series.schema.json](kpi-series.schema.json) | سلسلة مؤشر بقيمها | Evidence Ledger |
| [coverage-result.schema.json](coverage-result.schema.json) | نتيجة التغطية والفجوات | Readiness & Gap Engine |
| [draft-section.schema.json](draft-section.schema.json) | مسودة قسم بإسناداتها | Drafting & Quality |
| [claim.schema.json](claim.schema.json) | ادعاء بأجزائه السبعة ودرجة إثباته وسجل قرارها | Drafting & Quality |
| [editorial-critique.schema.json](editorial-critique.schema.json) | ملاحظات الناقد التحريري العربي على نسخة مسودة، يقرر فيها إنسان | Drafting & Quality |
| [procedure.schema.json](procedure.schema.json) | إجراء محرك تصفير البيروقراطية بنسخة واحدة من خط أساسه، وكل رقم فيه بأساسه وثقته ومصدره | Zero-Bureaucracy Engine (C25) |
| [agent-charter.schema.json](agent-charter.schema.json) | ميثاق الوكيل من المصنع: الشخصية والخطوات والقيود والأبعاد بفئاتها والأسئلة | Agent Studio |
| [agent-team-plan.schema.json](agent-team-plan.schema.json) | خطة الفرقة: الأعضاء وسبب الاستدعاء والتشغيل الجاف والختم والقرارات | Agent Studio |
| [agent-spec-draft.schema.json](agent-spec-draft.schema.json) | مواصفة وكيل من مسار تحويل معتمد: كل حقل بمصدره أو كاتبه أو ناقص | Agent Studio |
| [justification-card.schema.json](justification-card.schema.json) | بطاقة تبرير القرار: لماذا، وكيف يخدمك، وأرقامها بأدلتها، وما ينقصها | C26، C27 |
| [roi-entry.schema.json](roi-entry.schema.json) | قيد دفتر القياس والعائد: رقم بأساسه ووسمه وسجل قراره وأدلته، وصافيه أو سبب غيابه | Measurement (C31) |
| [zb-ruleset.schema.json](zb-ruleset.schema.json) | نسخة قواعد الفرز لجهة: كل قيمة بأساسها ومصدرها، وحساب ملف الأداة إن استُوردت منه | Zero-Bureaucracy Engine (C25) |
| [proposal.schema.json](proposal.schema.json) | مقترح الاستشاري بسجل قراره وأدلته وقراراته البشرية | Advisor (C23) |
| [audit-event.schema.json](audit-event.schema.json) | حدث تدقيق | Audit & Governance |
| [domain-event.schema.json](domain-event.schema.json) | غلاف حدث نطاق (Outbox) | Audit & Governance (C18) |
| [license-claims.schema.json](license-claims.schema.json) | حمولة الرخصة الموقعة | Commercial (C11) |
| [policy-decision.schema.json](policy-decision.schema.json) | قرار سياسة في سجل القرارات | Policy (C21) |
| [model-invocation.schema.json](model-invocation.schema.json) | استدعاء نموذج | Model Gateway |
| [capability-entitlement.schema.json](capability-entitlement.schema.json) | الاستحقاقات من الرخصة (S1) | Policy & Capability |
| [skill-manifest.schema.json](skill-manifest.schema.json) | وصف المهارة الموسّع (S2) | Agent Registry & Skill Runtime |
| [agent-definition.schema.json](agent-definition.schema.json) | تعريف الوكيل (S9) | Agent Registry & Skill Runtime |
| [decision-record.schema.json](decision-record.schema.json) | نتيجة محرك حتمي (S4) | Engine Hub |
| [maturity-scorecard.schema.json](maturity-scorecard.schema.json) | بطاقة أداء الوكيل ودرجة النضج (C24) | Maturity & Promotion |
| [project.schema.json](project.schema.json) | مشروع بهدفه وأعضائه | Work (C39) |
| [task.schema.json](task.schema.json) | مهمة بطلبها ومالكها البشري ومنفذها وتبعياتها | Work (C39) |
| [run.schema.json](run.schema.json) | تشغيل مهمة بلقطة الوكيل ومستواه | Work (C39) |
| [run-step.schema.json](run-step.schema.json) | خطوة التشغيل بمراجع مداخلها ومخارجها | Work (C39) |
| [artifact.schema.json](artifact.schema.json) | مخرج تشغيل بنسخه وكتله، ولكل حكم مصدر أو وسم | Work (C39) |

## تحديث الركائز الخمس (2026-12-09، CR-001 و D02)
| العقد | الإصدار | التغيير | التوافق |
|---|---|---|---|
| `agent-definition` | 1.0.0 (جديد) | `supervisor_user_id` إلزامي (المشرف البشري)، و `maturity_level` إلزامي، و `maturity_score`، و `framework_refs`؛ `lens` micro/macro منذ V1.0؛ L3+ يتطلب `autonomy_mandate_ref` | عقد جديد لم يُنشر؛ لا مستهلك |
| `skill-manifest` | 1.0.0 (جديد) | `autonomy_max` محكوم بـ `maturity_level` بدل سقف L2 | عقد جديد لم يُنشر |
| `maturity-scorecard` | 1.0.0 (جديد) | الأبعاد الخمسة، والدرجة، والمستوى المؤهل، وسجل القرار | جديد |
| `framework-criterion` | 1.2.0 | `framework_type` يضيف `star_rating` و `zero_bureaucracy` و `custom`؛ `star_scale` إلزامية لتصنيف النجوم | MINOR: توسيع enum وحقل اختياري |
| `evidence-item` | 1.1.0 | `media_type` يقبل EML و MSG و PNG و JPEG و WEBP؛ `parent_evidence_id`؛ `extracted_metadata` | MINOR: توسيع enum وحقول اختيارية |
| `audit-event` | 1.1.0 | أحداث المشرف والنضج والترقية واستخراج البيانات الوصفية | MINOR: توسيع enum |
| `audit-event` | 1.2.0 | أحداث الهوية: `tenant.created`، و `user.updated`، و `user.disabled`، و `user.password_changed`، و `auth.mfa_enrolled`، و `auth.mfa_reset`، و `auth.session_revoked` (T-006) | MINOR: توسيع enum |
| `audit-event` | 1.3.0 | الدعوات: `user.invitation_issued`، و `user.invitation_accepted`، و `user.invitation_revoked`؛ المفاتيح: `key.data_key_created`، و `key.rotated` (T-021، T-022) | MINOR: توسيع enum |
| `audit-event` | 1.4.0 | إعداد SSO: `sso.provider_created`، و `sso.provider_updated`، و `sso.provider_disabled` (تفاصيلها أسماء الحقول المتغيرة، لا السر) (T-019) | MINOR: توسيع enum |
| `audit-event` | 1.5.0 | المهام: `job.dead_lettered`، و `job.schedule_created`، و `job.schedule_updated` (T-008) | MINOR: توسيع enum |
| `audit-event` | 1.6.0 | `model.blocked_by_g2` (T-009) | MINOR: توسيع enum |
| `audit-event` | 1.7.0 | `model.guardrail_refused` (T-025) | MINOR: توسيع enum |
| `domain-event` | 1.0.0 (جديد) | غلاف حدث النطاق: `seq` لكل مستأجر، و `aggregate`، و `actor`، و `causation_id`، و `payload` مشفرة في التخزين (T-013) | عقد جديد |
| `audit-event` | 1.8.0 | `event.delivery_dead_lettered` و `event.cursor_reset` (T-013) | MINOR: توسيع enum |
| `audit-event` | 1.9.0 | `capability.updated`، و `capability.threshold_activated`، و `tenant.settings_updated` (T-014) | MINOR: توسيع enum |
| `audit-event` | 1.10.0 | `engine.decision_recorded` (T-015): التفاصيل المحرك والإصدار والبصمتان والمُطلِق، بلا مدخلات ولا مخرجات | MINOR: توسيع enum |
| `audit-event` | 1.11.0 | `connector.file_imported` و `connector.file_rejected` (T-016): بصمة ونوع وحجم وعمق، بلا اسم ملف ولا محتوى | MINOR: توسيع enum |
| `audit-event` | 1.12.0 | `agent.registered`، و `agent.deployed`، و `agent.suspended`، و `agent.retired`، و `agent.load_rejected` (T-017) | MINOR: توسيع enum |
| `audit-event` | 1.13.0 | `policy.engine_unavailable` (T-018): رمز السبب والإجراء المرفوض؛ يكتبه فحص صحة دوري في العامل لا كل قرار | MINOR: توسيع enum |
| `audit-event` | 1.14.0 | `audit.exported` (T-020): المدى والعدد وآخر بصمة وبصمة الأسطر ورأس السلسلة ومعرّف المفتاح | MINOR: توسيع enum |
| `audit-event` | 1.15.0 | `audit.personal_read` (T-026a، Q-198): العدد والمدى وأسماء الفلاتر فقط، بلا قيمها | MINOR: توسيع enum |
| `draft-section` | 1.1.0 | حقول بوابة النص الاختيارية: `pack_rule_id` و `category` و `end_offset` و `alternative_ar` و `needs_review`، و `review_rule_ids` (T-109) | MINOR: حقول اختيارية |
| `audit-event` | 1.16.0 | `org.import_rejected` (T-101): الرمز وعدد الأخطاء والبصمة، بلا اسم ملف ولا محتوى | MINOR: توسيع enum |
| `organization-position` | 1.0.0 | جديد (T-101) | — |
| `person-profile` | 1.0.0 | جديد (T-101) | — |
| `organization-unit` | 1.2.0 | وصف `mandates` و `sop_refs`: V1.0 لا V1.1 (DS-02.R001، T-102) | PATCH: وصف فقط |
| `organization-unit` | 1.3.0 | `status` اختياري (`active`/`inactive`) للوحدة المنحلة (Q-237، T-101-cont) | MINOR: حقل اختياري |
| `organization-sop` | 1.0.0 | جديد: شكل `GET /org/sops/{id}` (Q-253، T-101-cont) | — |
| `audit-event` | 1.17.0 | `org.personal_read`، و `org.mandate_saved`، و `org.sop_saved`، و `org.raci_saved` (T-101-cont) | MINOR: توسيع enum |
| `framework-criterion` | 1.3.0 | `kind` يشمل المحور والمتطلب والمسرّع والنتيجة؛ حقول `title_en` و `parent_code` و `ordinal` و `llm_assisted` و `review_status` و `rubric` (T-104) | MINOR: توسيع enum وحقول اختيارية |
| `audit-event` | 1.18.0 | `framework.created`، و `framework.version_created`، و `framework.draft_updated`، و `framework.imported`، و `framework.import_rejected`، و `framework.extracted`، و `framework.node_reviewed` (T-104) | MINOR: توسيع enum |
| `audit-event` | 1.19.0 | `evidence.created`، و `evidence.locked`، و `evidence.replaced`، و `evidence.personal_read` (T-106) | MINOR: توسيع enum |
| `evidence-item` | 1.4.0 | `unit_id` و `replaces_id` و `superseded_by` اختيارية (نطاق الإدارة وسلسلة الاستبدال المُدقَّق، X-11، T-106) | MINOR: حقول اختيارية |
| `audit-event` | 1.20.0 | `org.write_rejected` (T-101-cont2، Q-256)، و `framework.publish_rejected`، و `framework.extraction_queued`، و `framework.extraction_failed` (T-104-cont، Q-260، Q-263) | MINOR: توسيع enum |
| `audit-event` | 1.21.0 | `evidence.unlocked`، و `evidence.carried`، و `evidence.review_confirmed` (T-106-cont، Q-275، Q-277) | MINOR: توسيع enum |
| `framework-criterion` | 1.5.0 | اختياريان في `rubric`: `dimensions` (تجميع الخصائص في أبعاد) و `formula` (`multiplier × Σ(الوزن × الدرجة) ÷ divisor` ومقياس الدرجة) (Q-272، T-105-cont) | MINOR: حقول اختيارية |
| `framework-pack-manifest` | 1.0.0 (جديد) | بيان الحزمة المرجعية (Q-272، T-105-cont) | عقد جديد |
| `gap` | 1.0.0 (جديد) | فجوة حتمية بنوعها وشدتها وسجلات مصدرها ومعرّف ثابت، ومنها الأنواع الأربعة في CR-004 (T-108) | عقد جديد |
| `coverage-result` | 1.1.0 | `null` لغير المقاس، و `decision_record_id` و `coverage` الكلية، و `code` و `evidence_item_ids` و `gaps` للمعيار، و `gap_id` و `period` للفجوة، و `requirement_id` اختياري، وأنواع الفجوات كعقد `gap` (T-108، Q-284). `null` تغيير لقارئ يفترض رقماً دائماً؛ لا مستهلك خارجي بعد | MINOR: حقول اختيارية وتوسيع |
| `audit-event` | 1.22.0 | `gap.detected`، و `gap.practice_linked`، و `gap.practice_unlinked` (T-108) | MINOR: توسيع enum |
| `lexicon-entry` | 1.0.0 (جديد) | مصطلح مؤسسي معتمد بتعريفه ومرادفاته (T-103) | عقد جديد |
| `lesson` | 1.0.0 (جديد) | درس مستفاد بنتيجته وأسبابه ومصدره (T-103) | عقد جديد |
| `executive-persona` | 1.0.0 (جديد) | تفضيلات قراءة صريحة لقيادي، وافق عليها صاحبها أو مكتبه (T-103) | عقد جديد |
| `audit-event` | 1.23.0 | `org.lexicon_saved`، و `org.lexicon_decided`، و `org.lesson_saved`، و `org.lesson_decided`، و `org.persona_saved`، و `org.persona_decided` (T-103) | MINOR: توسيع enum |
| `claim` | 1.0.0 | عقد جديد: سجل الادعاء بسبعة أجزاء وخمس درجات إثبات (T-111، CR-004 البند 3) | جديد |
| `draft-section` | 1.3.0 | السجل والموقف وإصدار المصفوفة ونوع المستند، ونسخة الإطار، و `summary_ar` و `reasoning_steps` و `claim_ids` و `sentences`، و `flags` و `invalidated` و `revision` (T-111) | MINOR: حقول اختيارية |
| `audit-event` | 1.24.0 | `draft.invalidated` (T-111، Q-285) | MINOR: توسيع enum |
| `agent-charter` | 1.0.0 | عقد جديد: ميثاق الوكيل من المصنع (C22، T-114) | جديد |
| `agent-team-plan` | 1.0.0 | عقد جديد: خطة الفرقة و `invocation_reason` وتقرير التشغيل الجاف والختم والقرارات (C22، T-114) | جديد |
| `audit-event` | 1.25.0 | 12 إجراء `studio.*` (T-114) | MINOR: توسيع enum |
| `proposal` | 1.0.0 | عقد جديد: إنذار الرادار ونتيجة المهارة بسجل قرارهما وأدلتهما وقراراتهما البشرية (C23، T-115) | جديد |
| `audit-event` | 1.26.0 | 3 إجراءات `advisor.*` (T-115) | MINOR: توسيع enum |
| `gap` | 1.1.0 | اختياري: `suspended_evidence_ids` (أدلة موقوفة للمراجعة سبّبت الفجوة، Q-298، T-106-cont3) | MINOR: حقل اختياري |
| `model-invocation` | 1.3.0 | `task_type` يضيف `agent_charter` (T-114) | MINOR: توسيع enum |
| `model-invocation` | 1.2.0 | `task_type` يضيف `framework_extraction` (استخراج بنية إطار من وثيقة عبر طابور المهام، T-104-cont، Q-263) | MINOR: توسيع enum |
| `draft-section` | 1.2.0 | اختياريان: `market` (`ae`/`sa`، سوق المستأجر الذي فُحص به النص، Q-242) و `ruleset_version` (T-109-cont2) | MINOR: حقول اختيارية |
| `framework-criterion` | 1.4.0 | اختياريان: `intent_ar` (نية المعيار) و `obligation` (`mandatory`/`advisory`/null، والغائب يُعامل إلزامياً) (CR-004 البند 2، قبل T-108) | MINOR: حقول اختيارية |
| `kpi-series` | 1.1.0 | اختياري: `methodology` (`formula_ar` و `source_ar` إلزاميان داخله، و `scope_ar` و `sample_ar` و `owner_unit_id`) (CR-004 البند 2، قبل T-108) | MINOR: حقل اختياري |
| `policy-decision` | 1.0.0 (جديد) | سجل قرارات السياسة (C21، T-018-cont): معرّفات ورموز وبصمة المدخل فقط | عقد جديد |
| `evidence-item` | 1.2.0 | PPTX في `media_type`؛ شكلا `document` و `table` في `extracted_metadata` (T-016) | MINOR: توسيع enum و oneOf |
| `evidence-item` | 1.3.0 | اختيارية: `has_body` و `attachments_not_extracted` في `email`، و `encoding` في `table` (T-016-cont) | MINOR: حقول اختيارية |
| `capability-entitlement` | 1.1.0 | `tier_catalog_version` اختياري؛ `activation` يضيف `lean` (C15) ويهجر `always`؛ تصحيح وصف `tier` بعد D01 (T-014) | MINOR: حقل اختياري وتوسيع enum |
| `license-claims` | 1.0.0 (جديد) | غلاف التثبيت (`installation_id`، و `environment`، و `issued_at`، و `valid_from`) والاستحقاق متداخلاً بـ `$ref` (Q-56) | عقد جديد |
| `skill-manifest` | 1.1.0 | `register` يضيف قيم C26: `top_leadership`، و `department_head`، و `executive_staff`، و `customer`؛ القيم الثلاث القديمة مهجورة (T-010) | MINOR: توسيع enum |
| `model-invocation` | 1.1.0 | فئات المحولات الأربع (`local`، و `sovereign_private`، و `hosted_public`، و `mock`)؛ الحالة `blocked_by_g2`؛ `task_type` يضيف `g2_evaluation`؛ حقول اختيارية: `adapter_name`، و `reasoning_effort`، و `max_tokens`، و `cost`، و `currency`، و `department_id`، و `capability`؛ قاعدة التصنيف تشمل `hosted_public` و `mock` (T-009) | MINOR: توسيع enum وحقول اختيارية |
| `framework-criterion` | 1.6.0 | `weight` يقبل `null` (المصدر لم ينشر وزناً، وليس صفراً) في البند ومتطلب الدليل، و `weight_source` اختياري: المرجع والإصدار والصفحة (T-105-cont2، Q-306) | توسيع نوع: قارئ يفترض `weight` نصاً دائماً يجب أن يعالج `null`؛ لا مستهلك خارجي بعد |
| `framework-pack-manifest` | 1.1.0 | `references` و `rule_sources` و `clause_pages` و `edition_status` (T-105-cont2) | MINOR: حقول اختيارية |
| `coverage-result` | 1.2.0 | `basis` و `covered_criteria` و `measured_criteria`؛ `coverage` بقيمة `null` مع `basis = unweighted` تعني مقاساً بلا نسبة (T-105-cont2) | MINOR: حقول اختيارية |
| `audit-event` | 1.29.0 | `framework.clause_status_set` (T-105-cont2)؛ الرقمان 1.27.0 و 1.28.0 حُجزا ولم يُستعملا | MINOR: توسيع enum |
| `audit-event` | 1.30.0 | `evidence.conflict_opened` و `evidence.conflict_resolved` (T-116-cont) | MINOR: توسيع enum |
| `audit-event` | 1.31.0 | `gap.practice_rejected` و `gap.kpi_assessed` (T-108-cont2) | MINOR: توسيع enum |
| `gap` | 1.2.0 | `suggestion` اختياري: يميز بنداً اقترحته المطابقة لممارسة عن مكان مؤكد (T-108-cont2، Q-300) | MINOR: حقل اختياري |
| `kpi-series` | 1.2.0 | `methodology.frequency` اختياري: دورية القياس (T-108-cont2، Q-307) | MINOR: حقل اختياري |
| `audit-event` | 1.32.0 | `framework.reference_reviewed` و `framework.reference_decided` (T-119) | MINOR: توسيع enum |
| `agent-team-plan` | 1.1.0 | `members[].references`، و `advisory_specialist` في سبب الاستدعاء (T-119) | MINOR: حقل اختياري وتوسيع enum |
| `audit-event` | 1.33.0 | `export.generated` (T-113) | MINOR: توسيع enum |
| `audit-event` | 1.34.0 | `library.searched` (T-120) | MINOR: توسيع enum |
| `gap` | 1.1.1 | وصف `suspended_evidence_ids` يشمل الدليل المجمّد لتعارض رقمه (T-116-cont) | PATCH: وصف فقط |
| `editorial-critique` | 1.0.0 (جديد) | ملاحظات الناقد التحريري العربي على نسخة مسودة، يقرر فيها إنسان (T-112) | عقد جديد |
| `model-invocation` | 1.4.0 | `task_type` يضيف `editorial_critique` (T-112) | MINOR: توسيع enum |
| `audit-event` | 1.35.0 | `draft.critiqued` (T-112) | MINOR: توسيع enum |
| `audit-event` | 1.36.0 | `zb.procedure_saved` و `zb.baseline_frozen` و `zb.write_rejected` (T-201) | MINOR: توسيع enum |
| `procedure` | 1.0.0 (جديد) | إجراء محرك التصفير بنسخة من خط أساسه، وكل رقم بأساسه وثقته (T-201) | عقد جديد |
| `audit-event` | 1.38.0 | `zb.ruleset_saved` و `zb.ruleset_approved` و `zb.triaged` و `zb.decision_approved` و `zb.decision_rejected` و `zb.portfolio_ranked` (T-202) | MINOR: توسيع enum |
| `procedure` | 1.1.0 | `performer` و `performer_ar` لكل خطوة، بـ `unspecified` لما قبلها (T-202، Q-328 البند 9) | MINOR: حقلان اختياريان |
| `audit-event` | 1.39.0 | `roi.reference_saved` و `roi.reference_approved` و `roi.reference_rejected` و `roi.evidence_linked` و `roi.entry_recorded` و `roi.entry_approved` و `roi.entry_rejected` و `roi.entry_withdrawn` و `roi.write_rejected` (T-205) | MINOR: توسيع enum |
| `audit-event` | 1.40.0 | `roi.series_linked` و `roi.series_approved` و `roi.series_rejected` و `roi.series_withdrawn` (T-205-cont) | MINOR: توسيع enum |
| `audit-event` | 1.41.0 | `org.position_link_saved` و `org.position_link_decided` و `org.position_ending_saved` و `org.position_ending_decided` (T-202-cont) | MINOR: توسيع enum |
| `agent-spec-draft` | 1.0.0 | عقد جديد: مواصفة وكيل من مسار تحويل معتمد، بمصدر كل حقل ونواقصه وقِدمها (T-204) | جديد |
| `agent-team-plan` | 1.2.0 | `source` يقبل `agent_spec`، و `approved_handoff` في سبب الاستدعاء، و `spec` اختياري (T-204) | MINOR: حقل اختياري وتوسيع enum |
| `audit-event` | 1.42.0 | `maturity.policy_saved` و `maturity.policy_approved` و `maturity.delegation_recorded` و `maturity.promotion_reviewed` و `maturity.notice_raised` و `maturity.notice_decided` و `maturity.write_rejected` (T-208) | MINOR: توسيع enum |
| `maturity-scorecard` | 2.0.0 | بعد غير مقيس بسببه لا بصفر، وسجلات كل رقم، ونسخة السياسة، والبصمتان (T-208) | MAJOR: الأبعاد كائنات، و `weights_version` صار `policy_version` |
| `model-invocation` | 1.5.0 | `agent_id` و `procedure_id` حين يعرفهما المستدعي؛ غيابهما = غير مربوط (T-205-cost) | MINOR: حقلان اختياريان |
| `audit-event` | 1.43.0 | `roi.net_saving_recorded` (T-205-cost) | MINOR: توسيع enum |
| `audit-event` | 1.44.0 | `register.matrix_saved` و `register.matrix_approved` و `register.write_rejected` (T-206) | MINOR: توسيع enum |
| `draft-section` | 1.4.0 | `register_matrix_source`: مصفوفة المنصة أو الجهة (T-207، Q-338 البند 2) | MINOR: حقل اختياري |
| `justification-card` | 1.0.0 | عقد جديد: بطاقة تبرير القرار، وكل رقم فيها بدليل، والناقص بسببه (T-207، Q-338 البند 3) | جديد |
| `audit-event` | 1.44.1 | حذف تكرار `export.generated` من enum (T-207) | PATCH: لا قيمة تُقبل أو تُرفض بخلاف ما قبله |
| `audit-event` | 1.45.0 | `roi.no_model_stated` و `roi.no_model_approved` و `roi.no_model_rejected` و `roi.no_model_withdrawn` (T-207-cont) | MINOR: توسيع enum |
| `zb-ruleset` | 1.0.0 | عقد جديد: نسخة قواعد الفرز وحساب استيرادها (T-203، Q-342) | جديد |
| `audit-event` | 1.46.0 | `maturity.delegation_withdrawn`: سحب تفويض L3 أو L4 بسبب مكتوب (T-208-cont) | MINOR: توسيع enum |
| `roi-entry` | 1.0.0 | عقد جديد: قيد الدفتر كما تعيده الواجهة (T-207-cont) | جديد |
| `audit-event` | 1.47.0 | `rnd.policy_saved` و `rnd.policy_approved` و `rnd.scan_run` و `rnd.study_opened` و `rnd.study_assessed`: إشارات البحث والتطوير ودراساتها (T-209) | MINOR: توسيع enum |
| `audit-event` | 1.48.0 | `rnd.build_requested` و `rnd.study_closed` و `advisor.proposals_closed` (T-209-cont) | MINOR: توسيع enum |
| `agent-team-plan` | 1.3.0 | `source` وسبب الاستدعاء يقبلان `rnd_study`، و `study` اختياري: رابط المسودة بدراستها وسجلات قرارها (T-209-cont) | MINOR: توسيع enum وحقل اختياري |
| `proposal` | 1.1.0 | `status` يقبل `closed` لبند حُذف، و `framework_change` اختياري (T-209-cont) | MINOR: توسيع enum وحقل اختياري؛ ومن يعد كل ما ليس `open` قراراً بشرياً يستثني `closed` |
| `audit-event` | 1.49.0 | `audit.siem_delivered` و `audit.siem_failed` و `audit.siem_destination_saved` و `audit.siem_destination_approved` و `audit.siem_switched` (T-210، CR-003) | MINOR: توسيع enum |
| `audit-event` | 1.50.0 | `backup.created` و `backup.restored` (T-213، ADR-005) | MINOR: توسيع enum |
| `audit-event` | 1.51.0 | ثمانية أحداث للاحتفاظ والحجز القانوني والحذف (T-213-cont، ADR-005) | MINOR: توسيع enum |
| `agent-team-plan` | 1.4.0 | `proposal.message_ar` و `proposal.retry_at` اختياريان: حال انتظار النموذج (T-214-cont) | MINOR: حقلان اختياريان |
| `audit-event` | 1.52.0 | `tenant.exit_requested` و `tenant.exit_approved` و `tenant.exit_withdrawn` و `tenant.data_erased` و `tenant.deletion_certified` (T-213-cont) | MINOR: توسيع enum |
| `project` | 1.0.0 | عقد جديد: مشروع باسمه وهدفه وأعضائه (السياق 27، T-420) | جديد |
| `task` | 1.0.0 | عقد جديد: مهمة بطلبها ومالكها البشري ومنفذها وتبعياتها (السياق 27، T-420) | جديد |
| `audit-event` | 1.53.0 | `project.created` و `project.updated` و `project.status_changed` و `project.member_changed` و `task.created` و `task.updated` و `task.status_changed` (T-420) | MINOR: توسيع enum |
| `audit-event` | 1.54.0 | `source.created` و `source.scan_started` و `source.scan_completed` و `source.scan_failed`: مصدر المجلد المحلي وجرده (T-410) | MINOR: توسيع enum |
| `run` | 1.0.0 | عقد جديد: تشغيل مهمة بلقطة الوكيل ومستواه، ومحتوى اللقطة (السياق 27، T-421) | جديد |
| `run-step` | 1.0.0 | عقد جديد: خطوة التشغيل بمراجع مداخلها ومخارجها وبصماتها (السياق 27، T-421) | جديد |
| `audit-event` | 1.55.0 | `run.started` و `run.refused` و `run.finished` (T-421) | MINOR: توسيع enum |
| `audit-event` | 1.56.0 | `project.source_linked` و `project.source_unlinked`: ربط المصدر بالمشروع وفكه (T-410) | MINOR: توسيع enum |
| `run` | 1.1.0 | `stop_request` و `waits`: طلب الوقف، وأسئلة الخطوات لإنسان وأجوبتها (T-437) | MINOR: حقلان اختياريان |
| `audit-event` | 1.57.0 | `run.paused` و `run.resumed` و `run.wait_opened` و `run.wait_answered` و `run.wait_overdue` (T-437) | MINOR: توسيع enum |
| `audit-event` | 1.58.0 | `project.member_looked_up`: البحث عن شخص لإضافته إلى مشروع (T-430) | MINOR: توسيع enum |
| `audit-event` | 1.59.0 | `source.file_excluded` و `source.file_included`: استبعاد ملف من القراءة وإعادته (T-411) | MINOR: توسيع enum |
| `artifact` | 1.0.0 | عقد جديد: مخرج تشغيل بنسخه وكتله، ولكل حكم مصدر أو وسم (السياق 27، T-426). يُجرَّب على قالب عرض (X-05) قبل تثبيته | جديد |
| `audit-event` | 1.60.0 | `artifact.version_written` (T-426) | MINOR: توسيع enum |
| `run` | 1.2.0 | `autonomy.meaning_ar`: معنى المستوى الفعلي بجملة، ورموز توقف جديدة في الوصف (T-435) | MINOR: حقل اختياري |
| `run-step` | 1.1.0 | `needs` وحالة `skipped`: خطوة تُركت لأنها فوق مستوى التشغيل (T-435) | MINOR: حقل اختياري وتوسيع enum |

لا كود يستهلك هذه العقود بعد (المرحلة 0 لم تبدأ)، فلا فترة دعم لإصدارين.

## سجل أنواع الأحداث الداخلية (`domain-event`)
كل نوع حدث يُنشر في الصندوق الصادر (C10، DS-10.R003) يُسجَّل هنا باسمه ونسخته وحمولته. الحمولة معرّفات وأعداد فقط، بلا بيانات شخصية.

| النوع | النسخة | المُصدِر | الحمولة |
|---|---|---|---|
| `org.graph_changed` | 1 | C2 (T-102، T-101-cont)، عند أي تغيير فعلي في الهيكل أو الاختصاصات أو الإجراءات أو RACI، باستيراد أو بواجهة كتابة | معرّفات العقد المتغيرة وأعدادها (ومنها `counts.<الكيان>.removed` اختيارياً)، و `raci_marked`، و `file_id` (فارغ لواجهات الكتابة) |
| `framework.published` | 1 | C3 (T-104-cont)، في معاملة النشر نفسها عند نشر نسخة إطار بإنسان غير محرريها؛ مستهلكاه C24 (إشارة فروق الأطر، T-209) و C4 (نقل الأدلة بالرمز، T-106-cont) | `framework_id` و `framework_code` و `framework_type` و `version_id` و `version_no` و `previous_version_no` (أو null لأول نشر) و `content_sha256` و `nodes` (العدد)؛ بلا عناوين ولا نصوص ولا أسماء أشخاص |
| `gap.run_completed` | 1 | C5 (T-115)، في معاملة `gap.run` نفسها؛ مستهلكه C23 (رادار الفجوات) | `framework_id` و `version_id` و `run_id` و `gap_record_id` و `watch_record_id` (أو null) و `gaps` و `warnings` |
| `evidence.conflict_opened` | 1 | C4 (T-116-cont)، في معاملة ما كشف التعارض (اعتماد سلسلة، أو قرار، أو مدخل قاموس)؛ بلا مستهلك بعد (تنبيه الشاشات T-117) | `conflict_id` و `unit_ids` و `evidence_ids` و `outcome` (null) |
| `evidence.conflict_resolved` | 1 | C4 (T-116-cont)، في معاملة القرار نفسها؛ بلا مستهلك بعد | `conflict_id` و `unit_ids` و `evidence_ids` و `outcome` (`merge` أو `rename`) |

## عقود الإصدارات اللاحقة
العقود أعلاه تحمل حقولاً اختيارية للإصدارات اللاحقة. مثال ذلك: `mandates` في الوحدة التنظيمية، و `framework_type` في البند، و `perimeter` في المهارة. إضافة هذه الحقول تغيير MINOR لا يكسر V1.0. الكيانات الجديدة في V1.1 فما بعد (RACI، الموصل، حدث القناة، سجل العائد، جلسة المتعامل) تُكتب مخططاتها في أول PR من إصدارها، وتشير إلى المنفذ الذي تدخل منه حسب [سجل المساءلة](../00-scope-accountability-ledger.md) §3.

## OpenAPI
المرحلة 0 تولّد `openapi.yaml` من FastAPI وتحفظه في المستودع؛ اختبار CI يفشل إن تغير دون تحديث الملف. مخططات الطلب والاستجابة تشير (`$ref`) إلى هذه الملفات.
