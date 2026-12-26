# مقترح عقود T-435: `run` 1.2.0 و `run-step` 1.1.0

المقترح للمعماري؛ لا تعديل مني على `docs/architecture/03-data-contracts/`. الكتل أدناه هي ما تختبره
`tests/proposed_contracts.py` نفسه. ولا حدث تدقيق جديد: `run.started` يحمل المستوى المطلوب والفعلي، و
`run.finished` يحمل رمز التوقف. فرقم `audit-event` 1.62.0 لم يُستعمل.

**قبل الضم:** تشغيل يسمح مستواه بكل خطوات مساره يعمل، وقراءته كما كانت. وتشغيل سيترك خطوة يُرفض بدؤه بـ
409 `contract_pending`، لأن حالتها ليست في العقد بعد.

## 1. `run` 1.2.0: معنى المستوى

`x-version` يصير `1.2.0`، ويُضاف الحقل إلى `properties.autonomy.properties` بلا إلزام.

```json autonomy-properties
{
  "meaning_ar": {"type": "string", "minLength": 1, "description": "معنى المستوى الفعلي بجملة واحدة تُعرض كما هي"}
}
```

وتتغير ثلاثة أوصاف:

```json run-descriptions
{
  "status": "running قائم، و waiting واقف وسببه في reason ولا تعمل له خطوة، و succeeded اكتملت خطواته التي يسمح بها مستواه وتُركت البقية skipped، و failed توقف ورمزه في reason، و stopped ألغاه إنسان وما تم من خطواته باقٍ. ونجاح تشغيل L2 ليس اعتماداً: مخرجه draft حتى يعتمده إنسان",
  "reason": "رمز ثابت، بلا نص خطأ. في waiting: paused أوقفه إنسان، و person ينتظر جواباً. وفي stopped: cancelled. وفي failed من التشغيل: account_inactive و membership_lost و role_lost و task_closed و pipeline_changed و autonomy_lowered و step_above_level و step_error و question_repeated و answerer_not_member، ومن مصدر الوكيل مثل agent_suspended و delegation_withdrawn و delegation_expired، أو رمز سمته خطوة المسار",
  "autonomy": "المستوى المطلوب والمستوى الذي عمل به: أدنى المطلوب واستقلالية الوكيل ونضجه وسقف كل مهارة فيه. فوق L2 يُرفض قبل البدء، ولا يتغير بعده وإن رُفع مستوى الوكيل. ولا مستوى هنا يأذن بأثر خارج المنصة"
}
```

## 2. `run-step` 1.1.0: الخطوة المتروكة

`x-version` يصير `1.1.0`، ويُضاف `needs` بلا إلزام، وتُضاف `skipped` إلى `status.enum`:

```json step-properties
{
  "needs": {
    "type": ["string", "null"],
    "enum": ["L0", "L1", "L2", null],
    "description": "أدنى مستوى تعمل به: L0 تعرض حقائق، و L1 تقترح، و L2 تجهز المخرج كاملاً. فارغ لخطوة كُتبت قبل هذا الإصدار",
    "x-sensitivity": "internal"
  }
}
```

```json step-descriptions
{
  "status": "pending لم تنته: أولها في تشغيل قائم هي الجارية أو التالية، وفي تشغيل منتهٍ لم تُنفذ. و skipped تُركت لأنها فوق مستوى التشغيل: لم تُنفذ ولا ناتج لها",
  "reason": "رمز الفشل الثابت، و above_level في skipped"
}
```

## التوافق

MINOR في العقدين: حقلان اختياريان، وقيمة جديدة في `status` كما وُسعت قيم سابقة. لا قارئ في `web/` لخطوات
التشغيل بعد. ومن يعد الخطوات المنتهية لا يعد `skipped` منها.

## أسطر سجل README

| العقد | الإصدار | التغيير | النوع |
|---|---|---|---|
| `run` | 1.2.0 | `autonomy.meaning_ar`: معنى المستوى الفعلي بجملة، ورموز توقف جديدة في الوصف (T-435) | MINOR: حقل اختياري |
| `run-step` | 1.1.0 | `needs` وحالة `skipped`: خطوة تُركت لأنها فوق مستوى التشغيل (T-435) | MINOR: حقل اختياري وتوسيع enum |
