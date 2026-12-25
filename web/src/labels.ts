/** أسماء العرض العربية لقيم العقود. قيمة لا اسم لها تظهر كما هي ولا تُخفى. */
import type { EvidenceEntry } from "./api/excellence";

type Labels = Readonly<Record<string, string>>;

export const labelOf = (labels: Labels, value: string): string => labels[value] ?? value;

/** أغراض سجل المراجع (``app/framework/registry.py``: ``PURPOSES``). */
export const PURPOSES: Labels = {
  award_assessment: "تقييم الجائزة",
  benchmarking: "المقارنة المعيارية",
  channel_rating: "تصنيف قنوات الخدمة",
  context: "السياق",
  data_governance: "حوكمة البيانات",
  influence_explanation: "شرح التأثير",
  innovation: "الابتكار",
  internal_award_design: "تصميم جائزة داخلية",
  kpi_quality: "جودة المؤشر",
  quality_management: "إدارة الجودة",
  service_improvement: "تطوير الخدمات",
  zero_bureaucracy: "تصفير البيروقراطية",
};

export const EVIDENCE_STATUS: Labels = {
  draft: "مسودة",
  submitted: "ينتظر البت",
  approved: "معتمد",
  rejected: "مرفوض",
};

export const EVIDENCE_KIND: Labels = { file: "ملف", kpi_series: "مؤشر" };

/** لماذا ينتظر الدليل المراجعة (``review[].reason``). */
export const REVIEW_REASONS: Labels = {
  changed: "تغيّر نص البند أو متطلباته في نسخة الإطار الجديدة",
  removed: "حُذف البند من نسخة الإطار الجديدة",
  moved: "انتقل البند إلى معيار آخر في نسخة الإطار الجديدة",
  source_replaced: "حل بديل محل الدليل الأصل الذي رُبط منه",
};

export const NODE_FIELDS: Labels = {
  title_ar: "العنوان",
  title_en: "العنوان بالإنجليزية",
  intent_ar: "نية المعيار",
  evidence: "متطلبات الأدلة",
  results_periods: "فترات النتائج",
  obligation: "الإلزام",
  weight: "الوزن",
  weight_source: "مصدر الوزن",
  weight_reference: "مرجع الوزن",
  weight_edition: "طبعة مرجع الوزن",
  weight_page: "صفحة الوزن",
  clause_ref: "رقم البند في المصدر",
  ordinal: "الترتيب",
  rubric: "مسطرة التقييم",
  kind: "نوع البند",
  parent_code: "البند الأعلى",
};

export const NODE_KINDS: Labels = {
  dimension: "محور",
  criterion: "معيار",
  subcriterion: "معيار فرعي",
  requirement: "متطلب",
  accelerator: "مسرّع",
  outcome: "نتيجة",
};

export const OBLIGATIONS: Labels = { mandatory: "إلزامي", advisory: "إرشادي" };

export const FRAMEWORK_TYPES: Labels = {
  award: "جائزة",
  internal_award: "جائزة داخلية",
  star_rating: "تصنيف نجوم",
  zero_bureaucracy: "تصفير البيروقراطية",
  iso_standard: "معيار أيزو",
  methodology: "منهجية",
  custom: "مخصص",
};

export const VERSION_STATUS: Labels = { draft: "مسودة لم تُنشر", published: "منشورة" };

export const VERSION_ORIGIN: Labels = {
  manual: "إدخال يدوي",
  copy: "نسخة من سابقتها",
  xlsx: "ملف Excel",
  document: "اقتراح نموذج من وثيقة",
  pack: "حزمة مرجعية",
};

/** ملاحظات تقرير تدقيق أيزو كما في ``app/reports/export`` (Q-308). */
export const FINDING_CATEGORIES: Labels = { A: "ملاحظة رئيسية", B: "ملاحظة فرعية", C: "توصية" };

export const FINDING_FIELDS = {
  statement_ar: "الملاحظة",
  cause_ar: "السبب",
  correction_ar: "التصحيح",
  corrective_action_ar: "الإجراء التصحيحي",
};

export const KPI_UNITS: Labels = {
  percent: "نسبة مئوية",
  count: "عدد",
  days: "يوم",
  hours: "ساعة",
  currency: "عملة",
  score: "درجة",
  ratio: "نسبة",
};

export const KPI_DIRECTIONS: Labels = { higher_is_better: "الأعلى أفضل", lower_is_better: "الأقل أفضل" };

export const FREQUENCIES: Labels = {
  monthly: "شهري",
  quarterly: "ربعي",
  semiannual: "نصف سنوي",
  annual: "سنوي",
};

export const SEVERITY: Labels = { high: "عالية", medium: "متوسطة", low: "منخفضة" };

export const GAP_TYPES: Labels = {
  missing_evidence: "دليل مطلوب لم يُقدَّم",
  unapproved_evidence: "دليل مقدَّم لم يُعتمد بعد",
  incomplete_results_period: "فترة نتائج ناقصة",
  kpi_without_baseline: "مؤشر بلا خط أساس",
  kpi_without_methodology: "مؤشر بلا منهجية قياس موثقة",
  undocumented_practice: "ممارسة غير موثقة",
  partial_practice: "ممارسة مثبتة جزئياً",
  unsupported_claim: "ادعاء بلا سند معتمد",
  existence_without_effectiveness: "ممارسة قائمة لم تثبت فاعليتها",
  maturity_below_target: "نضج دون المستهدف",
  capability_missing: "قدرة ناقصة",
  risk_above_threshold: "خطر فوق الحد",
};

/** أساس الرقم في غرفة القيادة: التقدير لا يظهر مقيساً. */
export const BASES: Labels = { measured: "مقيس", estimated: "تقدير", count: "عدد", ratio: "نسبة" };
export const NOT_COUNTED: Labels = {
  pending: "قيود تنتظر الاعتماد، لا تُحتسب",
  lapsed: "قيود معتمدة توقف احتسابها",
  partial: "قيود تتجاوز حدّي المدة، لا تُجزّأ",
};

/** أرقام بطاقة الوكيل (``GET /agents/{id}/performance``) ولماذا لا يظهر رقم. */
export const AGENT_FIGURES: Labels = {
  runs: "التشغيلات",
  runs_with_violations: "تشغيلات بمخالفة",
  proposals: "المقترحات",
  reviewed: "مقترحات راجعها إنسان",
  accepted: "مقترحات قُبلت",
  service_level: "مستوى الخدمة",
  tokens: "التوكنز",
  impact: "الوفر المقيس بالساعات",
};
export const AGENT_REASONS: Labels = {
  no_records: "لا سجلات في الفترة",
  no_time_records: "لا سجلات زمن تنفيذ",
  not_linked: "لا سجل مربوطاً بالوكيل",
  usage_unknown: "الاستدعاءات لم تُبلغ استهلاكها",
  not_permitted: "قيد خارج ما تقرؤه، فلا يُعرض مجموع ناقص",
};
/** أرقام دراسات البحث والتطوير لكل وكيل (``GET /rnd/agents/{id}/figures``). */
export const STUDY_FIGURES: Labels = {
  found: "إشارات رُصدت",
  proposed: "مقترحات بناء",
  implemented: "مقترحات نُفّذت",
  proven: "أثر ثبت بالقياس",
};
export const STUDY_STATUS: Labels = {
  open: "مفتوحة تنتظر حساب الأثر",
  passed: "اجتازت الأثر الصافي",
  dropped: "ساقطة",
  closed: "مغلقة",
};
/** مدخلات الأثر الصافي ووحداتها كما في محركه (``roi.net_institutional``). */
export const IMPACT_COMPONENTS: Labels = {
  time_saved: "الوقت الموفر",
  cost_saved: "التكلفة الموفرة",
  sla_gain: "كسب مستوى الخدمة",
  friction: "الاحتكاك عبر الوحدات",
  compliance_risk: "مخاطر الامتثال",
  execution_cost: "كلفة التنفيذ",
};
export const IMPACT_UNITS: Labels = { hours: "ساعة", amount: "مبلغ بالعملة أعلاه" };
export const STUDY_VERDICT: Labels = { incomplete: "لا حكم: مدخلات لم تكتمل", passed: "اجتاز", dropped: "سقط" };
/** ما تقيسه ``value`` في كل إشارة، بوحدته. */
export const SIGNAL_VALUES: Labels = {
  drift: "زيادة نسبة الرفض أو التوقف (نقطة مئوية)",
  framework_change: "البنود المتغيرة التي يعمل عليها (عدد)",
  bottleneck: "الوحدات المنتظرة (عدد)",
  peer: "الفرق في نسبة القبول عن الأعلى (نقطة مئوية)",
};
export const STUDY_UNMEASURED: Labels = { too_few_records: "السجلات دون الحد الأدنى", no_peer: "لا وكيل مماثلاً" };
export const AGENT_STATUS: Labels = {
  created: "أُنشئ ولم يُفحص",
  validated: "اجتاز الفحص ولم يُنشر",
  deployed: "منشور",
  suspended: "موقوف",
  retired: "متقاعد",
};
export const BUILD_STATUS: Labels = {
  draft: "قيد التحرير",
  tested: "جُرّبت ولم تُقدَّم",
  submitted: "مقدمة ولم تُنشر",
  rejected: "مرفوضة، وتُعدَّل ثم تُجرَّب",
  deployed: "منشورة",
};
/** مسارات الفرز الثمانية (T-200 ZB-2). */
export const ZB_PATHS: Labels = {
  eliminate: "الحذف",
  merge: "الدمج",
  simplify: "التبسيط",
  replace: "الاستبدال",
  zero_input: "الإدخال الصفري",
  proactive: "الخدمة الاستباقية",
  automate_deterministic: "الأتمتة الحتمية",
  agentic_handoff: "التحويل لوكيل",
};
export const DECISION_STATUS: Labels = { pending: "مقترح ينتظر الاعتماد", approved: "معتمد", rejected: "مرفوض" };
/** ما بُني عليه التقدير (``figure.inputs``). */
export const ESTIMATE_INPUTS: Labels = {
  count: "عدد السجلات",
  days: "أيام الفترة",
  per_transaction: "سجلات كل معاملة",
  samples: "خطوات مقيسة",
};
export const BUILD_SOURCES: Labels = {
  goal: "من هدف مكتوب",
  institutional_advisor: "من فجوات إطار",
  agent_spec: "من مسار إجراء معتمد",
  rnd_study: "من دراسة",
};
export const APPROVAL_KINDS: Labels = { supervisor: "موافقة مشرف", management: "اعتماد الإدارة" };
export const SPEC_STATES: Labels = { recorded: "مسجل في مصدره", entered: "كتبه إنسان", vacant: "الوظيفة شاغرة", missing: "ناقص" };
/** أسباب فشل نص النموذج (``proposal.code``). */
export const PROPOSAL_FAILURES: Labels = {
  invalid_proposal: "نص النموذج لم يطابق شكل الخطة",
  unknown_subtask: "اقترح مهمة خارج قائمة المجال",
  number_in_text: "كتب أرقاماً، ولا أرقام في نص الخطة",
  text_gate_blocked: "منعته بوابة النص العربي",
  market_not_set: "سوق الجهة غير مضبوط",
  token_cap_reached: "بلغ الاستهلاك سقف الباقة",
};
export const CASE_OUTCOMES: Labels = { auto: "تلقائي", review: "مراجعة بشرية", escalate: "تصعيد" };
export const CASE_SOURCES: Labels = { synthetic: "حالة مصطنعة", historical: "من سجل الوكيل السابق" };
export const STAGE_STATES: Labels = { done: "تمت", current: "جارية", pending: "لم تبدأ", rejected: "رُفضت" };
export const PERSONA_DEPTHS: Labels = { brief: "موجز", detailed: "مفصل" };
export const RECORD_KINDS: Labels = {
  unit: "وحدة",
  sop: "إجراء",
  mandate: "اختصاص",
  depends_on: "تعتمد على",
  provides_to: "تقدم إلى",
};

/** سبب النوع حين تكشفه أكثر من قاعدة (``gap.reason``). */
export const GAP_REASONS: Labels = {
  requirements: "البند استوفى بعض متطلبات أدلته لا كلها.",
  scope: "الأدلة المعتمدة لا تغطي كل الوحدات التي يشملها الادعاء.",
  no_approved_evidence: "لا دليل معتمداً يسند هذا الادعاء.",
  rejected_evidence: "كل ما قُدِّم لهذا المتطلب رُفض.",
  not_improving: "لا مؤشر معتمداً تحسن في الفترات الأخيرة ولا بلغ مستهدفه.",
  no_results: "الإطار يطلب نتائج، ولا مؤشر معتمداً بقيم.",
  moved: "انتقل بند الدليل إلى معيار آخر في النسخة المنشورة.",
  removed: "حُذف بند الدليل من النسخة المنشورة.",
};

/** سبب كل نوع لا يحمل ``reason``. */
export const GAP_TYPE_REASONS: Labels = {
  missing_evidence: "لا دليل على هذا المتطلب في سجل الأدلة.",
  unapproved_evidence: "الدليل موجود وينتظر الاعتماد، فلا يُحتسب.",
  incomplete_results_period: "لا قيمة معتمدة لفترة يطلبها الإطار.",
  kpi_without_baseline: "لا نقطة بداية تُقاس بها النتيجة.",
  kpi_without_methodology: "لم تُوثق طريقة الحساب ومصدر البيانات.",
  undocumented_practice: "إجراء أو اختصاص قائم لم يربطه إنسان ببند.",
};

export const DRAFT_STATUS: Labels = {
  requested: "طُلبت وتنتظر دورها",
  generating: "قيد الصياغة",
  gate_failed: "أوقفتها بوابة النص",
  provenance_failed: "فيها رقم بلا دليل معتمد",
  awaiting_review: "تنتظر مراجعة إنسان",
  changes_requested: "أُعيدت لطلب تعديل",
  approved: "اعتمدها إنسان",
};

export const DRAFT_FLAGS: Labels = {
  evidence_changed: "تغيّر دليل استندت إليه المسودة، فلا تُعتمد. اطلب مسودة جديدة.",
  framework_changed: "نُشرت نسخة أحدث من الإطار بعد كتابة المسودة، فلا تُعتمد. اطلب مسودة جديدة.",
};

/** كيانات ملف الهيكل بأسماء أوراقها. */
export const ORG_ENTITIES = {
  units: "الوحدات",
  positions: "الوظائف",
  people: "الأشخاص",
  links: "العلاقات",
  mandates: "الاختصاصات",
  sops: "الإجراءات",
  steps: "خطوات الإجراءات",
  raci: "مصفوفة RACI",
} as const;
export const UNIT_LEVELS: Labels = { sector: "قطاع", department: "إدارة", section: "قسم" };

/** الباقات والقدرات (``config/tiers``). ما لا وسم له هنا يُعرض برمزه. */
export const CAPABILITIES: Labels = {
  "excellence.draft": "مسودات التميز",
  "iso.draft": "مسودات أيزو",
  "bpr.draft": "مسودات تحسين الإجراءات",
  "analysis.deep_gap": "تحليل الفجوات المتعمق",
  "analysis.benchmarking": "المقارنات المعيارية",
  "analysis.scenarios": "تحليل السيناريوهات",
  "framework.custom": "أطر خاصة بالجهة",
};
export const PACKS: Labels = { excellence: "التميز المؤسسي", iso: "معايير أيزو", bpr: "تحسين الإجراءات" };
export const CONNECTORS: Labels = {
  files: "الملفات",
  api_basic: "واجهة برمجية أساسية",
  erp: "نظام الموارد المؤسسية",
  bpmn: "نماذج الإجراءات BPMN",
  process_mining: "تنقيب العمليات",
  data_diode: "نقل باتجاه واحد",
};
export const DEPLOYMENTS: Labels = {
  shared_cloud: "سحابة مشتركة",
  dedicated_cloud: "سحابة مخصصة",
  on_premise: "داخل الجهة",
  air_gapped: "شبكة معزولة",
};
export const ACTIVATIONS: Labels = { lean: "الأساسي", on_demand: "عند الطلب", scheduled: "مجدول", threshold: "عند عتبة" };
export const QUOTAS: Labels = {
  users: "المستخدمون",
  active_agents: "الوكلاء النشطون",
  monthly_tokens: "الرموز شهرياً",
  tenants: "الجهات",
  packs: "الحزم المفعّلة معاً",
};
export const LICENSE_STATES: Labels = {
  active: "سارية",
  grace: "في مهلة التجديد",
  expired: "منتهية، والقراءة والتصدير متاحان",
  clock_rollback: "موقوفة لرجوع ساعة الخادم",
  invalid: "غير صالحة",
};
export const ENTITLEMENT_PROBLEMS: Labels = {
  license_invalid: "الرخصة غير صالحة، فلا قدرة تعمل.",
  tenant_not_licensed: "الجهة ليست في الرخصة.",
  unknown_tier: "باقة الرخصة غير معروفة في هذا الإصدار.",
  deployment_outside_tier: "بيئة التشغيل خارج الباقة.",
  packs_exceed_tier: "الحزم المفعّلة أكثر مما تسمح به الباقة.",
};

export const ACTOR_TYPES: Labels = { user: "مستخدم", system: "النظام", job: "مهمة خلفية", agent: "وكيل" };
export const AUDIT_OUTCOMES: Labels = { success: "نجاح", denied: "مُنع", failure: "فشل" };

/** كما في ``app/organization/labels.py``. */
export const TASK_CLASSES: Labels = { scheduled: "مجدولة", approval_gated: "تتطلب اعتماداً" };
export const RACI_ROLES: Labels = { R: "منفذ", A: "مساءل", C: "مستشار", I: "مبلغ" };

/** لماذا ينتظر تعيين RACI المراجعة (``app/organization/duties.py``). */
export const RACI_REVIEW: Labels = {
  unit_inactive: "حُلّت وحدة",
  position_changed: "تغيّرت الوظيفة أو خط رفعها",
  unit_changed: "تغيّر موقع الوحدة أو مستواها",
  step_changed: "تغيّر اختصاص الخطوة أو نوعها",
  sop_changed: "انتقل الإجراء إلى وحدة أخرى",
  mandate_changed: "انتقل الاختصاص إلى وحدة أخرى",
  step_removed: "حُذفت خطوة من الإجراء",
};

/** أنواع ملاحظات الناقد التحريري. */
export const CRITIQUE_KINDS: Labels = {
  literal_translation: "ترجمة حرفية",
  word_order: "ترتيب الكلمات",
  connector: "أداة الربط",
  register: "مستوى الخطاب",
  rhythm: "إيقاع الجملة",
  punctuation: "علامات الترقيم",
  exaggeration: "مبالغة",
  unsupported: "قول بلا سند",
  clarity: "وضوح المعنى",
};

/** سلم الإثبات (CR-004): أعلى درجة تسندها الأدلة المعتمدة، يحسبها النظام لا النموذج. */
export const PROOF_DEGREES: Labels = {
  exists: "موجود",
  applied: "مطبق",
  effective: "فعّال",
  results: "له نتائج",
  attributed_impact: "أثر منسوب إلى الجهة",
};

/** أنواع المستندات وما ينقص كلاً منها، من ``config/register/register-matrix.json``. */
export const DOCUMENT_TYPES: Readonly<
  Record<string, { label: string; audience: string | null; situation: string | null }>
> = {
  award_submission: { label: "ملف الترشح", audience: "top_leadership", situation: "achievement" },
  leadership_report: { label: "تقرير القيادة الشهري", audience: "top_leadership", situation: null },
  early_warning_report: { label: "تقرير الإنذار المبكر", audience: null, situation: "early_warning" },
  justification_card: { label: "بطاقة تبرير القرار", audience: null, situation: null },
  return_certificate: { label: "شهادة العائد الموثقة", audience: null, situation: "achievement" },
  quarterly_saving_summary: { label: "ملخص الوفر الربعي", audience: null, situation: "achievement" },
  zb_portfolio_report: { label: "تقرير محفظة تصفير البيروقراطية", audience: null, situation: "request" },
};
/** ما تُطلب له مسودة؛ الباقي يُبنى من السجلات بلا نموذج، والخادم يرفض صياغته. */
export const DRAFTED_TYPES: readonly string[] = ["award_submission", "leadership_report", "early_warning_report"];
export const AUDIENCES: Labels = {
  top_leadership: "الإدارة العليا",
  department_head: "مدير إدارة",
  executive_staff: "موظف تنفيذي",
  customer: "متعامل",
};
export const SITUATIONS: Labels = {
  achievement: "إنجاز",
  early_warning: "إنذار مبكر",
  request: "طلب",
  escalation: "تصعيد",
};

/** هل يُحتسب الدليل في التغطية والصياغة، ولماذا لا. */
export function countingState(e: EvidenceEntry): string {
  if (e.counted) return "محتسب";
  if (e.disputed) return "موقوف: رقمه محل تعارض ينتظر قرار إنسان";
  if (e.suspended) return "موقوف: تغيّر نص بنده وينتظر المراجعة";
  if (e.not_adopted) return "غير محتسب: حُسم التعارض لمصدر آخر";
  if (e.evidence.superseded_by) return "غير محتسب: حل بديل محله";
  return "غير محتسب";
}
