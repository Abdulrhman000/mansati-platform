# مقترح عقود T-214-cont (لا يُطبَّق في هذا الفرع)

المسار `docs/architecture/03-data-contracts/` محمي. النص أدناه هو المقترح حرفياً ويطبقه المعماري عند الدمج. المثبّت `waiting_contracts` في `tests/proposed_contracts.py` يقرأ الكتلة من هذا الملف نفسه، و `without_waiting_contracts` يختبر الحال قبل الضم.

**قبل الضم:** المقترح ينتظر النموذج ويُستأنف، ويظهر انتظاره في العقد القائم بـ `status: queued` و `code: drafting_pending`. الرسالة العربية والموعد يُحفظان ولا يُعرضان.

## `agent-team-plan` 1.4.0

**السبب:** المصمم يرى لماذا تأخر المقترح ومتى يُعاد، بدل «في الطابور» بلا تفسير (C22، A8، Q-352).

**التوافق:** MINOR، حقلان اختياريان في `proposal`؛ الوثائق السابقة صالحة. يُضافان إلى `properties.proposal.properties`:

```json proposal-waiting
{
  "message_ar": {
    "type": ["string", "null"],
    "maxLength": 500,
    "description": "حال الانتظار بنص يقرؤه المصمم؛ يغيب حين لا انتظار"
  },
  "retry_at": {
    "type": ["string", "null"],
    "format": "date-time",
    "description": "موعد إعادة سؤال النموذج"
  }
}
```

## سطر `README.md` (سجل التغييرات)

`agent-team-plan` 1.4.0 (T-214-cont): `proposal.message_ar` و `proposal.retry_at` اختياريان. MINOR.
