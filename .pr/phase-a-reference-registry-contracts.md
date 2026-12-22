# مقترحات عقود T-119 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `reference_contracts` في `tests/proposed_contracts.py` يقرأ كتل JSON من هذا الملف نفسه، و `without_reference_contracts` يختبر الحال قبل الضم. الكود يعمل قبل الضم وبعده.

## 1. `audit-event` 1.32.0: مراجعة المراجع

**السبب:** الطبعة الجديدة من دليل لا تدخل إلا بقرار إنسان مسجَّل، ونتيجة المراجعة كل ستة أشهر تُسجَّل باسم صاحبها.

**التوافق:** توسيع `enum`؛ الأحداث السابقة صالحة.

**قبل الضم:** تسجيل المراجعة والقرار عليها يعيدان 409 `contract_pending` ولا يُكتب شيء. القراءة تعمل.

```json audit-actions
[
  "framework.reference_reviewed",
  "framework.reference_decided"
]
```

`resource.type` هو `reference` و `resource.id` معرّف المرجع. `details` بلا نص السبب ولا الرابط: `review_id` و `outcome` و `base_edition` و `edition`، وللقرار `decision` و `has_reason`.

## 2. `agent-team-plan` 1.1.0: مراجع العضو ومتخصصو الاستشاري

**السبب:** كل وكيل يستعمل المراجع التي تناسب عمله وحدها (Q-302). قائمته جزء من الخطة المختومة التي يعتمدها إنسان. وسبب الاستدعاء `advisory_specialist` لمتخصص بمهارة استشارية يطلبه إنسان.

**التوافق:** `references` اختياري، فالخطط السابقة صالحة. خطة سابقة بلا قائمة تعني أن وكيلها لا يُعطى مرجعاً.

**قبل الضم:** قراءة الخطة تعرض العضو بلا `references` (وتبقى القائمة في الخطة المختومة وتُنفَّذ)، وطلب متخصصي الاستشاري يعيد 409 `contract_pending`.

يُضاف إلى `properties.members.items.properties`:

```json member-properties
{
  "references": {
    "type": "array",
    "maxItems": 40,
    "description": "المراجع المسموحة للوكيل وأغراضها، من سجل المراجع؛ وما ليس هنا مرفوض (T-119)",
    "items": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "reference_id",
        "purposes"
      ],
      "properties": {
        "reference_id": {
          "type": "string",
          "pattern": "^[a-z0-9][a-z0-9.-]{0,59}$"
        },
        "purposes": {
          "type": "array",
          "minItems": 1,
          "maxItems": 20,
          "items": {
            "type": "string",
            "pattern": "^[a-z][a-z_]{1,39}$"
          }
        }
      }
    }
  }
}
```

ويُضاف إلى `properties.members.items.properties.invocation_reason.properties.code.enum`:

```json reason-codes
[
  "advisory_specialist"
]
```

## 3. سطرا `README.md`

| `audit-event` | 1.32.0 | `framework.reference_reviewed` و `framework.reference_decided` (T-119) | MINOR: توسيع enum |
| `agent-team-plan` | 1.1.0 | `members[].references`، و `advisory_specialist` في سبب الاستدعاء (T-119) | MINOR: حقل اختياري وتوسيع enum |
