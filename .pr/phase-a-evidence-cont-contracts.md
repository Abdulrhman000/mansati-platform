# مقترحات عقود T-106-cont (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري. الكود المعتمد عليه مقيد بـ `audit_wired`، والمثبّت `evidence_cont` في `tests/proposed_contracts.py` يضمه في نسخة مؤقتة من العقود طوال الاختبار. والمثبّت `evidence_cont_absent` يزيله، فيبقى اختبار الفشل المغلق صحيحاً بعد الضم.

## 1. `audit-event`: الإصدار MINOR التالي بعد 1.20.0

**السبب:** Q-277 (فك القفل حدث مُدقَّق)، و Q-275 (نقل الأدلة وعلم المراجعة). بناة آخرون يقترحون إضافات على الإصدار نفسه، فالرقم النهائي للمعماري.

**التوافق:** توسيع `action.enum` وحده، ولا أثر على الأحداث القائمة.

```json
"evidence.unlocked",
"evidence.carried",
"evidence.review_confirmed"
```

**التفاصيل** (`details`)، بلا عنوان ولا نص ولا اسم شخص:
- `evidence.unlocked`: `criterion_key` و `period` (أو null للقفل الكامل)، و `resource.id` معرّف القفل. نص السبب في صف القفل (`evidence.locks.release_reason_ar`) لا في السجل، كسبب الرفض في `evidence.rejected`.
- `evidence.carried`: `framework_id` و `version_no` و `event_id` (حدث `framework.published`)، والأعداد `carried` و `changed` و `removed` و `moved`. الفاعل `system` باسم المشترك `evidence.framework_carry`. حدث واحد لكل نسخة، وتفصيل كل دليل في `evidence.carries`.
- `evidence.review_confirmed`: `criterion_key` و `reasons` (من `changed` و `removed` و `moved`)، و `resource.id` معرّف الدليل.

**قبل الضم:** فك القفل وتأكيد المراجعة يُرفضان (409 `unlock_unaudited` و `review_unaudited`)، والعامل لا يسجل مشترك النقل. **بعده:** يبدأ مؤشر المشترك من أول التيار، فيعالج ما نُشر قبل الضم أيضاً.

سطر جدول التحديثات في `README.md`:

| `audit-event` | 1.21.0 | `evidence.unlocked`، و `evidence.carried`، و `evidence.review_confirmed` (T-106-cont، Q-275، Q-277) | MINOR: توسيع enum |

## 2. سجل أنواع الأحداث الداخلية: صف `framework.published`

لا تغيير في النوع ولا في الحمولة. يُضاف المستهلك الثاني إلى عمود المُصدِر: «مستهلكاه C24 (إشارة فروق الأطر، T-209) و C4 (نقل الأدلة بالرمز، T-106-cont)».

## 3. `evidence-item`: لا تغيير

الإصدار 1.4.0 مطبق على أساس هذا الفرع، والحقول الثلاثة صارت داخل الوثيقة. يبقى حولها في الغلاف `linked_from_id` و `review` (السؤال 5 في وصف الـ PR).
