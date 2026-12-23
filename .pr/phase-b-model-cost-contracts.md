# مقترح عقود T-205-cost (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّتان `cost_contracts` و `link_fields` في `tests/proposed_contracts.py` يقرآن الكتل من هذا الملف نفسه، و `without_cost_contracts` و `without_link_fields` يختبران الحال قبل الضم. الكود يعمل قبل الضم وبعده.

**قبل الضم:** يُكتب عمودا الصلة في السجل من الآن، ولا يظهران في وثيقة `model-invocation`. وحساب الصافي يعيد 409 `contract_pending` ولا يكتب شيئاً، وباقي الدفتر يعمل كما هو.

## 1. `model-invocation` 1.5.0

**السبب:** لا خصم لتكلفة النماذج من وفر إجراء، ولا توكنز لوكيل، بلا صلة على الاستدعاء نفسه (Q-332، DS-07.R003).

**التوافق:** MINOR، حقلان اختياريان يقبلان `null`؛ الوثائق السابقة صالحة وتبقى بلا صلة. يُضافان إلى `properties`:

```json invocation-links
{
  "agent_id": {
    "type": ["string", "null"],
    "format": "uuid",
    "description": "الوكيل الذي شُغّل النموذج باسمه إن عرفه المستدعي؛ غيابه أو null = غير مربوط، ولا يُخمَّن",
    "x-sensitivity": "internal"
  },
  "procedure_id": {
    "type": ["string", "null"],
    "format": "uuid",
    "description": "الإجراء الذي شُغّل النموذج لأجله إن عرفه المستدعي؛ غيابه أو null = غير مربوط، ولا يُوزَّع بتقدير",
    "x-sensitivity": "internal"
  }
}
```

ويُرفع `x-version` إلى `1.5.0`.

## 2. `audit-event` 1.43.0

**السبب:** حساب الصافي كتابة تُدقَّق (C31).

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
["roi.net_saving_recorded"]
```

`details`: معرّف سجل القرار، وعدد الاستدعاءات، وعدد الأدلة، بلا مبلغ. والرفض بالحدث القائم `roi.write_rejected` بالعملية `net_saving_record`. واعتماد المرجعين الجديدين بأحداث المراجع القائمة.
