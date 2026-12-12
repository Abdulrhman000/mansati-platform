# مقترحات عقود T-106 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النصوص أدناه هي النص المقترح حرفياً، ويطبقها المعماري في PR عقود مستقل يراجعه الـ Consultant.

## 1. `audit-event` 1.18.0 ← 1.19.0 (MINOR، متوافق إلى الخلف)

**السبب:** أربعة أحداث مهمة في سجل الأدلة ليس لها قيمة في العقد:

- إنشاء الدليل (مسودة).
- قفل فترة معيار (X-11).
- الاستبدال المُدقَّق في فترة مقفلة.
- قراءة الحقول الشخصية بلا حجب.

القيم `evidence.submitted` و `evidence.approved` و `evidence.rejected` و `evidence.metadata_extracted` و `kpi.updated` موجودة.

إضافة أربع قيم إلى `action.enum`:

```json
"evidence.created",
"evidence.locked",
"evidence.replaced",
"evidence.personal_read"
```

**أثر الحجب في الكود حتى الدمج:**
- `evidence.created` و `evidence.personal_read`: يُكتبان فقط إن كانا في العقد (`audit_wired`). الإنشاء والقراءة يعملان من دونهما.
- `evidence.locked` و `evidence.replaced`: **القفل والاستبدال مرفوضان (409)** ما لم تكن القيمة في العقد. السبب أن X-11 يشترط حدثاً مُدقَّقاً، فلا يُستبدل دليل بلا تدقيق.
- الاختبارات تضم القيم الأربع إلى العقد المحمّل بمثبّت `proposed_evidence_audit` في `tests/evidence_helpers.py`. حين تُدمج القيم يصير المثبّت بلا أثر.

## 2. `evidence-item` 1.3.0 ← 1.4.0 (MINOR، متوافق إلى الخلف)

**السبب:** ثلاثة حقول يعيدها `GET /evidence` اليوم في الغلاف خارج وثيقة العقد:

- **`unit_id`:** يحمل نطاق الإدارة (Q-180) على الدليل.
- **`replaces_id` و `superseded_by`:** تمثل سلسلة الاستبدال المُدقَّق (X-11).

**التوافق:** الحقول اختيارية وتقبل `null`، فكل وثيقة صالحة في 1.3.0 تبقى صالحة.

إضافات تُلحق بـ `properties`:

```json
"unit_id": { "type": ["string", "null"], "format": "uuid", "description": "الوحدة التنظيمية المالكة للدليل؛ نطاق الإدارة في C21 يُقيَّم عليها (Q-180)", "x-sensitivity": "internal" },
"replaces_evidence_id": { "type": ["string", "null"], "format": "uuid", "description": "الدليل المعتمد الذي يحل هذا محله في فترة مقفلة؛ الاستبدال حدث تدقيق evidence.replaced", "x-sensitivity": "internal" },
"superseded_by": { "type": ["string", "null"], "format": "uuid", "description": "البديل المعتمد الذي حل محل هذا الدليل؛ المُحَل لا يُعد ولا يُستشهد به", "x-sensitivity": "internal" }
```

ويُرفع `x-version` إلى `"1.4.0"`. الأعمدة في الهجرة 0034 هي `unit_id` و `replaces_id` و `superseded_by`، ويُسمّى الحقل في الوثيقة حين يُدمج.

## 3. `kpi-series` 1.0.0: ملاحظة فقط، لا تغيير مقترح

العقد لا يربط السلسلة بمعيار فرعي ولا بمتطلب. في T-106 السلسلة دليل بنوع `kpi_series` (`evidence-item.kpi_series_id`)، وهذا الدليل يحمل الربط ويمر بالدورة نفسها. لذلك لا تُعد قيمها قبل اعتماده.

إن رأى الـ Consultant أن يحمل العقد الربط مباشرة، فالمقترح `subcriterion_id` و `requirement_id` اختياريان. هذا سؤال لا تغيير.
