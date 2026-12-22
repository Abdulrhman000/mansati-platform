# مقترح عقد T-116-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج. المثبّت `proposed_conflicts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_conflicts` يختبر الحال قبل الضم.

## `audit-event` 1.30.0: إجراءان

**السبب (DS-02.R003، DS-01.R004؛ Q-292، Q-298):** فتح تعارض بين رقمين معتمدين يجمّدهما، وحسمه قرار بشري يغيّر ما يُحتسب. كلاهما يلزمه حدث تدقيق.

**التوافق:** توسيع `enum` فقط (MINOR). الأحداث السابقة صالحة كما هي.

**الحجب حتى الضم:** الكشف والتجميد يعملان بلا انتظار العقد (فشل مغلق: الرقم المتعارض لا يُستخدم)، وحدث الفتح لا يُدقَّق حتى يُضم. أما القرار نفسه فيُرفض برمز `contract_pending` (409): لا حسم بلا تدقيق.

يُضاف إلى `properties.action.enum`، و `x-version` يصير `1.30.0`:

```json audit-actions
[
  "evidence.conflict_opened",
  "evidence.conflict_resolved"
]
```

`resource.type` هو `evidence_conflict` و `resource.id` معرّف التعارض. `details` معرّفات وأعداد بلا رقم ولا اسم: `sources` و `evidence_ids` و `previous_id`، وللحسم `outcome` و `adopted_evidence_id` و `renamed`.

**سطر README (سجل الإصدارات):**

| `audit-event` | 1.30.0 | `evidence.conflict_opened` و `evidence.conflict_resolved` (T-116-cont) | MINOR: توسيع enum |

## جدول أحداث النطاق في README: سطران

| `evidence.conflict_opened` | 1 | C4 (T-116-cont)، في معاملة ما كشف التعارض (اعتماد سلسلة، أو قرار، أو مدخل قاموس)؛ بلا مستهلك بعد (تنبيه الشاشات T-117) | `conflict_id` و `unit_ids` و `evidence_ids` و `outcome` (null) |
| `evidence.conflict_resolved` | 1 | C4 (T-116-cont)، في معاملة القرار نفسها؛ بلا مستهلك بعد | `conflict_id` و `unit_ids` و `evidence_ids` و `outcome` (`merge` أو `rename`) |

## ما لا يحتاج عقداً

- `evidence-item`: `disputed` و `not_adopted` في غلاف القراءة بجانب `counted` و `suspended`، لا في الوثيقة. `status` يبقى `approved`.
- `gap`: لا تغيير. الدليل المجمّد يدخل `suspended_evidence_ids` القائم، ويميّز سببه `suspension.items[].reason` (`changed` أو `disputed`) في غلاف الرد. **وصف الحقل** في 1.1.0 يذكر تغيّر نص البند وحده؛ يُقترح عند الضم (PATCH) إضافة «أو صار رقمها محل تعارض».
- `draft-section`: لا تغيير. العلم `evidence_changed` نفسه، والسبب بالعربية في `flag_reasons` من غلاف الرد.
- `kpi-series`: `name_ar` يحمل الاسم الساري بعد إعادة التسمية. الحقل `frequency` غير موجود في العقد؛ دورية القياس تُحفظ في قرار الدمج. إضافته إلى `kpi-series` سؤال في وصف PR.
