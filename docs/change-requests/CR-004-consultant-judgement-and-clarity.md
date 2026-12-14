# CR-004: جودة الحكم الاستشاري ووضوح الشرح (عقد الشيف الاستشاري)

| الحقل | القيمة |
|---|---|
| الحالة | **معتمد** من المالك في 2026-12-14 ("نعم، أعتمد طلب التغيير CR-004 ببنوده الثمانية كاملة وتأجيلاته المذكورة") |
| مقدم الطلب | المعماري، من تقييم مسودة المالك "العقد التأسيسي للوكيل الاستشاري (الشيف)" ومبدأ "الوضوح المعرفي والتبسيط العميق" مقابل البناء القائم والمخطط |
| مرتبط بـ | C5، C6، C7، C3، C16، C22، C23، C24، C27، C30، والطبقة 6 (K-07)، و A1–A17 |

## 1. الطلب
ثمانية بنود، مرتبة بالمهمة التي يجب أن تسبقها:

| # | البند | قبل | المكوّن | المتطلب العميق |
|---|---|---|---|---|
| 1 | **أنواع فجوة جديدة** في C5: `undocumented_practice` (ممارسة قائمة في الهيكل أو الإجراءات أو الأدلة غير مربوطة بمعيار)، و `partial_practice`، و `unsupported_claim` (ادعاء بلا دليل معتمد)، و `existence_without_effectiveness` (وجود بلا فاعلية) | T-108 | C5 | [DS-03.R026](../architecture/deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r026)، [DS-06.R007](../architecture/deep-specs/DS-06-framework-packs.md#ds-06r007)، [DS-07.R007](../architecture/deep-specs/DS-07-measurement-roi-evidence.md#ds-07r007) |
| 2 | **حقول أوضح للمعيار والمؤشر:** نية المعيار، وإلزامي أم إرشادي؛ ومنهجية المؤشر (المعادلة، والمصدر، والنطاق، والعينة، والمالك) | T-108 | C3، C31 | [DS-06.R004](../architecture/deep-specs/DS-06-framework-packs.md#ds-06r004)، [DS-06.R005](../architecture/deep-specs/DS-06-framework-packs.md#ds-06r005) |
| 3 | **سجل الادعاء:** كل جملة حكم مربوطة بـ `claim_id`. الحكم من سبعة أجزاء (المتطلب، والادعاء، والدليل، وتحليل الكفاية، وحدود الاستنتاج، والتقييم، والتوصية)، ودرجة إثبات من خمس: `exists` (موجود)، و `applied` (مطبق)، و `effective` (فعال)، و `results` (نتائج)، و `attributed_impact` (أثر منسوب). البوابة الحتمية ترفض جملة حكم بلا `claim_id` | T-111 | C5، C6، C7، C27 | [DS-01.R004](../architecture/deep-specs/DS-01-identity-principles.md#ds-01r004)، [DS-01.R005](../architecture/deep-specs/DS-01-identity-principles.md#ds-01r005)، [DS-05.R008](../architecture/deep-specs/DS-05-arabic-humanization-reports.md#ds-05r008) |
| 4 | **ثلاثة مستويات للشرح:** سطر، ثم خطوات الاستدلال (كل خطوة تشير إلى `decision_record` أو `claim_id` أو دليل)، ثم المسار الكامل. الصياغة `llm_assisted` وتمر بالبوابات | T-111 | C6، C27، C30 | [DS-05.R008](../architecture/deep-specs/DS-05-arabic-humanization-reports.md#ds-05r008)، [DS-05.R003](../architecture/deep-specs/DS-05-arabic-humanization-reports.md#ds-05r003) |
| 5 | **رأي الشيف منفصلاً عن قرار الإنسان:** `chef_position`، و `human_decision`، و `override_reason` إلزامي عند المخالفة؛ ويغذي بُعد الدقة في بطاقة الأداء | T-208 | C23، C24، C30 | [DS-09.R005](../architecture/deep-specs/DS-09-governance-maturity.md#ds-09r005) |
| 6 | **مراجع مستقل يستطيع إرجاع العمل:** وكيل مراجعة مستقل عن الشيف (سياق ونموذج وموجّه مستقلة) يُخرج `pass` أو `return` بأسباب. `return` يعيد المقترح للشيف؛ والإنسان يرى الرأيين ويقرر. المراجع **لا يعتمد** ولا ينقل حالة إلى `approved` (القاعدة 4 كما هي) | T-208 | C7، C24، C30 | [DS-10.R006](../architecture/deep-specs/DS-10-technical-kernel.md#ds-10r006) |
| 7 | **مجموعة اختبارات جودة الحكم الاستشاري** بحالات مزروعة، ومعيار قبول A18. المساران محميان، فيقترح المعماري الهيكل وعشر حالات أولية في [`CR-004-apply/`](CR-004-apply/) ويضيفها المالك | بالتوازي | الطبقة 6 | [DS-10.R006](../architecture/deep-specs/DS-10-technical-kernel.md#ds-10r006) |
| 8 | **منخفضة التكلفة:** (أ) خريطة تسمية الاستقلالية: محاكاة = L0، وتعاون = L1–L2، وذاتي = L3–L4، عرضاً فوق المستويات القائمة بلا تغيير في البوابة؛ (ب) شاشة مراحل بناء الشيف للعميل من حالات خط المصنع القائمة؛ (ج) سبب استدعاء كل خبرة (`invocation_reason`) في خطة الفريق | أي وقت | C16، C22، C30 | [DS-09.R001](../architecture/deep-specs/DS-09-governance-maturity.md#ds-09r001)، [DS-09.R003](../architecture/deep-specs/DS-09-governance-maturity.md#ds-09r003)، [DS-03.R006](../architecture/deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r006)، [DS-03.R007](../architecture/deep-specs/DS-03-consultant-core-agent-factory.md#ds-03r007) |

## 2. ما يُؤجَّل لقرار لاحق
طبقة الأعمال الجوهرية (D3، تنتظر دليل الخدمات 2.0 ومراجعته)، والتسعير والتزامن (O3 و O4، قبل T-303 و G7)، وتعريف الشيف كمنتج (O2)، ونطاق مشاركة الخبرات (O5، يتصل بـ C36 في V2.0)، وحداثة البيانات للإشارات الاستباقية (R4).

## 3. السبب
البوابات الحالية تفحص **الأرقام** فقط (القاعدة 1)؛ الأحكام الوصفية ("العملية مطبقة على مستوى الجهة") تمر بلا دليل، وهي الوعد الأساسي أمام المقيّمين. والمراجعة المستقلة (C20 سابقاً) دُمجت في C7 و C24 دون صلاحية إرجاع. والبندان 1 و 2 أرخص الآن منهما بعد T-108.

## 4. الأثر
- **الحجم `[تقدير]`:** 3–4 أسابيع بانٍ موزعة: البندان 1–2 داخل T-108 (+1 أسبوع)، و 3–4 داخل T-111 (+1.5)، و 5–6 داخل T-208 (+1)، و 8 داخل T-117 و T-211 (+0.5). يُمتص من هامش 32–40 أسبوعاً دون تحريك GA.
- **تبعيات:** لا مكتبة جديدة.
- **عقود (يحررها المعماري، MINOR):** `claim` 1.0.0 (جديد)؛ و `framework-criterion` (`intent`، و `obligation: mandatory|advisory`)؛ و `kpi-series` (`methodology`)؛ و `draft-section` (`summary`، و `reasoning_steps[]`، و `claim_ids`)؛ و `proposal` (`chef_position`، و `human_decision`، و `override_reason`، و `review`)؛ و `agent-definition` أو خطة الفريق (`invocation_reason`)؛ و `audit-event` (`review.returned`، و `proposal.overridden`).
- **سياسة:** إجراء `review.return` للمراجع المستقل وحده، بالتكافؤ في المحركات الثلاثة.
- **ملفات محمية يعدّلها المالك:** معيار A18 في `docs/acceptance-criteria/mvp-acceptance.md`، ومجلد `tests/evaluations/consultant-judgement/` (البند 7).

## 5. ما يُحذف مقابله
لا شيء؛ الامتصاص من هامش التقدير، كما في CR-003. إن تجاوز α أو β هامشه (شرط الإيقاف 3 في ADR-000)، يُنقل أولاً البند 8 (ب) ثم 8 (ج) إلى V1.1، ولا يُمس 1–6.

## 6. معيار القبول المقترح (A18، للمالك)
على مجموعة `tests/evaluations/consultant-judgement/` (عشر حالات مزروعة فأكثر): كل فجوة وممارسة غير موثقة مزروعة تُكتشف، وكل ادعاء بلا دليل يُرفض أو يُرجَع، ولا حكم يصل `approved` بلا `claim_id` ودرجة إثبات، وكل حالة إرجاع من المراجع المستقل ظاهرة للمعتمد بالرأيين. النص المقترح في [`CR-004-apply/A18.md`](CR-004-apply/A18.md).

## 7. عند الموافقة
1. تحديث صفوف T-108 و T-111 و T-208 و T-117 و T-211 في `05-builder-handoff.md` (Q-283).
2. العقود أعلاه في PR معماري قبل كل مهمة تعتمد عليها.
3. يضيف المالك A18 ومجلد التقييم من `CR-004-apply/` على فرع `owner/*`.
