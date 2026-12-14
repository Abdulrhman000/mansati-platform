# مقترحات عقود T-101-cont2 (لا تُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي في هذه المهمة. النص أدناه هو المقترح حرفياً، ويطبقه المعماري عند الدمج أو في PR عقود مستقل يراجعه الـ Consultant. رقم الإصدار يوفّقه المعماري مع الفروع المتوازية.

## 1. `audit-event` 1.19.0 ← 1.20.0 (MINOR، متوافق إلى الخلف)

**السبب (Q-256):** رفض واجهات الكتابة في الرسم المؤسسي (`POST /org/mandates` و `POST /org/sops` و `POST /org/sops/{id}/raci`) حدث مهم بلا قيمة في العقد. مقابله في الاستيراد `org.import_rejected` موجود منذ 1.16.0.

إضافة قيمة واحدة إلى `action.enum` بعد `"org.raci_saved"`:

```json
"org.write_rejected"
```

**شكل الحدث كما يكتبه الكود** (`app/organization/service.py`، `_write_rejected`):

| الحقل | القيمة |
|---|---|
| `outcome` | `failure` |
| `resource.type` | `org_graph` |
| `resource.id` | معرّف الإجراء من المسار في `POST /org/sops/{id}/raci`، و `null` في غيره |
| `details.operation` | `mandate` أو `sop` أو `raci` |
| `details.code` | `forbidden` (لا منحة)، أو `license_<الحالة>` (رفض الرخصة)، أو `invalid_request` (فحص الاستيراد نفسه)، أو `not_found` (إجراء غير موجود) |
| `details.errors` | عدد أخطاء الفحص، و 0 لغيره |

**لا بيانات شخصية:** لا رمز ولا نص من جسم الطلب، فالطلب المرفوض قد يحمل نصاً لم يُفحص. `details` يبقى `internal` كما في العقد.

**أثر الحجب حتى الدمج:** الحدث يُكتب فقط إن كانت القيمة في العقد (`audit_wired`). الرفض نفسه (403 و 422 و 404) يعمل من دونه، وقرار المنع مسجل في سجل القرارات (C21) في الحالتين. الاختبارات تضم القيمة بمثبّت `proposed` في `tests/proposed_contracts.py`، واختبار آخر يثبت أن لا كتابة خارج العقد بنزع القيمة مؤقتاً. بعد الدمج يصير المثبّت بلا أثر ويبقى الاختباران صحيحين.

**سطر سجل التغييرات المقترح في `README.md`:**

```
| `audit-event` | 1.20.0 | `org.write_rejected` (T-101-cont2، Q-256): نوع العملية ورمز الرفض وعدد الأخطاء، بلا شيء من جسم الطلب | MINOR: توسيع enum |
```

## لا تغيير في غيره

- **`organization-sop` 1.0.0:** تغيير `task_class` (Q-255) يوسم بالسبب `step_changed` الموجود في `review_reason`. لا قيمة جديدة.
- **`organization-unit` 1.3.0:** `status` موجود، ورفض المنحة على الوحدة غير النشطة (Q-257) يقرأه ولا يغيّره.
- **حزمة السياسات 1.11.0:** جدول `department_actions` جديد في `data.json`. الحزمة ليست عقداً في `03-data-contracts`.
