# مقترح عقود T-213-cont، الجزء الأول (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `retention_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_retention_contracts` يختبر الحال قبل الضم.

**قبل الضم:** القراءة تعمل. كل كتابة ترد 409 `contract_pending` بعد فحص الصلاحية، ولا يُحذف شيء.

## `audit-event` 1.51.0

**السبب:** الحذف لا رجعة فيه، فكل خطوة إليه تُدقَّق: المدة واعتمادها، والحجز ورفعه، والمعاينة واعتمادها، والتوقف، ومحو الملفات (C12، ADR-005 §6).

**التوافق:** MINOR، توسيع `enum` بثماني قيم؛ الأحداث السابقة صالحة. `retention.deleted` قائم في العقد ويُستعمل لكل دفعة.

```json audit-actions
[
  "retention.policy_saved",
  "retention.policy_approved",
  "retention.hold_placed",
  "retention.hold_released",
  "retention.previewed",
  "retention.run_approved",
  "retention.stopped",
  "retention.files_removed"
]
```

المورد `retention_policy` (رقم النسخة) أو `retention_hold` أو `retention_run`. `details` أعداد ومعرّفات وحدها، بلا سبب الحجز المكتوب ولا عنوان ولا محتوى:

| الحدث | الحقول |
|---|---|
| `retention.policy_saved` و `retention.policy_approved` | `version` و `periods` (أيام لكل فئة) و `content_sha256` |
| `retention.hold_placed` و `retention.hold_released` | `class` و `item_id` (كلاهما `null` لكل بيانات الجهة) |
| `retention.previewed` | `policy_version` و `items_sha256` و `counts` لكل فئة |
| `retention.run_approved` | `items_sha256` و `items` (عدد) |
| `retention.deleted` | `batch` و `counts` لكل فئة و `remaining` |
| `retention.stopped` | `code`، وما حُذف قبل التوقف وما بقي |
| `retention.files_removed` | `removed` (عدد) و `runs` |

## سطر `README.md` (سجل التغييرات)

`audit-event` 1.51.0 (T-213-cont): ثمانية أحداث للاحتفاظ والحجز والحذف. MINOR.
