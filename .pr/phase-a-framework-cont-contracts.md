# مقترحات عقود T-104-cont (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النصوص أدناه هي النص المقترح حرفياً، ويطبقها المعماري في PR عقود مستقل يراجعه الـ Consultant. الكود المعتمد عليها مقيد بـ `audit_wired` و `gateway_ready` و `PROPOSED_TASK_TYPES`، والمثبّت `framework_cont` في `tests/proposed_contracts.py` يضمها في نسخة مؤقتة من العقود طوال الاختبار. بعد ضمها يصير المثبّت بلا أثر ويبقى الاختبار صحيحاً.

## 1. `model-invocation` 1.1.0 ← 1.2.0 (MINOR، متوافق إلى الخلف)

**السبب:** Q-263. استخراج إطار من وثيقة يمر ببوابة النماذج (C9) بنوع مهمة خاص به، ويُسجَّل كل استدعاء في سجل الاستدعاءات بنوعه.

**التوافق:** توسيع قائمة القيم وحده.

```json
"task_type": { "type": "string", "enum": ["draft_subcriterion", "g2_evaluation", "framework_extraction"], "description": "يُوسَّع بإضافة MINOR", "x-sensitivity": "internal" }
```

و `x-version`: `"1.2.0"`، وسطر في جدول التحديثات في `README.md`:

| `model-invocation` | 1.2.0 | `task_type` يضيف `framework_extraction` (استخراج بنية إطار من وثيقة عبر طابور المهام، T-104-cont، Q-263) | MINOR: توسيع enum |

**بعد الضم:** مدخل `task_types.framework_extraction` في `config/model-routing.yaml` موجود في هذا الفرع (محلي فقط، `arabic_drafting: false`)، ويتحقق منه المحمّل الآن ولا يفعّله. يصير فعالاً تلقائياً، ويُوصل المستخرج في العامل، ويُفعَّل `POST /frameworks/{id}/import/document` في الواجهة. ويمكن حذف `framework_extraction` من `PROPOSED_TASK_TYPES` في `app/model_gateway/routing.py`، وهو حذف تجميلي لا يغير السلوك.

## 2. `audit-event` 1.19.0 ← 1.20.0 (MINOR)

**السبب:** Q-260 (رفض النشر يُدقَّق)، و Q-263 (الاستخراج صار مهمة: إدراجها ونتيجتها الفاشلة يُدقَّقان، و `framework.extracted` القائم يُكتب عند النجاح).

إضافة ثلاث قيم إلى `action.enum`:

```json
"framework.publish_rejected",
"framework.extraction_queued",
"framework.extraction_failed"
```

**التفاصيل** (`details`)، بلا نص الوثيقة ولا اسم الملف:
- `publish_rejected`: `version_no` و `code` (`separation_of_duties`)، بـ `outcome: failure`. الفاعل من حاول النشر.
- `extraction_queued`: `file_id` و `job_id` و `classification`. الفاعل من طلب الاستخراج.
- `extraction_failed`: `code` (`no_eligible_adapter`، أو رمز حاجز البوابة مثل `input_too_large` و `output_too_large` و `output_pii_leak`، أو `token_cap_reached` أو `unknown_task_type` أو `invalid_proposal` أو `draft_not_empty`)، و `errors` (عدد أخطاء المقترح)، و `job_id` و `file_id`، بـ `outcome: failure`. الفاعل من طلب الاستخراج، لأن المهمة تنفذ طلبه.
- `framework.extracted` القائم يضيف `job_id` إلى تفاصيله (التفاصيل كائن حر في العقد، فلا تغيير فيه).

وسطر في جدول التحديثات:

| `audit-event` | 1.20.0 | `framework.publish_rejected`، و `framework.extraction_queued`، و `framework.extraction_failed` (T-104-cont) | MINOR: توسيع enum |

## 3. سجل أنواع الأحداث الداخلية: `framework.published` الإصدار 1

**السبب:** Q-264. صف جديد في جدول «سجل أنواع الأحداث الداخلية (`domain-event`)» في `README.md`:

| النوع | النسخة | المُصدِر | الحمولة |
|---|---|---|---|
| `framework.published` | 1 | C3 (T-104-cont)، في معاملة النشر نفسها عند نشر نسخة إطار بإنسان غير محرريها؛ مستهلكه C24 (إشارة فروق الأطر، T-209) | `framework_id` و `framework_code` و `framework_type` و `version_id` و `version_no` و `previous_version_no` (آخر نسخة منشورة قبلها، أو null لأول نشر) و `content_sha256` و `nodes` (العدد)؛ بلا عناوين ولا نصوص ولا أسماء أشخاص |

**التوافق:** غلاف `domain-event` 1.x يقبل النوع كما هو، لأن `type` نمط `<سياق>.<اسم>` لا قائمة قيم. لذلك لا يُقيَّد نشر الحدث في الكود بالسجل، كما شُحن `org.graph_changed` مع صفه في T-102d. نموذج الحمولة في `app/framework/events.py` (`extra="forbid"`)، ويتحقق منه `publish` قبل الكتابة.

## 4. لا تغيير في `framework-criterion`

مفتاح نطاق المعيار `<رمز الإطار>:<رمز المعيار>` (Q-262) قيمة في منحة النطاق ومورد السياسة، لا حقل في العقد. وصف `criterion_id` في `Resource` يكفيه.
