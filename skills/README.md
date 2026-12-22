# skills: ملفات Skill Manifest (S2)

كل مهارة ملف Manifest واحد يطابق `docs/architecture/03-data-contracts/skill-manifest.schema.json`،
ويُراجَع بـ PR. لا تسجيل مهارات وقت التشغيل، ولا كود يكتب Manifest أو يعدله (ADR-004).

المحمّل بقواعد R1–R3 في `app/agents/` (**T-017**): يقرأ كل `*.json` هنا عند الإقلاع، وأي ملف
مخالف للعقد أو لقاعدة R2 (مهارتان بالدور نفسه في الحزمة) يمنع الإقلاع. المدخل أو المخرج الذي هو عقد منصة (`urn:mansati:contracts:<name>:v<n>`) حد للرسم، وما عداه
نوع وسيط تنتجه مهارة وتستهلكه أخرى في الفريق (R1).

**الأدوات:** أداة واحدة في V1.0، `library.search` (T-120، CR-005): بحث داخلي في مكتبة المراجع بمنح خطة
الوكيل وحدها (`app/studio/library.py`). تعلنها `gap_detection` والمهارات المخضرمة الخمس، وكلها حتمية.
مهارة `llm_assisted` بلا أدوات دائماً، والمحمّل يرفضها إن أعلنت أداة.

## فرقة التميز (`excellence`، T-114)
| المهارة | المرحلة | النوع | المدخل ← المخرج |
|---|---|---|---|
| `excellence.evidence_coverage` | فكّر | حتمية (`coverage.weighted`) | `evidence-item` ← `coverage-result` |
| `excellence.gap_detection` | راجع | حتمية (`gap.detect`) | `coverage-result` ← `gap` |
| `excellence.draft_subcriterion` | نفّذ | `llm_assisted` بلا أدوات | `evidence-item` ← `draft-section` |

الاستشاري المؤسسي يحمل الأوليين، والمتخصص الثلاث.

## المهارات المخضرمة الخمس (`excellence`، C23، T-115)
كلها حتمية بلا نموذج، وتُنشَّط عند الطلب (`on_demand`): الكتالوج يعرض الملف وحده، وخطواتها في
`app/advisor/skills/` لا تُحمَّل حتى تُطلب. نتيجتها مقترح يقرره إنسان. خطوة لم يُبنَ محركها أو مصدرها
تُعلن `unavailable` بسببها.

| المهارة | المرحلة | المحرك | المخرج | غير متاح بعد |
|---|---|---|---|---|
| `excellence.value_chain` | فكّر | `graph.value_chain` | `decision-record` | الأثر المتتابع (لا معاملات موثقة) |
| `excellence.core_issue_sensing` | فكّر | `graph.dependency` و `gap.detect` | `proposal` | الانحراف والترتيب متعدد المعايير (T-210) |
| `excellence.benchmarking` | راجع | `benchmark.gap` | `proposal` | الخارجية ما لم يخترها العميل من سجل أدلته |
| `excellence.proactive_scenarios` | نفّذ | `kpi.early_warning` و `graph.dependency` | `proposal` | التوقع و «ماذا لو» والجدولة (T-210) |
| `excellence.institutional_innovation` | حسّن | `graph.capability_gap` | `proposal` | توليد الأفكار (لا نموذج معتمد) والإشارات (T-209) |

المراجع المسموحة لكل مهارة في `config/references/skills.json` (T-119)، ومع وكيل يُستعمل المشترك مع قائمته
وحده. ولكل مهارة قالب متخصص في `config/studio/blueprints/excellence.json`، بمهارة واحدة لكل وكيل.

`lens = platform` لأن كل مهارة تعمل بالعدستين، والعدسة يحددها الطلب والوكيل.
