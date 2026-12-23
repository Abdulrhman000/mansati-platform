# مقترح عقود T-207-cont، الدفعة الأولى (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّتان `no_model_contracts` و `without_no_model_contracts` في `tests/proposed_contracts.py` يقرآن الكتلة من هذا الملف نفسه.

**قبل الضم:** قراءة إقرار «بلا نموذج» وكتابته تعيدان 409 `contract_pending` ولا يُكتب شيء. التقارير والصافي وربط زمن الانتظار تعمل كما هي، فإصدار التقرير يُسجَّل بالحدث القائم `export.generated`.

## `audit-event` 1.45.0

**السبب:** تسجيل الإقرار واعتماده ورفضه وسحبه كتابات تُدقَّق (C31، Q-339 البند 2). سقوط الإقرار ليس كتابة: يُحسب من سجل الاستدعاءات، وللاستدعاء حدثه.

**التوافق:** MINOR، توسيع `enum`؛ الأحداث السابقة صالحة.

```json audit-actions
[
  "roi.no_model_stated",
  "roi.no_model_approved",
  "roi.no_model_rejected",
  "roi.no_model_withdrawn"
]
```

ويُرفع `x-version` إلى `1.45.0`.
