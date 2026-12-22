# مقترح عقود T-108-cont2 (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّتان `kpi_effectiveness` و `without_kpi_effectiveness` في `tests/proposed_contracts.py` يقرآن كتل JSON من هذا الملف نفسه، ويثبتان السلوك بعد الضم وقبله.

## 1. `audit-event` 1.31.0: إجراءان

**السبب (DS-03.R026، DS-10.R009):** رفض بند مقترح لممارسة، وحكم إنسان على جانب من فاعلية مؤشر، قراران بشريان يلزمان سجل تدقيق.

**التوافق:** MINOR، توسيع enum. الرقم 1.30.0 محجوز لـ T-116-cont. `details` بلا نص المبرر: تحمل المعرّفات والجانب والنتيجة فقط.

**الحجب حتى الضم:** العمليتان ترفضان بـ 409 `contract_pending` قبل أي كتابة، فلا يُحفظ قرار بلا تدقيق. الاقتراح نفسه، وتأكيده بالربط القائم، ومراجعة المؤشر من السجل لا تنتظر العقد.

```json audit-actions
["gap.practice_rejected", "gap.kpi_assessed"]
```

**سطر README:** `audit-event` 1.31.0: `gap.practice_rejected` و `gap.kpi_assessed` (T-108-cont2).

## 2. `gap` 1.2.0: الحقل `suggestion`

**السبب (Q-300 البند 1):** فجوة ممارسة على بند اقترحته مطابقة حتمية يجب أن تُقرأ مقترحاً لا مكاناً مؤكداً.

**التوافق:** MINOR، حقل اختياري خارج `required`. غيابه أو `null` يعني أن بند الفجوة من سجل أو من ربط إنسان. سجلات `gap.detect` قبل 1.4.0 بلا الحقل وتُقرأ كما هي.

**الحجب حتى الضم:** وثيقة `gap` تُخرج بلا الحقل. الوسم لا ينتظر: `practice_suggestions` في غلاف رد التشغيل تحمل معرّف الفجوة والبند والحالة والسبب.

يُضاف إلى `properties`، و `x-version` يصير `1.2.0`:

```json gap-properties
{
  "suggestion": {
    "type": ["object", "null"],
    "additionalProperties": false,
    "required": ["status", "node_code", "matched_terms", "matched_links"],
    "properties": {
      "status": {
        "const": "suggested",
        "description": "مقترح لم يؤكده إنسان: ليس ربطاً ولا توثيقاً"
      },
      "node_code": {
        "type": "string",
        "pattern": "^[0-9A-Za-z.]{1,20}$"
      },
      "matched_terms": {
        "type": "array",
        "items": {
          "type": "string",
          "maxLength": 100
        },
        "description": "كلمات الممارسة التي وردت في نص البند، بعد تطبيع الكتابة العربية"
      },
      "matched_links": {
        "type": "array",
        "items": {
          "type": "string",
          "pattern": "^(sop|mandate):[A-Za-z0-9._-]{1,40}$"
        },
        "description": "ممارسات ربطها إنسان بالبند وتشترك مع هذه في اختصاص"
      }
    },
    "description": "سبب اقتراح بند فجوة الممارسة غير الموثقة (1.2.0، Q-300)",
    "x-sensitivity": "internal"
  }
}
```

**سطر README:** `gap` 1.2.0: `suggestion` اختياري، يميز بنداً مقترحاً لممارسة عن مكان مؤكد (T-108-cont2، Q-300).

## 3. `kpi-series` 1.2.0: `methodology.frequency`

**السبب (Q-307 البند 5):** دورية القياس مطلوبة في مرجعي المؤشرات (`kpi-racer` ص 368–369). قرار تعارض المؤشرات يسجلها منذ T-116-cont، ومنهجية السلسلة لا مكان فيها لها. القرار المقترح: حقل اختياري داخل `methodology`، لأنها تُوثق وتُعدَّل بعد الاعتماد بالعملية نفسها.

**التوافق:** MINOR، حقل اختياري خارج `required`. القيم الأربع هي الفترات التي تقبلها قيم المؤشر، وهي قيم قرار التعارض نفسها. غيابه يظهر بنداً ناقصاً في مراجعة المؤشر، ولا ينشئ فجوة ولا يوقف مؤشراً.

**الحجب حتى الضم:** الحقل يُرفض في الطلب ولا يظهر في الوثيقة، وبند الدورية «لم يُقيَّم» إلا إن ذكرها قرار تعارض.

يُضاف إلى `properties.methodology.properties`، و `x-version` يصير `1.2.0`:

```json methodology-properties
{
  "frequency": {
    "type": ["string", "null"],
    "enum": ["monthly", "quarterly", "semiannual", "annual", null],
    "description": "دورية القياس (1.2.0، Q-307)"
  }
}
```

**سطر README:** `kpi-series` 1.2.0: `methodology.frequency` اختياري (T-108-cont2، Q-307).

## 4. ما لا يحتاج عقداً الآن

- `kpi_reviews` و `practice_suggestions` و `gap_order` في غلاف رد التشغيل، كـ `suspension` و `coverage_summary`. عقد مستقل لمراجعة المؤشر سؤال في وصف الـ PR، يُحسم قبل شاشة T-117.
- `decision-record`: المحرك الجديد `kpi.effectiveness` يُسجل بالعقد القائم.
