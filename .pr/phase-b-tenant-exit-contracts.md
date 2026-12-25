# مقترح عقود T-213-cont، الجزء الثاني (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `tenant_exit_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_tenant_exit_contracts` يختبر الحال قبل الضم.

**قبل الضم:** القراءة تعمل. كل طلب أو اعتماد أو أمر يرد `contract_pending`، ولا يُصدَّر شيء ولا يُحذف.

## `audit-event` 1.54.0

**السبب:** التصدير الكامل يخرج كل بيانات الجهة، والحذف لا رجعة فيه، فكل خطوة إليهما تُدقَّق (C12، ADR-005). `tenant.exported` قائم في العقد ويُستعمل كما هو.

**التوافق:** MINOR، توسيع `enum` بخمس قيم؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "tenant.exit_requested",
  "tenant.exit_approved",
  "tenant.exit_withdrawn",
  "tenant.data_erased",
  "tenant.deletion_certified"
]
```

المورد `tenant_exit` بمعرّف الطلب. `details` أعداد وبصمات ومعرّفات وحدها، بلا السبب المكتوب ولا اسم:

| الحدث | الحقول |
|---|---|
| `tenant.exit_requested` | `kind` (`export` أو `deletion`) و `waiver` (هل ذُكر تنازل عن التصدير) |
| `tenant.exit_approved` و `tenant.exit_withdrawn` | `kind` |
| `tenant.exported` | `manifest_sha256` و `rows` و `evidence` و `bytes` و `complete` |
| `tenant.data_erased` | `rows` و `tables` (عددها) و `basis` (`export` أو `waiver`) |
| `tenant.deletion_certified` | `certificate_sha256` و `files` |

سطر README العقود:

| `audit-event` | 1.54.0 | `tenant.exit_requested` و `tenant.exit_approved` و `tenant.exit_withdrawn` و `tenant.data_erased` و `tenant.deletion_certified` (T-213-cont) | MINOR: توسيع enum |
