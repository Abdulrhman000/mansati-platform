# skills: ملفات Skill Manifest (S2)

كل مهارة ملف Manifest واحد يطابق `docs/architecture/03-data-contracts/skill-manifest.schema.json`،
ويُراجَع بـ PR. لا تسجيل مهارات وقت التشغيل، ولا كود يكتب Manifest أو يعدله (ADR-004).

المحمّل بقواعد R1–R3 في `app/agents/` (**T-017**): يقرأ كل `*.json` هنا عند الإقلاع، وأي ملف
مخالف للعقد أو لقاعدة R2 (مهارتان بالدور نفسه في الحزمة) يمنع الإقلاع. المدخل أو المخرج الذي هو عقد منصة (`urn:mansati:contracts:<name>:v<n>`) حد للرسم، وما عداه
نوع وسيط تنتجه مهارة وتستهلكه أخرى في الفريق (R1).

## فرقة التميز (`excellence`، T-114)
| المهارة | المرحلة | النوع | المدخل ← المخرج |
|---|---|---|---|
| `excellence.evidence_coverage` | فكّر | حتمية (`coverage.weighted`) | `evidence-item` ← `coverage-result` |
| `excellence.gap_detection` | راجع | حتمية (`gap.detect`) | `coverage-result` ← `gap` |
| `excellence.draft_subcriterion` | نفّذ | `llm_assisted` بلا أدوات | `evidence-item` ← `draft-section` |

الاستشاري المؤسسي يحمل الأوليين، والمتخصص الثلاث. المهارات المخضرمة الخمس تأتي مع T-115.
