# DS-14 — التسليم وحوكمة المستودع

> ملف مُولَّد بالسكربت `_build/build.py` من `_build/requirements.tsv` و `source/`. **لا تعدله يدوياً**؛ عدّل الجدول ثم أعد التوليد.
> كل متطلب يحمل معرفاً ثابتاً `DS-14.Rnnn` يُستشهد به في سجل المساءلة ومواصفات المكونات وأوصاف الـ PR.
> النص الخام لكل متطلب مُدرج حرفياً داخل "النص المصدر"؛ عند أي التباس يحكم النص الخام ثم قرار المالك D01.

**توزيع الإصدارات:** V1.0: 11، منجز: 29 — **المجموع:** 40

## الفهرس

- [DS-14.R001](#ds-14r001) — فريق التطوير داخل Claude Code وفصل البيئات `منجز`
- [DS-14.R002](#ds-14r002) — المراحل التسع وبواباتها `V1.0`
- [DS-14.R003](#ds-14r003) — بوابات الجودة الرقمية واختبار كل وكيل وشروط الانتقال `V1.0`
- [DS-14.R004](#ds-14r004) — وثيقة التكليف الرئيسية (Master Development Charter) `V1.0`
- [DS-14.R005](#ds-14r005) — اختبار الجاهزية للبيع `V1.0`
- [DS-14.R006](#ds-14r006) — المراجع الهندسية وأول مخرج: Architecture Specification v1.0 `منجز`
- [DS-14.R007](#ds-14r007) — المستودع ذاكرة المشروع الهندسية `منجز`
- [DS-14.R008](#ds-14r008) — نظام Builder و Consultant باستقلالية فعلية `منجز`
- [DS-14.R009](#ds-14r009) — زحف النطاق وموجات الإصدار `V1.0`
- [DS-14.R010](#ds-14r010) — عدة البناء مقابل نظائرها في المنتج `منجز`
- [DS-14.R011](#ds-14r011) — مصفوفة المسؤولية التقنية `V1.0`
- [DS-14.R012](#ds-14r012) — سكربت حماية المستودع وحماية الفرع `منجز`
- [DS-14.R013](#ds-14r013) — قرار إغلاق التخطيط والانتقال للتنفيذ `V1.0`
- [DS-14.R014](#ds-14r014) — نص Prompt 0 (إصدار M28) ومواقع المكونات `منجز`
- [DS-14.R015](#ds-14r015) — إدراج الحزم في Prompt 0 (إصدار M32) `منجز`
- [DS-14.R016](#ds-14r016) — إدراج التطوير في Prompt 0 (إصدار M36) `منجز`
- [DS-14.R017](#ds-14r017) — Prompt 0 (إصدار M37) `منجز`
- [DS-14.R018](#ds-14r018) — Prompt 0 (إصدار M38) `منجز`
- [DS-14.R019](#ds-14r019) — Prompt 0 (إصدار M39) `منجز`
- [DS-14.R020](#ds-14r020) — Prompt 0 (إصدار M40) `منجز`
- [DS-14.R021](#ds-14r021) — Prompt 0 (إصدار M42، الجزء الأول) `منجز`
- [DS-14.R022](#ds-14r022) — Prompt 0 (إصدار M42، الجزء الثاني) `منجز`
- [DS-14.R023](#ds-14r023) — Prompt 0 (إصدار M43) `منجز`
- [DS-14.R024](#ds-14r024) — Prompt 0 (إصدار M45) `منجز`
- [DS-14.R025](#ds-14r025) — Prompt 0 (إصدار M51) `منجز`
- [DS-14.R026](#ds-14r026) — حالة Prompt 0 `منجز`
- [DS-14.R027](#ds-14r027) — خلاصة: الانطلاق وعدم التأخير `منجز`
- [DS-14.R028](#ds-14r028) — تثبيت حوكمة القياس في Prompt 0 `منجز`
- [DS-14.R029](#ds-14r029) — تثبيت المهارات المخضرمة في Prompt 0 `منجز`
- [DS-14.R030](#ds-14r030) — الخطوة التالية: إدماج الآليات في Prompt 0 `منجز`
- [DS-14.R031](#ds-14r031) — الدائرة الكاملة: أمامي + خلفي + غرفة القيادة في Prompt 0 `منجز`
- [DS-14.R032](#ds-14r032) — خلاصة الجاهزية `منجز`
- [DS-14.R033](#ds-14r033) — خلاصة الإغلاق `منجز`
- [DS-14.R034](#ds-14r034) — نص الإضافة لملف الأفكار الخام `منجز`
- [DS-14.R035](#ds-14r035) — التفريغ الشامل وربط كل بند بالمواصفات العميقة `V1.0`
- [DS-14.R036](#ds-14r036) — المطلوب لإغلاق G0 `منجز`
- [DS-14.R037](#ds-14r037) — اعتماد CR-001 و ADR-000 المراجعة 2 وإغلاق G0 `منجز`
- [DS-14.R038](#ds-14r038) — تفويض قيادة التنفيذ والرفع والمراجعة والتقارير `V1.0`
- [DS-14.R039](#ds-14r039) — تفويض المعماري بالدمج والرفع التلقائي من T-004 `V1.0`
- [DS-14.R040](#ds-14r040) — قرارات بوابة G1 ومدخلاتها `V1.0`

## DS-14.R001

### فريق التطوير داخل Claude Code وفصل البيئات

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-01`، `D-07` |
| المكونات | `—` |
| المصدر | [`M01.L195-L276`](source/M01.md) |

**المواصفة:**

ثلاثة أنواع وكلاء لا تُخلط: وكلاء تطوير المنصة، وكلاء المنتج، أدوات الاختبار. هيكل المستودع المقترح. أدوار التطوير (قائد، معمارية، خلفية، واجهة، جودة، أمن، مراجعة) وضوابطها: لا قرار بلا ADR، الأمن يبدأ قراءة، اختبارات مستقلة، لا موافقة لمجرد نجاح الاختبارات، لا وكيلان على مكون حساس. لا يغير Claude Code معايير القبول لتمرير اختبار.

<details><summary>النص المصدر حرفياً (82 سطراً)</summary>

- `M01.L195` ### 6. استراتيجية بناء المشروع باستخدام Claude Code
- `M01.L196` Claude Code سيكون أداة التطوير الوحيدة المستخدمة في كتابة وفحص وتعديل وتشغيل المشروع.
- `M01.L197` لكننا سنفصل بين ثلاثة أنواع من الوكلاء:
- `M01.L198` * وكلاء Claude Code المساعدة في تطوير المنصة.
- `M01.L199` * وكلاء المنصة نفسها الذين سيستخدمهم العملاء.
- `M01.L200` * أدوات الاختبار الآلية التي تحكم على جودة المنتج.
- `M01.L201` لا نخلط بين بيئة التطوير وبيئة تشغيل المنتج.
- `M01.L202` ### أ. إعداد بيئة التطوير
- `M01.L203` ننشئ مستودعًا رئيسيًا بالشكل التالي:
- `M01.L204` ```text
- `M01.L205` agentic-platform/
- `M01.L206` │
- `M01.L207` ├── CLAUDE.md
- `M01.L208` ├── docs/
- `M01.L209` │   ├── architecture/
- `M01.L210` │   ├── requirements/
- `M01.L211` │   ├── decisions/
- `M01.L212` │   ├── security/
- `M01.L213` │   └── acceptance-criteria/
- `M01.L214` │
- `M01.L215` ├── apps/
- `M01.L216` │   ├── api/
- `M01.L217` │   └── web/
- `M01.L218` │
- `M01.L219` ├── services/
- `M01.L220` │   ├── agent-management/
- `M01.L221` │   ├── orchestration/
- `M01.L222` │   ├── model-gateway/
- `M01.L223` │   ├── execution-engine/
- `M01.L224` │   ├── memory/
- `M01.L225` │   ├── evaluation/
- `M01.L226` │   └── governance/
- `M01.L227` │
- `M01.L228` ├── packages/
- `M01.L229` │   ├── contracts/
- `M01.L230` │   ├── shared/
- `M01.L231` │   └── sdk/
- `M01.L232` │
- `M01.L233` ├── tests/
- `M01.L234` │   ├── unit/
- `M01.L235` │   ├── integration/
- `M01.L236` │   ├── system/
- `M01.L237` │   ├── security/
- `M01.L238` │   ├── evaluations/
- `M01.L239` │   └── load/
- `M01.L240` │
- `M01.L241` ├── infrastructure/
- `M01.L242` ├── scripts/
- `M01.L243` └── .claude/
- `M01.L244`     ├── agents/
- `M01.L245`     ├── skills/
- `M01.L246`     └── settings.json
- `M01.L247` ```
- `M01.L248` ### ب. إنشاء فريق التطوير داخل Claude Code
- `M01.L249` نستفيد من نظام Subagents، ولكن لا نجعل كل وكيل يكتب في جميع الملفات.
- `M01.L250` * Lead Architect / Main Claude Session — إدارة المشروع وتوزيع العمل ومراجعة التكامل
- `M01.L251` * Architecture Agent — المعمارية والقرارات
- `M01.L252` * Backend Agent — الخدمات والواجهات
- `M01.L253` * Frontend Agent — واجهة المستخدم
- `M01.L254` * QA Agent — الاختبارات والقبول
- `M01.L255` * Security Agent — الأمان والتهديدات
- `M01.L256` * Review Agent — مراجعة التغييرات
- `M01.L257` أدوار تطوير مقترحة داخل Claude Code، وليست وكلاء المنصة التجارية.
- `M01.L258` ضوابط توزيع العمل:
- `M01.L259` * Architecture Agent لا يعتمد قراراته دون تسجيلها في Architecture Decision Records.
- `M01.L260` * Security Agent يبدأ بصلاحيات قراءة ومراجعة فقط.
- `M01.L261` * QA Agent ينشئ اختبارات مستقلة عن تنفيذ المطور.
- `M01.L262` * Review Agent لا يوافق على تغييرات لمجرد أن الاختبارات نجحت.
- `M01.L263` * لا يعمل وكيلان على تعديل نفس المكونات الحساسة في الوقت نفسه.
- `M01.L264` * كل تغيير يمر بمراجعة Git واختبارات التكامل.
- `M01.L265` ### ج. استخدام إمكانيات Claude Code
- `M01.L266` | الميزة        | الاستخدام                         |
- `M01.L267` | ------------- | --------------------------------- |
- `M01.L268` | CLAUDE.md     | تثبيت قواعد المشروع               |
- `M01.L269` | Subagents     | توزيع المهام التخصصية             |
- `M01.L270` | Skills        | إجراءات التطوير المتكررة          |
- `M01.L271` | Hooks         | فرض اختبارات وفحوص تلقائية        |
- `M01.L272` | MCP           | الوصول إلى أدوات التطوير الخارجية |
- `M01.L273` | Git Worktrees | تطوير فروع مستقلة بالتوازي        |
- `M01.L274` | Checkpoints   | استرجاع تعديلات الملفات           |
- `M01.L275` هذه الإمكانيات موثقة رسميًا ضمن Claude Code، وتسمح بتنظيم التطوير وتقسيمه ومراقبة بعض إجراءاته. Claude Code Docs +2
- `M01.L276` قاعدة إلزامية: لا نسمح لـ Claude Code بأن يغير قواعد الاختبار أو معايير القبول الخاصة به لمجرد تجاوز اختبار فاشل. أي تغيير في معايير القبول يحتاج إلى قرار موثق ومراجعة مستقلة.

</details>

## DS-14.R002

### المراحل التسع وبواباتها

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `D-04` |
| المكونات | `—` |
| المصدر | [`M01.L277-L297`](source/M01.md) |

**المواصفة:**

المرحلة 0 تعريف المنتج … المرحلة 8 الجاهزية التجارية، لكل مرحلة مخرجات وبوابة. التقدير الأصلي 7–10 أشهر لنسخة تجارية أولى. تُدمج في خارطة الإصدارات (04-roadmap) مع الحفاظ على شروط البوابات.

<details><summary>النص المصدر حرفياً (21 سطراً)</summary>

- `M01.L277` ### 7. خطة التنفيذ وبوابات الاعتماد
- `M01.L278` أقترح تقسيم التطوير إلى 9 مراحل. كل مرحلة لها مخرجات واختبارات وشروط اعتماد.
- `M01.L279` * **المرحلة 0 — Product Definition (2–3 أسابيع):** تحديد حالات الاستخدام. تعريف المستخدمين والعملاء. تحديد متطلبات المنصة. تحديد حدود النسخة الأولى.
- `M01.L280`   بوابة الاعتماد: لا توجد متطلبات متعارضة، ولكل وظيفة معيار قبول واضح.
- `M01.L281` * **المرحلة 1 — System Architecture (2–3 أسابيع):** تصميم المكونات. تحديد العقود البرمجية. تصميم قواعد البيانات. تصميم سياسات الأمان. تحديد استراتيجية تعدد النماذج.
- `M01.L282`   بوابة الاعتماد: مراجعة المعمارية، وتحليل المخاطر، وقبول التصميم قبل بناء الخدمات.
- `M01.L283` * **المرحلة 2 — Core Infrastructure (3–4 أسابيع):** إعداد المشروع. الحسابات والصلاحيات. قاعدة البيانات. سجلات الأحداث. إدارة الإعدادات والأسرار.
- `M01.L284`   بوابة الاعتماد: اختبارات الهوية والعزل بين العملاء، والنسخ الاحتياطي، واستعادة البيانات.
- `M01.L285` * **المرحلة 3 — Model Independence (3–4 أسابيع):** بناء Model Gateway. بناء Provider Adapters. توحيد واجهة الاتصال. إدارة اختيار النماذج. التعامل مع اختلاف القدرات والأخطاء.
- `M01.L286`   بوابة الاعتماد: نجاح مجموعة اختبارات موحدة على مزودين مستقلين على الأقل، مع التحقق من عدم الاعتماد على خصائص حصرية لمزود واحد.
- `M01.L287` * **المرحلة 4 — Agent Core (4–5 أسابيع):** إنشاء الوكلاء. تعريف المهام والأهداف. إدارة دورة حياة الوكيل. التخطيط وتقسيم المهام. إدارة السياق والذاكرة.
- `M01.L288`   بوابة الاعتماد: تنفيذ سيناريوهات مستقلة معروفة النتائج، والتحقق من استرجاع حالة الوكيل بعد انقطاع التشغيل.
- `M01.L289` * **المرحلة 5 — Orchestration & Execution (4–6 أسابيع):** توزيع المهام. التعاون بين الوكلاء. محرك تنفيذ الأدوات. إدارة الطوابير والتبعيات. معالجة الفشل والتعافي.
- `M01.L290`   بوابة الاعتماد: إكمال سير عمل متعدد الوكلاء، وإثبات عدم تكرار الأثر عند إعادة المحاولة، واحتواء فشل أحد الوكلاء.
- `M01.L291` * **المرحلة 6 — Memory & Evaluation (3–4 أسابيع):** الذاكرة طويلة وقصيرة المدى. إدارة المعرفة. التقييم الآلي. قياس جودة النتائج. كشف تدهور الأداء.
- `M01.L292`   بوابة الاعتماد: نتائج قابلة لإعادة القياس، ومصادر موثقة للمعرفة، واختبارات لتسميم الذاكرة واسترجاع معلومات غير مصرح بها.
- `M01.L293` * **المرحلة 7 — User Platform & Governance (4–5 أسابيع):** لوحة التحكم. منشئ الوكلاء. إدارة الفرق وسير العمل. الصلاحيات والتفويض. مراقبة التكلفة والأداء. أدوات الإيقاف والتحكم.
- `M01.L294`   بوابة الاعتماد: اجتياز اختبارات تجربة المستخدم والصلاحيات وسيناريوهات الاستقلالية.
- `M01.L295` * **المرحلة 8 — Commercial Readiness (4–6 أسابيع):** الاختبارات الأمنية. اختبارات الضغط. اختبارات الاستخدام الحقيقي. التوثيق. النشر والتشغيل. تجربة عميل تجريبية.
- `M01.L296`   بوابة الاعتماد: اجتياز معايير الإصدار التجاري، وعدم وجود ثغرات حرجة مفتوحة، وتحقيق مؤشرات الجودة والتكلفة المحددة.
- `M01.L297` المدد تقديرية، وبعض المراحل يمكن تنفيذها بالتوازي. التقدير الإجمالي الواقعي نحو 7–10 أشهر لبناء نسخة تجارية أولى جيدة، وقد يزيد مع تعقيد المتطلبات والاختبارات.

</details>

## DS-14.R003

### بوابات الجودة الرقمية واختبار كل وكيل وشروط الانتقال

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `D-04`، `D-05` |
| المكونات | `—` |
| المصدر | [`M01.L298-L336`](source/M01.md) |

**المواصفة:**

مؤشرات القبول المقترحة (وحدات ≥95%، تكامل ≥98%، مهام مرجعية ≥90%، صحة أدوات 99%، صفر آثار مكررة، صفر تسرب، صفر ثغرات حرجة، استعادة 100% في سيناريوهات التعافي) كأهداف لا نتائج مضمونة. Test Suite لكل وكيل: سهل/متوسط/معقد، متعارض، ناقص، خاطئ، حقن، فشل أدوات، انقطاع، تكرار، تجاوز ميزانية، خارج الاختصاص؛ ويُقاس الأثر الفعلي. لا انتقال دون: متطلبات، تصميم، كود، اختبارات، نتائج، مراجعة أمنية، سجل مشكلات، تقرير اعتماد؛ لا تجاوز بتعطيل الاختبارات.

<details><summary>النص المصدر حرفياً (39 سطراً)</summary>

- `M01.L298` ### 8. بوابات الجودة ومعايير القبول الرقمية
- `M01.L299` لا يكفي أن تكون جميع الاختبارات ناجحة؛ يجب أن نحدد ما معنى النجاح رقميًا.
- `M01.L300` أقترح اعتماد المؤشرات الأولية التالية، ثم ضبطها بعد بناء مجموعة الاختبارات المرجعية:
- `M01.L301` | المؤشر                                     | معيار الإصدار الأول                |
- `M01.L302` | ------------------------------------------ | ---------------------------------- |
- `M01.L303` | نجاح اختبارات الوحدات                      | 95% على الأقل                      |
- `M01.L304` | نجاح اختبارات التكامل                      | 98% على الأقل                      |
- `M01.L305` | نجاح تنفيذ المهام المرجعية                 | 90% على الأقل                      |
- `M01.L306` | صحة تنفيذ الأدوات في السيناريوهات المعتمدة | 99%                                |
- `M01.L307` | تكرار الآثار غير المقصودة                  | صفر في اختبارات التكرار            |
- `M01.L308` | تسرب البيانات بين العملاء                  | صفر                                |
- `M01.L309` | ثغرات أمنية حرجة أو عالية غير معالجة       | صفر                                |
- `M01.L310` | استعادة المهام بعد الأعطال                 | 100% في سيناريوهات التعافي المحددة |
- `M01.L311` هذه أهداف قبول مقترحة وليست نتائج مضمونة مسبقًا.
- `M01.L312` ### نموذج اختبار كل وكيل
- `M01.L313` يجب أن يمتلك كل وكيل Test Suite خاصة به تشمل:
- `M01.L314` * مهام سهلة ومتوسطة ومعقدة.
- `M01.L315` * تعليمات متعارضة.
- `M01.L316` * بيانات ناقصة.
- `M01.L317` * بيانات خاطئة.
- `M01.L318` * محاولات Prompt Injection.
- `M01.L319` * فشل الأدوات.
- `M01.L320` * انقطاع الاتصال.
- `M01.L321` * تكرار الطلب.
- `M01.L322` * تجاوز الميزانية.
- `M01.L323` * تنفيذ مهمة خارج اختصاصه.
- `M01.L324` ولا نكتفي بقياس جودة الإجابة اللغوية؛ بل نقيس الأثر الفعلي للعملية.
- `M01.L325` ### 9. شروط منع الانتقال بين المراحل
- `M01.L326` كل مرحلة لها بوابة اعتماد Gate.
- `M01.L327` لا يسمح بالانتقال إلى المرحلة التالية إلا بعد وجود:
- `M01.L328` * وثيقة المتطلبات الخاصة بالمرحلة.
- `M01.L329` * تصميم فني معتمد.
- `M01.L330` * كود قابل للتشغيل.
- `M01.L331` * اختبارات آلية.
- `M01.L332` * نتائج الاختبارات.
- `M01.L333` * مراجعة أمنية عند الحاجة.
- `M01.L334` * سجل بالمشكلات المفتوحة.
- `M01.L335` * تقرير اعتماد المرحلة.
- `M01.L336` إذا فشلت البوابة، يعود العمل إلى المرحلة المعنية، ولا يتم تجاوز الفشل بتعطيل الاختبارات.

</details>

## DS-14.R004

### وثيقة التكليف الرئيسية (Master Development Charter)

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `D-06`، `K-01` |
| المكونات | `ALL` |
| المصدر | [`M01.L354-L535`](source/M01.md) |

**المواصفة:**

المبادئ الاثنا عشر غير القابلة للتفاوض (لا بناء دفعة واحدة، لا انتقال دون بوابة، واجهة موثقة لكل مكون، تحقق مستقل، لا يُعد رد النموذج دليلاً، لا وصول مطلق، كل فعل خارجي عبر محرك التنفيذ، تتبع بالإصدارات، اختبارات لكل ميزة، توثيق كل قرار، مزودون قابلون للاستبدال، العزل أساس). المكونات المطلوبة ومتطلبات كل مكون. استقلال النماذج واكتشاف القدرات. دورة حياة الوكيل. موثوقية التنفيذ. الاستقلالية والحوكمة. معمارية الذاكرة. إطار التقييم بمجموعات مُرقّمة. حوكمة التطوير وسير العمل الإلزامي في 12 خطوة. قبول المرحلة. الجاهزية التجارية (تعدد المستأجرين، الاشتراكات، API، القياس، النسخ الاحتياطي، الإصدارات).

<details><summary>النص المصدر حرفياً (182 سطراً)</summary>

- `M01.L354` ### 11. وثيقة التكليف الرئيسية لـ Claude Code
- `M01.L355` هذه هي أهم وثيقة تشغيلية سنستخدمها لتوجيه Claude Code. وهي ليست أمرًا ببناء كل شيء دفعة واحدة، بل عقد تطوير يحدد طريقة العمل.
- `M01.L356` # Agentic AI Platform
- `M01.L357` ## Master Development Charter & Engineering Instructions
- `M01.L358` **Project:** General-purpose Agentic AI Platform
- `M01.L359` **Architecture:** Model-independent
- `M01.L360` **Autonomy:** High / Full Operational Autonomy within delegated policies
- `M01.L361` **Development Tool:** Claude Code exclusively
- `M01.L362` **Document Version:** 1.0
- `M01.L363` ---
- `M01.L364` ## 1. Project Mission
- `M01.L365` Build a production-oriented, general-purpose Agentic AI Platform that enables users to create, configure, deploy, orchestrate, and monitor autonomous AI agents and multi-agent systems.
- `M01.L366` The platform must be independent of any single AI model provider.
- `M01.L367` It must separate intelligence, orchestration, execution, memory, evaluation, and governance into independently testable components.
- `M01.L368` The system must prioritize correctness, reliability, security, extensibility, and commercial scalability over development speed.
- `M01.L369` ## 2. Non-Negotiable Engineering Principles
- `M01.L370` 1. Never implement the entire platform in one development operation.
- `M01.L371` 2. Never proceed to another development phase without passing its acceptance gate.
- `M01.L372` 3. Every major component must have a documented interface and responsibility.
- `M01.L373` 4. All critical operations must be independently verifiable.
- `M01.L374` 5. Never treat an LLM response as proof of successful execution.
- `M01.L375` 6. Never grant agents unrestricted access to external systems.
- `M01.L376` 7. All external actions must pass through the Execution Engine.
- `M01.L377` 8. All critical changes must be traceable through version control.
- `M01.L378` 9. Every feature must have automated tests.
- `M01.L379` 10. Every architectural decision must be documented.
- `M01.L380` 11. Model providers must remain replaceable through standardized adapters.
- `M01.L381` 12. Security and tenant isolation must be foundational requirements.
- `M01.L382` ## 3. Required Platform Components
- `M01.L383` Build the following components:
- `M01.L384` - Agent Management System
- `M01.L385` - Agent Builder
- `M01.L386` - Model Gateway
- `M01.L387` - Provider Adapters
- `M01.L388` - Model Router
- `M01.L389` - Reasoning Interface
- `M01.L390` - Agent Orchestrator
- `M01.L391` - Planning Engine
- `M01.L392` - Task Management Engine
- `M01.L393` - Execution Engine
- `M01.L394` - Tool Registry
- `M01.L395` - Memory Management System
- `M01.L396` - Knowledge Retrieval System
- `M01.L397` - Evaluation Engine
- `M01.L398` - Verification Engine
- `M01.L399` - Governance and Policy Engine
- `M01.L400` - Identity and Access Management
- `M01.L401` - Audit and Observability System
- `M01.L402` - User Interface
- `M01.L403` - API and Integration Layer
- `M01.L404` Each component must have:
- `M01.L405` - Defined responsibilities.
- `M01.L406` - Input and output contracts.
- `M01.L407` - Error handling.
- `M01.L408` - Unit tests.
- `M01.L409` - Integration tests.
- `M01.L410` - Security requirements.
- `M01.L411` - Documentation.
- `M01.L412` ## 4. Model Independence
- `M01.L413` Implement a provider-independent model abstraction.
- `M01.L414` The platform must support adding or replacing model providers without redesigning the core orchestration or execution systems.
- `M01.L415` Implement capability discovery and compatibility handling for:
- `M01.L416` - Text generation.
- `M01.L417` - Structured outputs.
- `M01.L418` - Tool calling.
- `M01.L419` - Streaming.
- `M01.L420` - Multimodal inputs.
- `M01.L421` - Context limitations.
- `M01.L422` - Model-specific capabilities.
- `M01.L423` Never assume that all models support identical capabilities.
- `M01.L424` ## 5. Agent Lifecycle
- `M01.L425` Every agent must support:
- `M01.L426` - Creation.
- `M01.L427` - Configuration.
- `M01.L428` - Validation.
- `M01.L429` - Deployment.
- `M01.L430` - Execution.
- `M01.L431` - Monitoring.
- `M01.L432` - Versioning.
- `M01.L433` - Suspension.
- `M01.L434` - Termination.
- `M01.L435` - Evaluation.
- `M01.L436` Every agent must have an explicit identity, purpose, capabilities, permissions, resource limits, memory policy, and success criteria.
- `M01.L437` ## 6. Execution Reliability
- `M01.L438` Implement an independent Execution Engine.
- `M01.L439` The engine must validate requests, enforce permissions, execute approved operations, capture evidence, and report verified results.
- `M01.L440` Required mechanisms:
- `M01.L441` - Execution state persistence.
- `M01.L442` - Idempotency.
- `M01.L443` - Retry policies.
- `M01.L444` - Timeouts.
- `M01.L445` - Resource limits.
- `M01.L446` - Failure recovery.
- `M01.L447` - Execution logs.
- `M01.L448` - Transaction handling where applicable.
- `M01.L449` - Compensating actions where rollback is possible.
- `M01.L450` - Isolation of untrusted execution.
- `M01.L451` ## 7. Autonomy and Governance
- `M01.L452` Agents should operate autonomously within explicitly delegated boundaries.
- `M01.L453` Implement:
- `M01.L454` - Policy-based authorization.
- `M01.L455` - Least-privilege access.
- `M01.L456` - Delegation limits.
- `M01.L457` - Budget limits.
- `M01.L458` - Maximum execution duration.
- `M01.L459` - Maximum retry count.
- `M01.L460` - Maximum agent delegation depth.
- `M01.L461` - Kill switches.
- `M01.L462` - Human approval for designated high-risk actions.
- `M01.L463` - Immutable or tamper-evident audit records.
- `M01.L464` ## 8. Memory Architecture
- `M01.L465` Implement separate memory systems for:
- `M01.L466` - Working Memory.
- `M01.L467` - Episodic Memory.
- `M01.L468` - Semantic Memory.
- `M01.L469` - Procedural Memory.
- `M01.L470` Memory must support controlled updates, provenance, retrieval permissions, retention policies, and tenant isolation.
- `M01.L471` ## 9. Evaluation Framework
- `M01.L472` Build an independent evaluation framework.
- `M01.L473` Measure:
- `M01.L474` - Task correctness.
- `M01.L475` - Execution correctness.
- `M01.L476` - Goal completion.
- `M01.L477` - Planning quality.
- `M01.L478` - Tool selection accuracy.
- `M01.L479` - Recovery performance.
- `M01.L480` - Cost efficiency.
- `M01.L481` - Security compliance.
- `M01.L482` Maintain versioned evaluation datasets and regression tests.
- `M01.L483` ## 10. Development Governance
- `M01.L484` Claude Code must operate through a controlled engineering workflow.
- `M01.L485` Use:
- `M01.L486` - CLAUDE.md for persistent engineering rules.
- `M01.L487` - Subagents for specialized development tasks.
- `M01.L488` - Skills for repeatable engineering workflows.
- `M01.L489` - Hooks for automated quality checks.
- `M01.L490` - Git branches and worktrees for isolated changes.
- `M01.L491` - Automated tests before integration.
- `M01.L492` - Documented architecture decisions.
- `M01.L493` The primary development session is responsible for integration and enforcing project-wide consistency.
- `M01.L494` No subagent may independently approve its own critical implementation.
- `M01.L495` ## 11. Mandatory Development Workflow
- `M01.L496` For every development task:
- `M01.L497` 1. Read the relevant requirements.
- `M01.L498` 2. Inspect the existing implementation.
- `M01.L499` 3. Identify dependencies.
- `M01.L500` 4. Propose the implementation plan.
- `M01.L501` 5. Define acceptance criteria.
- `M01.L502` 6. Implement the change.
- `M01.L503` 7. Run unit tests.
- `M01.L504` 8. Run integration tests.
- `M01.L505` 9. Run applicable security checks.
- `M01.L506` 10. Review the changes.
- `M01.L507` 11. Document the outcome.
- `M01.L508` 12. Request phase acceptance where applicable.
- `M01.L509` Do not silently modify requirements to make tests pass.
- `M01.L510` ## 12. Phase Acceptance
- `M01.L511` A development phase is complete only when:
- `M01.L512` - All required functionality exists.
- `M01.L513` - Acceptance criteria are satisfied.
- `M01.L514` - Relevant automated tests pass.
- `M01.L515` - Security requirements are checked.
- `M01.L516` - No unresolved critical defects remain.
- `M01.L517` - Documentation is updated.
- `M01.L518` - Evidence of successful execution is available.
- `M01.L519` If a gate fails, stop progression and resolve the failure.
- `M01.L520` ## 13. Commercial Readiness
- `M01.L521` The platform must eventually support:
- `M01.L522` - Multi-tenancy.
- `M01.L523` - User and organization management.
- `M01.L524` - Subscription and usage management.
- `M01.L525` - API access.
- `M01.L526` - Agent deployment.
- `M01.L527` - Usage metering.
- `M01.L528` - Model cost tracking.
- `M01.L529` - Operational monitoring.
- `M01.L530` - Backup and recovery.
- `M01.L531` - Deployment and version management.
- `M01.L532` ## 14. Final Engineering Objective
- `M01.L533` Build a reliable and extensible Agentic AI infrastructure capable of supporting different agent types, model providers, execution environments, tools, and business domains.
- `M01.L534` The platform must demonstrate actual execution reliability, not merely sophisticated AI conversations.
- `M01.L535` **Development must proceed incrementally, with evidence-based acceptance at every major stage.**

</details>

## DS-14.R005

### اختبار الجاهزية للبيع

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `M-16` |
| المكونات | `—` |
| المصدر | [`M01.L536-L554`](source/M01.md) |

**المواصفة:**

مشروع 15 مهمة مترابطة: فهم، تقسيم، اختيار وكلاء وأدوات، توزيع، توازٍ، كشف أخطاء، إعادة تخطيط، استعادة بعد انقطاع، تحقق، تقرير نهائي بالأدلة، توثيق التكلفة والوقت؛ يعاد مع أعطال متعمدة ومحاولات تجاوز صلاحيات، وتشغيل لدى عميل تجريبي.

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M01.L536` ### 12. متى نعتبر المنصة جاهزة للبيع؟
- `M01.L537` لن أعتبر اكتمال الكود أو ظهور لوحة التحكم دليلًا على اكتمال المنتج.
- `M01.L538` أريد أن تنجح المنصة في اختبار عملي شامل:
- `M01.L539` السيناريو: يطلب المستخدم من المنصة تنفيذ مشروع يتكون من 15 مهمة مترابطة.
- `M01.L540` يجب أن تستطيع المنصة:
- `M01.L541` * فهم الهدف.
- `M01.L542` * تقسيمه إلى مهام.
- `M01.L543` * اختيار الوكلاء المناسبين.
- `M01.L544` * تحديد الأدوات المطلوبة.
- `M01.L545` * توزيع المهام.
- `M01.L546` * تنفيذ المهام بالتوازي عندما تسمح التبعيات.
- `M01.L547` * اكتشاف الأخطاء.
- `M01.L548` * إعادة تخطيط المهام الفاشلة.
- `M01.L549` * استعادة العمل بعد انقطاع التشغيل.
- `M01.L550` * التحقق من النتائج.
- `M01.L551` * إصدار تقرير نهائي بالأدلة.
- `M01.L552` * توثيق التكلفة والوقت والنتائج.
- `M01.L553` ويجب أن نعيد الاختبار مع أعطال متعمدة ومحاولات تجاوز الصلاحيات، وليس في ظروف مثالية فقط.
- `M01.L554` نجاح سيناريوهات القبول المحددة، وعدم وجود ثغرات حرجة، وإثبات إمكانية تشغيل المنصة لدى عميل تجريبي.

</details>

## DS-14.R006

### المراجع الهندسية وأول مخرج: Architecture Specification v1.0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-06` |
| المكونات | `—` |
| المصدر | [`M01.L555-L577`](source/M01.md) |

**المواصفة:**

المراجع: وثائق Claude Code، Temporal، OWASP Agentic 2026، Excessive Agency. أول مخرج: المخطط، المكونات، مخطط قاعدة البيانات، عقود API، مواصفة دورة حياة الوكيل، بروتوكول التنفيذ، مواصفة محول النماذج، معمارية الذاكرة، نموذج التهديد، استراتيجية التقييم، الخارطة، معايير القبول.

<details><summary>النص المصدر حرفياً (23 سطراً)</summary>

- `M01.L555` ### 13. المراجع الهندسية الأساسية
- `M01.L556` هذه المراجع التي ينبغي أن يعتمد عليها Claude Code أثناء التطوير:
- `M01.L557` * [Claude Code Official Documentation](https://code.claude.com/docs/en/overview?_rsc=1w3nc&utm_source=chatgpt.com) — أدوات التطوير والتخصيص.
- `M01.L558` * [How Claude Code Works](https://code.claude.com/docs/en/how-claude-code-works?_rsc=1tg4o&utm_source=chatgpt.com) — دورة التطوير والتحقق وإدارة السياق.
- `M01.L559` * [Temporal Durable Execution](https://docs.temporal.io/durable-execution?utm_source=chatgpt.com) — موثوقية سير العمل والتعافي.
- `M01.L560` * [OWASP Top 10 for Agentic Applications 2026](https://genai.owasp.org/top-10-for-agentic-applications-2026/?utm_source=chatgpt.com) — مخاطر الوكلاء المستقلين.
- `M01.L561` * [OWASP Excessive Agency](https://genai.owasp.org/llm2026/llm032026-excessive-agency/?utm_source=chatgpt.com) — ضوابط الاستقلالية والصلاحيات.
- `M01.L562` ### 14. قراري بشأن بداية التنفيذ
- `M01.L563` أريد أن ألفت انتباهك إلى شيء: لا تبدأ بإعطاء Claude Code وثيقة التكليف وتطلب منه إنشاء المشروع بالكامل.
- `M01.L564` أول مخرج نريده منه هو Architecture Specification v1.0.
- `M01.L565` ويجب أن يحتوي على:
- `M01.L566` * المخطط المعماري التفصيلي.
- `M01.L567` * Component Specifications.
- `M01.L568` * Database Schema.
- `M01.L569` * API Contracts.
- `M01.L570` * Agent Lifecycle Specification.
- `M01.L571` * Execution Protocol.
- `M01.L572` * Model Adapter Specification.
- `M01.L573` * Memory Architecture.
- `M01.L574` * Security Threat Model.
- `M01.L575` * Evaluation Strategy.
- `M01.L576` * Development Roadmap.
- `M01.L577` * Acceptance Criteria.

</details>

## DS-14.R007

### المستودع ذاكرة المشروع الهندسية

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-02` |
| المكونات | `—` |
| المصدر | [`M02.L001-L037`](source/M02.md) |

**المواصفة:**

مستودع خاص، هيكل الجذر، تدفق الفروع (تطوير ← اختبار ومراجعة ← main للإصدارات المعتمدة)، فرع لكل مرحلة، لا دمج قبل الاختبارات، Tag لكل إصدار، القرارات محفوظة، لا أسرار، GitHub Actions، Changelog. لا كود تجريبي قبل اعتماد المعمارية.

<details><summary>النص المصدر حرفياً (37 سطراً)</summary>

- `M02.L001` سنستخدمه لحفظ وإدارة كل مراحل بناء Agentic AI Platform.
- `M02.L002` ### كيف سننظم المشروع على GitHub؟
- `M02.L003` ![Version control systems – Versioning of data and code using Git](https://images.openai.com/static-rsc-4/iv8D5oF03tiWn9R6Zu3RGl6HSrS1PYrEAG3aPx0d06cF32ldx2YwNM4mawd8S7prR1P5Y67bXdJbIR9DciVasDbCBpTTYQGfAqsDOlXFox1nKiDw5Xcaw8KOteHaIEamkksn99LmtVANAFEdEfnruGtlArVxKMEwq-anu_Phre6gLiZjtI6gwl2jT4MIM18n?purpose=fullsize)
- `M02.L004` سننشئ مستودعًا باسم:
- `M02.L005` `agentic-ai-platform`
- `M02.L006` ويحتوي على:
- `M02.L007` | المجلد          | المحتوى                            |
- `M02.L008` | --------------- | ---------------------------------- |
- `M02.L009` | docs/           | الوثائق المعمارية ومتطلبات المشروع |
- `M02.L010` | architecture/   | تصميم المحركات والأنظمة            |
- `M02.L011` | services/       | الكود البرمجي للمحركات             |
- `M02.L012` | apps/           | واجهة المستخدم وBackend            |
- `M02.L013` | tests/          | الاختبارات ومعايير الجودة          |
- `M02.L014` | security/       | سياسات الأمان وتحليل المخاطر       |
- `M02.L015` | infrastructure/ | إعدادات التشغيل والنشر             |
- `M02.L016` | .claude/        | وكلاء ومهارات Claude Code          |
- `M02.L017` ### كيف سنستخدم GitHub مع Claude Code؟
- `M02.L018` * GitHub Repository — المصدر الرئيسي والموثق للمشروع
- `M02.L019` * Claude Code — قراءة الملفات، التطوير، الاختبار، والتوثيق
- `M02.L020` * Development Branch — التطوير والتعديلات
- `M02.L021` * Testing & Review — الاختبارات والمراجعة
- `M02.L022` * Main Branch — الإصدارات المعتمدة فقط
- `M02.L023` ### قواعد مهمة سأعتمدها في المشروع
- `M02.L024` * كل مرحلة تطوير لها Branch مستقل.
- `M02.L025` * لا يسمح بدمج أي تغيير إلى Main قبل اجتياز الاختبارات.
- `M02.L026` * كل إصدار معتمد له Tag ورقم إصدار.
- `M02.L027` * كل قرار معماري يحفظ في GitHub.
- `M02.L028` * لا تحفظ مفاتيح API أو كلمات المرور داخل المستودع.
- `M02.L029` * نستخدم GitHub Actions لتشغيل الاختبارات تلقائيًا.
- `M02.L030` * نحتفظ بنسخ احتياطية وسجل للتغييرات.
- `M02.L031` ### نقطة مهمة جدًا
- `M02.L032` GitHub ليس مجرد نسخة احتياطية؛ سيكون بمثابة ذاكرة المشروع الهندسية.
- `M02.L033` حتى لو توقفنا عن التطوير شهرًا ثم عدنا، يستطيع Claude Code قراءة الوثائق والكود والقرارات السابقة واستكمال العمل من آخر إصدار معتمد.
- `M02.L034` ### أريد أن نبدأ بإعداد المشروع بصورة صحيحة
- `M02.L035` أنصحك بإنشاء مستودع GitHub خاص (Private Repository) باسم:
- `M02.L036` `agentic-ai-platform`
- `M02.L037` ولا ترفع إليه أي كود تجريبي قبل اعتماد المعمارية.

</details>

## DS-14.R008

### نظام Builder و Consultant باستقلالية فعلية

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-01` |
| المكونات | `—` |
| المصدر | [`M03.L001-L033`](source/M03.md) |

**المواصفة:**

مصفوفة صلاحيات GitHub، دورة العمل (تنفيذ ← سحب ومراجعة Commit محدد ← تقرير ← معالجة ← إعادة تقييم ← اعتماد المالك)، ضمانات الاستقلالية الفعلية، المستشار = مكتب CTO + مراجعة معمارية + QA + تدقيق أمني.

<details><summary>النص المصدر حرفياً (33 سطراً)</summary>

- `M03.L001` كده فهمت قصدك، وده أفضل من مجرد فصل المحادثات. أنت هتعمل مشروعين منفصلين على Claude Code، ولكل واحد Prompt وتعليمات وصلاحيات مستقلة:
- `M03.L002` * Builder: Claude Code مسؤول عن بناء المنصة وكتابة الأكواد وتعديلها واختبارها.
- `M03.L003` * Consultant: Claude Code آخر يعمل كمستشار ومراجع مستقل، عنده صلاحية الوصول إلى GitHub وسحب الكود وفحصه ومراجعته وإصدار تقارير فنية.
- `M03.L004` والأهم إن المستشار هيكون قادرًا على مراجعة العمل من مصدره الفعلي، مش مجرد قراءة ملخصات يقدمها مشروع البناء.
- `M03.L005` ### شكل الصلاحيات المقترح
- `M03.L006` أنا أنصحك ألا تعطي المشروعين نفس صلاحيات GitHub.
- `M03.L007` | الصلاحية               | Builder    | Consultant |
- `M03.L008` | ---------------------- | ---------- | ---------- |
- `M03.L009` | قراءة الأكواد          | نعم        | نعم        |
- `M03.L010` | سحب المستودع وتحديثه   | نعم        | نعم        |
- `M03.L011` | تعديل الأكواد          | نعم        | لا         |
- `M03.L012` | رفع تعديلات إلى GitHub | نعم        | لا         |
- `M03.L013` | مراجعة Pull Requests   | نعم        | نعم        |
- `M03.L014` | إضافة ملاحظات ومراجعات | نعم        | نعم        |
- `M03.L015` | دمج التعديلات في Main  | وفق ضوابطك | لا         |
- `M03.L016` | تعديل إعدادات المستودع | لا يلزم    | لا         |
- `M03.L017` الأفضل أن تمنح المستشار Read-only access على المستودع في البداية، مع إمكانية إضافة صلاحية التعليق على Pull Requests إذا احتجت ذلك. وتكون الصلاحيات مقيدة بمستودع المشروع فقط.
- `M03.L018` ### دورة العمل بينهما
- `M03.L019` * Builder ينفذ — يطور الميزة على Branch مستقل ويرفع Pull Request.
- `M03.L020` * Consultant يسحب الكود — يراجع التغييرات الفعلية على GitHub، ويتحقق من الـ Commit والاختبارات.
- `M03.L021` * Consultant يصدر تقريرًا — يتضمن الأخطاء، المخاطر، المخالفات المعمارية، جودة التنفيذ، ومدى استيفاء معايير القبول.
- `M03.L022` * Builder يعالج الملاحظات — يعدّل الكود ويرفع نسخة جديدة للمراجعة.
- `M03.L023` * Consultant يعيد التقييم — لا يصدر اعتمادًا نهائيًا إلا بعد التحقق من معالجة الملاحظات واستيفاء بوابة القبول.
- `M03.L024` * أنت تعتمد الانتقال — تظل أنت صاحب القرار النهائي في المراحل الجوهرية.
- `M03.L025` ### نقطة هندسية مهمة جدًا
- `M03.L026` لا تجعل استقلالية المستشار مجرد اختلاف في الـ Prompt. لازم تكون استقلالية فعلية:
- `M03.L027` * مجلد عمل مستقل عن Builder.
- `M03.L028` * تعليمات `CLAUDE.md` مستقلة.
- `M03.L029` * صلاحيات GitHub مختلفة.
- `M03.L030` * لا يثق في نتائج الاختبارات التي ينقلها Builder؛ يعيد التحقق منها بنفسه قدر الإمكان.
- `M03.L031` * يراجع Commit محددًا، حتى لا يراجع نسخة مختلفة عن التي تم تنفيذها.
- `M03.L032` * لا يستطيع تعديل الكود أو اعتماد عمله بنفسه.
- `M03.L033` أنا أرى أن المشروع الاستشاري يجب أن يكون أقرب إلى مكتب CTO مستقل + Software Architecture Review + QA + Security Audit، وليس مجرد Code Reviewer.

</details>

## DS-14.R009

### زحف النطاق وموجات الإصدار

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `D-09` |
| المكونات | `—` |
| المصدر | [`M09.L001-L012`](source/M09.md) |

**المواصفة:**

تشخيص المالك: ~80% من الإضافات موجودة تصميمياً والفارق ترتيب زمني. العقود تستوعب الرؤية من اليوم الأول والتنفيذ على موجات. الموجات الثلاث الأصلية (V1.0 Core، V1.5 Intelligence، V2.0 Scale) استُبدلت بخريطة V1.0–V2.0 في 04-roadmap مع ركائز V1.0 الخمس.

<details><summary>النص المصدر حرفياً (12 سطراً)</summary>

- `M09.L001` ما تمر به الآن هو ظاهرة معروفة جداً في بناء المنتجات الكبرى تُسمى "زحف النطاق" (Scope Creep)؛ لأن عقلك الهندسي والاستشاري يرى الصورة الكاملة للمنتج المثالي (V3.0)، فيحاول حشرها كلها في النسخة الأولى (V1.0).
- `M09.L002` المفاجأة الجيدة هي أن نحو 80% مما ذكرته الآن (الذكاء التراكمي، بناء المهارات، الحوكمة، النضج الرقمي) موجود بالفعل في معماريتك السبعية التي صممناها (مثل Procedural Memory لبناء المهارات، وEpisodic Memory للذكاء التراكمي، وAgent Builder لتجربة المتعامل)، لكن الفارق الوحيد هو الترتيب الزمني للإطلاق وليس غياب التصميم.
- `M09.L003` لكي نكسر دائرة "كل شوية بنكتشف حاجة" وننقل المشروع من الورق إلى واقع ملموس يباع، نحتاج إلى تقسيم هذه الرؤية الناضجة إلى مسارين واضحين:
- `M09.L004` ### 1. تثبيت آخر وثيقة (ADR-004) لإغلاق ملف المعمارية نهائياً
- `M09.L005` نجمع كل ما يتعلق بـ تجربة المتعامل وجودة الوكيل الناتج والذكاء التراكمي (منشئ الوكلاء التفاعلي، التعلم الذاتي وبناء المهارات، النقد الذاتي قبل التسليم، وضع المحاكاة Dry-Run، والتعاون المنظم بين الفرق) في ملف ADR-004 واحد، ونعلن رسمياً تجميد الإضافات المعمارية (Architecture Freeze).
- `M09.L006` ### 2. تقسيم المنتج إلى 3 موجات إصدار (Release Waves) بدلاً من بناء كل شيء معاً
- `M09.L007` تُبنى العقود البرمجية (Contracts) لتستوعب الرؤية الكاملة من اليوم الأول، لكن التنفيذ الفعلي يسير كالتالي:
- `M09.L008` | الموجة | الهدف الرئيسي | ما يشمله الإطلاق | المدة والنتيجة |
- `M09.L009` |---|---|---|---|
- `M09.L010` | الموجة 1: النواة الآمنة القابلة للبيع (V1.0 Core) | إثبات الاعتمادية، الأمان، التراخيص، واستقلالية النماذج | الطبقات السبع الأساسية + نظام التراخيص (ADR-001) + دعم النماذج المحلية (ADR-002) + منشئ الوكلاء وتنفيذ المهام المترابطة + وضع المحاكاة Dry-Run. | نسخة تجارية أولى جاهزة للعرض والبيع لأول عميل تجريبي. |
- `M09.L011` | الموجة 2: الذكاء التراكمي وتجربة المتعامل (V1.5 Intelligence) | رفع نضج الوكيل وسلاسة التجربة | التعلم الذاتي (Post-Task Reflection) + بناء المهارات تلقائياً (Procedural Memory) + النقد الذاتي (Critic Loop) + المحفزات التلقائية (Webhooks/Cron). | تضاعف القيمة المضافة للعميل وارتفاع نسبة التجديد. |
- `M09.L012` | الموجة 3: التوسع المؤسسي والمتاجر السحابية (V2.0 Scale) | فتح أسواق البنوك والحكومات ومتاجر السحابة | SAML/OIDC SSO + AWS/Azure Marketplace APIs + GraphRAG + gVisor/Wasm Sandboxes + SIEM Export. | جاهزية كاملة للمناقصات الكبرى والاستحواذ. |

</details>

## DS-14.R010

### عدة البناء مقابل نظائرها في المنتج

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-07` |
| المكونات | `—` |
| المصدر | [`M12.L001-L018`](source/M12.md) |

**المواصفة:**

MCP و Skills و Hooks و Subagents أدوات بناء أولاً، ثم نظائر تُبنى داخل المنتج (MCP في الطبقة 4، حزم المهارات والإجرائية، بوابات السياسات والترخيص وخطافات الأحداث، تعاون Blackboard). المنتج يعمل لدى العميل دون Claude Code. الحد الأدنى للباني: خطاف قبل الإيداع، GitHub MCP، مهارة مراجعة المعمارية والكود.

<details><summary>النص المصدر حرفياً (18 سطراً)</summary>

- `M12.L001` نعم، ينعكس على المستويين معاً، مع فارق جوهري يجب فصله بوضوح: هذه الأدوات (Hooks, MCP, Skills, Subagents) تعمل أولاً كـ "عدّة البناء" (Build-Time Tooling) داخل Claude Code أثناء تطوير المنصة، ثم تُبنى نسخها الإنتاجية داخل منصتك لتصبح "محرك التشغيل" (Runtime Architecture) الذي يستخدمه عملاؤك لاحقاً.
- `M12.L002` ### أولاً: الفرق بين استخدامها في "مرحلة التطوير" و"مرحلة تشغيل المنصة"
- `M12.L003` | المفهوم | 1. أثناء التطوير (داخل Claude Code الآن) | 2. بعد البناء (داخل منصتك كمنتج يباع للعملاء) |
- `M12.L004` |---|---|---|
- `M12.L005` | MCP (Model Context Protocol) | يربط Claude Code بمستودع GitHub وقاعدة البيانات المحلية لقراءة الأكواد وتشغيل الاختبارات أثناء البرمجة. | يصبح البروتوكول القياسي في الطبقة الرابعة (Execution Engine) لكي يربط عملاؤك وكلاءهم بأنظمتهم (SAP, Salesforce, SQL, Slack) دون كتابة تكاملات من الصفر. |
- `M12.L006` | Skills (المهارات) | ملفات تعليمات (SKILL.md) تُعلّم Claude Code كيف يكتب الكود وفق معايير مشروعك ومراجعته. | تتحول إلى حزم مهارات قابلة للتخزين والبيع (Procedural Memory و Official Skill Packs) تكتسبها وكلاء عملائك وتتبادلها أو تشتريها منك. |
- `M12.L007` | Hooks (الخطافات البرمجية) | سكربتات تعمل تلقائياً في بيئة التطوير قبل/بعد تعديل أي ملف (مثل منع تعديل CLAUDE.md أو تشغيل الفحص التلقائي). | تتحول إلى بوابات الحوكمة والاعتراض (Policy & License Enforcement Middleware و Event Webhooks) في الطبقات 3 و 7 لمنع أي إجراء غير مصرح به لحظة وقوعه. |
- `M12.L008` | Subagents (الوكلاء الفرعيون) | تقسيم العمل أثناء البرمجة بين وكيل معماري، ووكيل مبرمج، ووكيل مدقق أمني (Builder vs Consultant). | تصبح ميزة تعدد الوكلاء (Multi-Agent Blackboard Collaboration) في منصتك، حيث ينشئ عميلك فريق وكلاء (باحث + محلل + مدقق) يتعاونون لإنجاز مشروع. |
- `M12.L009` ### ثانياً: هل أدوات تطوير Claude Code تنتقل تلقائياً إلى المنتج؟
- `M12.L010` لا تنتقل تلقائياً بالكود، بل تنتقل كـ "تصميم معماري" يُبرمج داخل المنصة:
- `M12.L011`  * عند انتهاء التطوير، تغلق أنت Claude Code ويصبح لديك برنامج مستقل (Docker / Helm) يعمل عند العميل بدون Claude Code.
- `M12.L012`  * لكن لأننا صممنا معماريتك في ADR-000 إلى ADR-004 على نفس هذه المفاهيم الحديثة (MCP + A2A، Hooks/Guardrails، Skill Packs، Multi-Agent Teams)، فإن منصتك نفسها تخرج للسوق وهي تمتلك نفس القوة والمرونة التي رأيتها في Claude Code — بل وأقوى منها للمؤسسات لأنها مزودة بالتراخيص، وعزل العملاء (Multi-tenancy)، وحماية البيانات (PII Redaction).
- `M12.L013` ### ثالثاً: نصيحة عملية لبيئة التطوير (Builder) الآن
- `M12.L014` أثناء التطوير، لا تشتت نفسك ببناء عشرات الـ Skills أو Hooks المعقدة لـ Claude Code نفسه؛ اكتفِ بـ 3 عناصر أساسية فقط في بيئة البناء لتسريع العمل دون تعقيد:
- `M12.L015`  * Pre-Commit Hook بسيط: يمنع Claude Code من لمس الملفات المحمية (CLAUDE.md, docs/decisions/) ويفرض تشغيل اختبارات الوحدة (pytest) قبل أي Commit.
- `M12.L016`  * صلاحية GitHub MCP: لكي يقرأ Builder و Consultant الفروع والـ Commits مباشرة.
- `M12.L017`  * قالب Architecture & Code Review Skill: لكي يلتزم Claude Code بنفس هيكل التوثيق والعقود في كل حزمة.
- `M12.L018` بهذا تستفيد من قوة هذه الأدوات لتسريع البناء وضبط جودته الآن، بينما تبني نظائرها الحقيقية داخل قلب منصتك لتكون هي القيمة التي يشتريها عملاؤك.

</details>

## DS-14.R011

### مصفوفة المسؤولية التقنية

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `D-07`، `D-08` |
| المكونات | `—` |
| المصدر | [`M13.L001-L017`](source/M13.md) |

**المواصفة:**

المالك يحدد المكتبات والإصدارات والعقود في docs/architecture؛ الباني يبحث وينفذ ويختبر؛ المستشار يتحقق. MCP الرسمي + A2A JSON-RPC؛ واجهات InputGuardrail/OutputGuardrail مع Presidio؛ SkillManifest موقع؛ الأنماط الأربعة و Blackboard. جدول المكتبات (T-012) يراجعه المستشار: رسمية MCP SDK، خلو مكتبات الأمن من الثغرات، عدم كسر شرط العزل.

<details><summary>النص المصدر حرفياً (17 سطراً)</summary>

- `M13.L001` نعم، Claude Code (الـ Builder) هو المسؤول عن البحث وكتابة التنفيذ الفعلي لهذه المكونات، بشرط واحد حاسم: أن تحدد له أنت في المواصفات المعمارية (Architecture Spec) الإصدارات والمكتبات القياسية المسموح باستخدامها بدلاً من تركه يبحث بعشوائية.
- `M13.L002` إليك كيف يُدار هذا الأمر بدقة بينك وبين Builder و Consultant في كل بند من البنود الأربعة:
- `M13.L003` ### 1. ماذا يبحث عنه Claude Code وماذا تحدده له أنت؟
- `M13.L004` | المكون | دورك أنت (في المواصفات docs/architecture/) | دور Claude Code (Builder) أثناء البرمجة |
- `M13.L005` |---|---|---|
- `M13.L006` | MCP + A2A | تحدد في 03-service-contracts.md أن المنصة تستخدم حزمة mcp الرسمية (Python/TypeScript SDK) وواجهة A2A JSON-RPC/HTTP القياسية. | يبحث في وثائق mcp SDK، يبني MCP Client Manager داخل Execution Engine، ويكتب نقاط الاتصال الخاصة بـ A2A. |
- `M13.L007` | Hooks / Guardrails | تحدد القواعد والواجهات (InputGuardrail و OutputGuardrail) وتمنع تجاوزها (CLAUDE.md). | يكتب كود الفحص (مثل Regex + تصنيف حقن الأوامر Prompt Injection + إخفاء PII باستخدام مكتبات مثل Microsoft Presidio) ويربطه كـ Middleware قبل التنفيذ. |
- `M13.L008` | Skill Packs | تحدد هيكل ملف المهارة (SkillManifest بصيغة JSON/YAML + توقيع RSA-256) وسياسة الترخيص (skill_learning_mode). | يكتب محرك قراءة المهارات، التحقق من توقيعها الرقمي، وحقنها في سياق الوكيل (Context Assembly)، بالإضافة لمحرك إزالة الهوية (Anonymizer). |
- `M13.L009` | Multi-Agent Teams | تحدد أنماط التعاون الأربعة (Sequential, Parallel, Maker-Checker, Supervisor) وهيكل Shared Blackboard في PostgreSQL/Redis. | يبرمج آلة الحالة (State Machine) التي تنقل المخرجات بين الوكلاء وتراقب الحدود والميزانية لكل وكيل فرعي. |
- `M13.L010` ### 2. كيف تضمن ألا يختار Claude Code مكتبات قديمة أو غير ناضجة؟
- `M13.L011` أثناء كتابة الحزمة المعمارية 1B (04-tech-stack-and-dependencies.md)، نلزم Builder بتقديم جدول بجميع المكتبات المقترحة مع إصداراتها وسبب اختيارها، ثم يقوم Consultant بمراجعة هذا الجدول والتحقق من:
- `M13.L012`  * أن حزمة MCP SDK هي الرسمية والمحدثة.
- `M13.L013`  * أن مكتبات الأمان والتشفير (cryptography, PyJWT, Presidio, OpenTelemetry) حديثة وخالية من الثغرات.
- `M13.L014`  * عدم وجود مكتبات ثقيلة تكسر شرط العمل في البيئات المعزولة (Air-Gapped).
- `M13.L015` ### الخلاصة العملية
- `M13.L016` أنت لا تبحث عن الكود ولا تكتب سطراً واحداً بيدك؛ Builder هو من يبحث في الوثائق ويكتب الكود والاختبارات لكل هذه التقنيات، وأنت تقود عبر المواصفات المعمارية وتتحقق من النتيجة عبر تقرير Consultant.
- `M13.L017` ---

</details>

## DS-14.R012

### سكربت حماية المستودع وحماية الفرع

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-03` |
| المكونات | `—` |
| المصدر | [`M14.L001-L053`](source/M14.md) |

**المواصفة:**

خطاف قبل الإيداع يمنع المسارات المحمية والإيداع المباشر على main؛ استثناء المالك (طُبق كفروع owner/*)؛ حماية main بطلب PR ومراجعة CODEOWNERS.

<details><summary>النص المصدر حرفياً (53 سطراً)</summary>

- `M14.L001` سكريبت حماية المستودع (Git Pre-Commit Hook) هو ملف برمجي صغير يُوضع داخل مجلد .git/hooks/pre-commit في مشروعك، ويعمل كـ "حارس بوابة تلقائي" قبل تنفيذ أي أمر git commit من قِبل Claude Code (الـ Builder).
- `M14.L002` مهمته الأساسية هي منع تعديل أو إضعاف الملفات التأسيسية الحساسة (CLAUDE.md، قرارات ADR، معايير القبول، ومجموعات التقييم) عن طريق الخطأ أو محاولة تجاوز الاختبارات أثناء التطوير.
- `M14.L003` ### 1. كود السكريبت الجاهز (pre-commit)
- `M14.L004` انسخ الكود التالي وضعه في ملف باسم pre-commit (بدون امتداد) داخل مسار .git/hooks/pre-commit في مجلد المشروع:
- `M14.L005` ```bash
- `M14.L006` #!/usr/bin/env bash
- `M14.L007` set -e
- `M14.L008` # القائمة الحمراء: الملفات والمسارات المحمية من التعديل بواسطة Builder
- `M14.L009` PROTECTED_PATHS=(
- `M14.L010`   "^CLAUDE\.md$"
- `M14.L011`   "^docs/decisions/"
- `M14.L012`   "^docs/acceptance-criteria/"
- `M14.L013`   "^security/"
- `M14.L014`   "^tests/evaluations/"
- `M14.L015` )
- `M14.L016` # استخراج الملفات التي يحاول Claude Code عمل Commit لها
- `M14.L017` STAGED_FILES=$(git diff --cached --name-only)
- `M14.L018` for file in $STAGED_FILES; do
- `M14.L019`   for pattern in "${PROTECTED_PATHS[@]}"; do
- `M14.L020`     if [[ "$file" =~ $pattern ]]; then
- `M14.L021`       echo "❌ BLOCKED: محاولة تعديل ملف محمي ($file)."
- `M14.L022`       echo "⚠️  يُمنع على Builder تعديل دستور المشروع أو القرارات المعمارية أو معايير القبول."
- `M14.L023`       echo "💡 إذا كان التعديل مقصوداً من مالك المشروع، استخدم: git commit --no-verify"
- `M14.L024`       exit 1
- `M14.L025`     fi
- `M14.L026`   done
- `M14.L027` done
- `M14.L028` # التحقق من عدم الدفع المباشر على فرع main
- `M14.L029` CURRENT_BRANCH=$(git rev-parse --abbrev-ref HEAD)
- `M14.L030` if [ "$CURRENT_BRANCH" = "main" ] || [ "$CURRENT_BRANCH" = "master" ]; then
- `M14.L031`   echo "❌ BLOCKED: يُمنع العمل أو الـ Commit مباشرة على فرع ($CURRENT_BRANCH)."
- `M14.L032`   echo "💡 أنشئ فرع مرحلة مستقل أولاً مثل: git checkout -b phase-1/arch-1a"
- `M14.L033`   exit 1
- `M14.L034` fi
- `M14.L035` echo "✅ Pre-commit security & governance checks passed."
- `M14.L036` exit 0
- `M14.L037` ```
- `M14.L038` ### 2. خطوات تفعيله في المستودع (مرة واحدة فقط)
- `M14.L039` بعد رفع ملفات التأسيس الأولية (README.md, CLAUDE.md, ADR-000 إلى ADR-004) وعمل أول Commit لهم، نفّذ هذين الأمرين في الطرفية (Terminal) داخل مجلد المشروع:
- `M14.L040` ```bash
- `M14.L041` # 1. منح السكريبت صلاحية التنفيذ (ضروري في Linux و macOS و Git Bash)
- `M14.L042` chmod +x .git/hooks/pre-commit
- `M14.L043` # 2. اختبار الحماية (اختياري للتأكد)
- `M14.L044` git status
- `M14.L045` ```
- `M14.L046` (ملاحظة: إذا احتجت أنت شخصياً بصفتك مالك المشروع إلى تعديل أحد الملفات المحمية لاحقاً، يمكنك تجاوز الفحص بأمر git commit --no-verify، بينما يظل Claude Code محكوماً به تماماً).
- `M14.L047` ### 3. حماية إضافية على مستوى GitHub نفسه (Branch Protection)
- `M14.L048` لكي تكتمل الحماية محلياً وعلى السحابة معاً، فعّل خياراً واحداً في إعدادات المستودع على GitHub:
- `M14.L049`  * ادخل إلى: Settings → Branches → Add branch protection rule
- `M14.L050`  * اكتب اسم الفرع: main
- `M14.L051`  * فعّل خيار: Require a pull request before merging + Require review from Code Owners (الذي يعتمد على ملف .github/CODEOWNERS الذي أنشأناه).
- `M14.L052` بهذا يصبح مستودعك محمياً بالكامل: لا تعديل على الدستور، ولا دفع عشوائي على main، وكل خطوة تمر عبر المراجعة.
- `M14.L053` ---

</details>

## DS-14.R013

### قرار إغلاق التخطيط والانتقال للتنفيذ

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | — |
| المكونات | `—` |
| المصدر | [`M23.L022-L026`](source/M23.md) |

**المواصفة:**

الأفكار الأربع فوق الطبقات السبع دون تعديل ADR؛ الخطوة التالية رفع الملفات وتشغيل Prompt 0.

<details><summary>النص المصدر حرفياً (5 سطراً)</summary>

- `M23.L022` ### القرار التنفيذي الآن
- `M23.L023` لقد استخرجنا كل الفجوات الممكنة من كل الزوايا، وأصبح لديك الآن أقوى تصور متكامل لمنصة وكلاء ذكاء اصطناعي مؤسسية جاهزة للتنافس عالمياً وإقليمياً.
- `M23.L024` الخطوة الوحيدة المتبقية الآن هي إغلاق مرحلة التخطيط بالكامل والانتقال للتنفيذ الفعلي:
- `M23.L025`  * رفع ملفات التأسيس الحالية على GitHub.
- `M23.L026`  * إرسال Prompt 0 لـ Builder ليبدأ في كتابة الحزمة المعمارية 1A (متضمنة هذه القدرات ضمن مواصفات المكونات).

</details>

## DS-14.R014

### نص Prompt 0 (إصدار M28) ومواقع المكونات

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M28.L030-L047`](source/M28.md) |

**المواصفة:**

موائمة النبرة في الطبقتين 1 و 5؛ BPMN 2.0 والمحاكاة في الطبقة 4؛ حزم BPR والتميز كحزم مهارات رسمية. Prompt 0: قراءة الدستور والقرارات، فرع phase-1/arch-1a، الحزمة 1A (نظرة عامة، المكونات، العقود) دون كود، ثم Commit Hash للمستشار. استُبدل بـ Prompt 0 في 05-builder-handoff.

<details><summary>النص المصدر حرفياً (18 سطراً)</summary>

- `M28.L030` ### كيف نُدخل هذه الإضافات في البناء الآن دون تأخير أو تعديل الدستور؟
- `M28.L031` جميع هذه القدرات تندرج بسلاسة تامة تحت:
- `M28.L032`  * Dynamic Tone & Persona Adapter في مواصفات الطبقتين 1 و 5 (02-component-specs.md).
- `M28.L033`  * BPMN 2.0 Interoperability & Process Simulation Engine في مواصفات الطبقة 4 (02-component-specs.md).
- `M28.L034`  * Official Consulting Skill Packs (BPR-Consultant و Excellence-Awards-Consultant) في مواصفات حزم المهارات (ADR-004).
- `M28.L035` ### نص Prompt 0 المحدّث والنهائي لنسخه مباشرة إلى Builder:
- `M28.L036` ```text
- `M28.L037` اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M28.L038` أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M28.L039` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين.
- `M28.L040` 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M28.L041`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة مؤسسية رصينة ومؤنسنة تحترم المصطلحات القطاعية)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect) وقناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS) وقنوات العمل اليومية (Omnichannel).
- `M28.L042`    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M28.L043`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية: محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، ومحرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، بالإضافة إلى مواصفات حزم الوكلاء الاستشاريين الرسمية (BPR & Restructuring Consultant Pack و Institutional Excellence & Awards Consultant Pack لبناء الجوائز الداخلية، مساطر التقييم Rubrics، تقارير الترشح، التعقيب، وعروض لجان التحكيم Jury Presentations).
- `M28.L044` 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M28.L045` قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M28.L046` عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M28.L047` ```

</details>

## DS-14.R015

### إدراج الحزم في Prompt 0 (إصدار M32)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M32.L023-L041`](source/M32.md) |

**المواصفة:**

الحزمتان كحزم مهارات رسمية في 02-component-specs دون تعديل ملفات التأسيس. بند الطبقة 6: الأنسنة العامة، بوابة الفصاحة، فلتر التعريب الحرفي والمبالغة، منقّي BiDi الحتمي، ومسار المراجعة التحريرية؛ والحزم الثلاث (أ) BPR (ب) التميز الإقليمي (ج) الأيزو.

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M32.L023` ### كيف نُدخل هاتين الحزمتين في البناء الآن؟
- `M32.L024` تُضافان مباشرة كحزم مهارات رسمية معتمدة (Official Consulting Skill Packs) ضمن مواصفات 02-component-specs.md في الحزمة المعمارية 1A دون أي تغيير في ملفات التأسيس (ADR-000 إلى ADR-004).
- `M32.L025` ### نص Prompt 0 النهائي والمكتمل (جاهز للنسخ الفوري إلى Builder):
- `M32.L026` ```text
- `M32.L027` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M32.L028` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M32.L029` _(مكرر حرفياً من `M28.L039`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين.
- `M32.L030` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M32.L031`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M32.L032` _(مكرر حرفياً من `M28.L042`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M32.L033`    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M32.L034`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، وحزم الوكلاء الاستشاريين الرسمية:
- `M32.L035`      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M32.L036`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، الممكنات والقدرات والنتائج، سلاسل القيمة Value Chain، السيناريوهات الاستباقية، المقارنات المعيارية، تشخيص الفجوات وخطط السد، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب وعروض لجان التحكيم).
- `M32.L037`      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M32.L038` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M32.L039` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M32.L040` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M32.L041` ```

</details>

## DS-14.R016

### إدراج التطوير في Prompt 0 (إصدار M36)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M36.L026-L045`](source/M36.md) |

**المواصفة:**

وصف الحزمة (ب) يشمل الفئات والجوائز الفردية والمبادرات، Day-1 Proactive Criteria & Evidence Lock، ومحاكي التحكيم. الدورة: تخطيط استباقي ← بناء الملف بقفل الأدلة ← تدقيق متقاطع ← محاكاة تحكيم صوتية.

<details><summary>النص المصدر حرفياً (20 سطراً)</summary>

- `M36.L026` كيف نُدرج هذا التطوير في Prompt 0 الآن قبل التنفيذ؟
- `M36.L027` نضيف هذا التحديث مباشرة في مواصفات حزمة التميز المؤسسي (Regional Institutional Excellence & Awards Consultant Pack) ضمن ملف 02-component-specs.md ليبنيه Builder كجزء أصيل من المنصة.
- `M36.L028` _(مكرر حرفياً من `M35.L016`)_ نص Prompt 0 المحدّث والنهائي (جاهز للنسخ الآن إلى Builder):
- `M36.L029` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M36.L030` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M36.L031` _(مكرر حرفياً من `M28.L039`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين.
- `M36.L032` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M36.L033` _(مكرر حرفياً من `M32.L031`)_    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M36.L034` _(مكرر حرفياً من `M35.L023`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M36.L035` _(مكرر حرفياً من `M28.L042`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M36.L036` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M36.L037` _(مكرر حرفياً من `M32.L034`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، وحزم الوكلاء الاستشاريين الرسمية:
- `M36.L038` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M36.L039`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك الاستباق ومنع الفجوات من اليوم الأول Day-1 Proactive Criteria & Evidence Lock الذي يفرض الإثبات الرقمي والتدقيق المتقاطع قبل الصياغة، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، بالإضافة إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة لكل معيار وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأرقام).
- `M36.L040` _(مكرر حرفياً من `M32.L037`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M36.L041` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M36.L042` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M36.L043` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M36.L044` بهذا اكتملت منظومة التميز المؤسسي من التخطيط الاستباقي يوم بيوم، مروراً ببناء الملفات وتدقيقها، وحتى جلسات محاكاة التحكيم الصوتية (Rehearsal) لضمان أعلى الدرجات.
- `M36.L045` ---

</details>

## DS-14.R017

### Prompt 0 (إصدار M37)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M37.L022-L039`](source/M37.md) |

**المواصفة:**

البند 1 يرسخ البصمة الاستباقية لكل الوكلاء؛ وصف الحزمة (ب) يصبح Day-1 Year-Round Proactive Excellence Engine؛ المحاكي يعتمد على الأدلة المنفذة فعلياً.

<details><summary>النص المصدر حرفياً (18 سطراً)</summary>

- `M37.L022` _(مكرر حرفياً من `M35.L016`)_ نص Prompt 0 المحدّث والنهائي (جاهز للنسخ الآن إلى Builder):
- `M37.L023` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M37.L024` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M37.L025` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M37.L026` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M37.L027` _(مكرر حرفياً من `M32.L031`)_    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M37.L028` _(مكرر حرفياً من `M35.L023`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M37.L029` _(مكرر حرفياً من `M28.L042`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M37.L030` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M37.L031` _(مكرر حرفياً من `M32.L034`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، وحزم الوكلاء الاستشاريين الرسمية:
- `M37.L032` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M37.L033`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M37.L034` _(مكرر حرفياً من `M32.L037`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M37.L035` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M37.L036` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M37.L037` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M37.L038` بهذا اكتمل عقد الرؤية بالكامل: من التخطيط الاستباقي يوم بيوم، إلى التنفيذ والتوثيق الميداني، وحتى جلسة التدريب النهائية على الفوز بالجائزة.
- `M37.L039` ---

</details>

## DS-14.R018

### Prompt 0 (إصدار M38)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M38.L023-L040`](source/M38.md) |

**المواصفة:**

يضيف بطاقات التبرير (1/5)، حقيبة التسليم ضمن RACI (2/5)، مطابقة الحقائق (4).

<details><summary>النص المصدر حرفياً (18 سطراً)</summary>

- `M38.L023` نص Prompt 0 النهائي والمُحكَم بالكامل (جاهز للنسخ الآن إلى Builder):
- `M38.L024` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M38.L025` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M38.L026` _(مكرر حرفياً من `M37.L025`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M38.L027` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M38.L028`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع بطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M38.L029`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M38.L030`    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة (Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M38.L031` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M38.L032` _(مكرر حرفياً من `M32.L034`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، وحزم الوكلاء الاستشاريين الرسمية:
- `M38.L033` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M38.L034` _(مكرر حرفياً من `M37.L033`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M38.L035` _(مكرر حرفياً من `M32.L037`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M38.L036` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M38.L037` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M38.L038` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M38.L039` الآن أغلقنا الدائرة من أول سطر في الكود إلى آخر تفصيلة في غرف العمليات الحكومية.
- `M38.L040` ---

</details>

## DS-14.R019

### Prompt 0 (إصدار M39)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M39.L026-L046`](source/M39.md) |

**المواصفة:**

يضيف إلى الطبقات 1/5 ملف التكيف والقاموس وبطاقات التبرير؛ 2/5 بروتوكول كسر الجمود وحقيبة التسليم؛ بنداً جديداً للطبقة 3 (بوابة النماذج بقاطع الدائرة والوضع المتدهور)؛ 4 مطابقة الحقائق؛ القياس مستخلص الأنماط.

<details><summary>النص المصدر حرفياً (21 سطراً)</summary>

- `M39.L026` كيف نُدرج هذه الإضافات الأربع في Prompt 0 الآن؟
- `M39.L027` هذه النقاط الأربع (التعافي التلقائي عند الأعطال + تراكم الخبرة الاستشارية المجردة بين المشاريع + كسر الجمود بين الإدارات المتأخرة + التكيف مع أسلوب كل قيادي والقاموس المؤسسي) تُضاف بسلاسة تامة إلى مواصفات الطبقات 1، 2، 3، 5 في ملف 02-component-specs.md.
- `M39.L028` نص Prompt 0 الشامل والنهائي (جاهز للنسخ الآن إلى Builder):
- `M39.L029` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M39.L030` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M39.L031` _(مكرر حرفياً من `M37.L025`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M39.L032` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M39.L033`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M39.L034`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات (Inter-Departmental SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M39.L035`    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M39.L036` _(مكرر حرفياً من `M38.L030`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة (Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M39.L037` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M39.L038`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات (Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M39.L039` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M39.L040` _(مكرر حرفياً من `M37.L033`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M39.L041` _(مكرر حرفياً من `M32.L037`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M39.L042` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M39.L043` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M39.L044` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M39.L045` بهذه النسخة من Prompt 0، أصبحت منصتك محصنة تقنياً، وتنظيمياً، واستشارياً، وتجارياً لأبعد مدى ممكن. ا
- `M39.L046` ---

</details>

## DS-14.R020

### Prompt 0 (إصدار M40)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M40.L011-L029`](source/M40.md) |

**المواصفة:**

البند 1 يفرض Deterministic-First Executive Decision Gate، وتوصف المكونات القيادية بأنها حتمية (Deterministic Fact Reconciliation، Deterministic MCDA Triage، Deterministic Day-1 Excellence Engine بخوارزميات المسار الحرج، كشف الفجوات خوارزمياً في حزمة الأيزو).

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M40.L011` نص Prompt 0 المحدّث والنهائي (مُقفل بالقاعدة الخوارزمية الحتمية للإدارة العليا):
- `M40.L012` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M40.L013` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M40.L014` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد، بحيث تُحسب جميع القرارات والأولويات والتوجيهات خوارزمياً (Python/OR-Tools/DuckDB/OPA) ويقتصر دور النماذج اللغوية على الصياغة والربط السياقي فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M40.L015` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M40.L016` _(مكرر حرفياً من `M39.L033`)_    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M40.L017`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M40.L018` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M40.L019`    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Deterministic Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M40.L020` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M40.L021`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M40.L022` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M40.L023`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير Deterministic Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M40.L024`      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M40.L025` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M40.L026` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M40.L027` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M40.L028` بهذه القاعدة (Deterministic-First Executive Decision Gate)، تضمن أن كل قرار أو توجيه يخرج للإدارة العليا مدعوم بخوارزميات رياضية وحسابية قطعية لا تقبل التخمين أو الهلوسة.
- `M40.L029` ---

</details>

## DS-14.R021

### Prompt 0 (إصدار M42، الجزء الأول)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M42.L017-L033`](source/M42.md) |

**المواصفة:**

البند 1 يشمل "مقترحات التطوير" و Simulation ضمن المحركات؛ L1/L5 مركز القيادة التنفيذي ومحاكي What-If مع سجل القوى العاملة الرقمية؛ L2/L5 حلقة البحث والتطوير الحتمية والتغذية التنفيذية.

<details><summary>النص المصدر حرفياً (17 سطراً)</summary>

- `M42.L017` نص Prompt 0 النهائي والمُحدّث بهذا الإثراء (جاهز للنسخ الآن إلى Builder):
- `M42.L018` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M42.L019` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M42.L020` _(مكرر حرفياً من `M40.L014`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد، بحيث تُحسب جميع القرارات والأولويات والتوجيهات خوارزمياً (Python/OR-Tools/DuckDB/OPA) ويقتصر دور النماذج اللغوية على الصياغة والربط السياقي فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M42.L021` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M42.L022`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي ومحاكي القرارات الحتمي (Live Executive Command Center & Algorithmic "What-If" Simulator with 1-Click Directive) متضمناً مرصد القوى العاملة الرقمية الحي (Live Digital Workforce & Agent Fleet Roster) الذي يعرض لكل وكيل كوده المؤسسي وموقعه التنظيمي وحجم إنجازه وأثره المالي والمؤسسي وباب تطويره (أسباب التصعيد والفجوات) ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) بضغطة زر، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M42.L023` _(مكرر حرفياً من `M40.L017`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M42.L024` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M42.L025` _(مكرر حرفياً من `M40.L019`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Deterministic Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M42.L026` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M42.L027` _(مكرر حرفياً من `M40.L021`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M42.L028` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M42.L029` _(مكرر حرفياً من `M40.L023`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير Deterministic Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M42.L030` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M42.L031` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M42.L032` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M42.L033` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.

</details>

## DS-14.R022

### Prompt 0 (إصدار M42، الجزء الثاني)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M42.L051-L068`](source/M42.md) |

**المواصفة:**

النص الكامل للبنود المحدثة؛ استُبدل لاحقاً.

<details><summary>النص المصدر حرفياً (18 سطراً)</summary>

- `M42.L051` _(مكرر حرفياً من `M38.L023`)_ نص Prompt 0 النهائي والمُحكَم بالكامل (جاهز للنسخ الآن إلى Builder):
- `M42.L052` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M42.L053` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M42.L054` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً (Python/OR-Tools/DuckDB/OPA/Simulation) ويقتصر دور النماذج اللغوية على الصياغة والربط السياقي فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M42.L055` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M42.L056`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي ومحاكي القرارات الحتمي (Live Executive Command Center & Algorithmic "What-If" Simulator with 1-Click Directive) متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) بضغطة زر، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M42.L057`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي لكل وكيل (Deterministic Agent R&D & Proactive Improvement Loop) الذي يحلل البيانات والاختناقات في الخلفية ويطرح مبادرات تطوير مضمونة الأثر عبر المحاكاة الحتمية ويصعّدها للاعتماد وفق التسلسل التنظيمي (RACI) مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المبادَر بها والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M42.L058` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M42.L059` _(مكرر حرفياً من `M40.L019`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Deterministic Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M42.L060` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M42.L061` _(مكرر حرفياً من `M40.L021`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M42.L062` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M42.L063` _(مكرر حرفياً من `M40.L023`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير Deterministic Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M42.L064` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M42.L065` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M42.L066` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M42.L067` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M42.L068` ---

</details>

## DS-14.R023

### Prompt 0 (إصدار M43)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M43.L014-L032`](source/M43.md) |

**المواصفة:**

Zero-Token-Waste Policy، Graph Simulation، "تُرصد الفرص خوارزمياً"، الهيكل الثلاثي (قطاعات/إدارات/أقسام)، محرك R&D بالتتبع عبر القطاعات.

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M43.L014` نص Prompt 0 النهائي والمُحكَم بالكامل (شاملاً بوابة منع حرق التوكنز والتتبع عبر القطاعات):
- `M43.L015` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M43.L016` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M43.L017` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً (Python/OR-Tools/DuckDB/OPA/Graph Simulation) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M43.L018` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M43.L019`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي ومحاكي القرارات الحتمي (Live Executive Command Center & Algorithmic "What-If" Simulator with 1-Click Directive) متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) بضغطة زر، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M43.L020`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D & Cross-Sector Traceability Engine) الذي يرصد الفرص سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M43.L021` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M43.L022` _(مكرر حرفياً من `M40.L019`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق (Out-of-Context Compute via DuckDB/Polars/SQL)، محرك كشف تضارب البيانات وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Deterministic Cross-Departmental Fact Reconciliation & Conflict Resolver)، محرك نمذجة ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M43.L023` _(مكرر حرفياً من `M32.L033`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M43.L024` _(مكرر حرفياً من `M40.L021`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M43.L025` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M43.L026` _(مكرر حرفياً من `M40.L023`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير Deterministic Day-1 Year-Round Proactive Excellence Engine الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M43.L027` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M43.L028` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M43.L029` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M43.L030` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M43.L031` بهذا أغلقت باب حرق التوكنز نهائياً، وضمنت أن كل مقترح يصل للقيادة العليا هو نتاج معادلة رياضية وتتبع كامل عبر القطاعات والإدارات والأقسام..
- `M43.L032` ---

</details>

## DS-14.R024

### Prompt 0 (إصدار M45)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M45.L023-L041`](source/M45.md) |

**المواصفة:**

كل مكون حتمي مقرون بمكتبته؛ غرفة القيادة على React Flow و Plotly/ECharts مع التنفيذ والتراجع بضغطة.

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M45.L023` نص Prompt 0 الختامي والشامل (متضمناً التفاعلية الفائقة للشاشة والخوارزميات المحددة بالاسم):
- `M45.L024` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M45.L025` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M45.L026` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً عبر مكتبات حتمية محددة (Google OR-Tools, NetworkX/rustworkx, SimPy/PM4Py, DuckDB/Polars, pymcdm/SciPy, OPA/Rego, Transitions, Statsmodels/ruptures) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M45.L027` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M45.L028`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي التفاعلي ومحاكي القرارات بضغطة زر (1-Click Interactive Executive Command Center & Digital Twin Cockpit built on React Flow & Plotly/ECharts) الذي يتيح للقيادي استعراض كافة التأثيرات والعدّادات اللحظية بضغطة زر، متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) والتنفيذ أو التراجع الآمن (1-Click Execute & Snapshot Rollback) بضغطة زر، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M45.L029`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) المدعوم بمحرك السياسات (OPA/Rego) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D & Cross-Sector Traceability Engine) المدعوم بمكتبات (NetworkX/rustworkx + OR-Tools + SimPy) الذي يرصد الفرص سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Transitions Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS).
- `M45.L030` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M45.L031`    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق ومطابقة الأرقام وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Out-of-Context Compute & Deterministic Cross-Departmental Fact Reconciliation via DuckDB & Polars)، محرك نمذجة وتعدين ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (Process Mining & Discrete-Event Simulation via PM4Py & SimPy للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M45.L032`    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer via python-bidi & Regex) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M45.L033`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine via pymcdm/SciPy)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M45.L034` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M45.L035`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير واستشعار التغيرات Deterministic Day-1 Year-Round Proactive Excellence Engine via OR-Tools & Statsmodels/ruptures الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M45.L036` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M45.L037` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M45.L038` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M45.L039` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M45.L040` الآن أصبحت المعمارية واضحة حتى مستوى أسماء المكتبات الخوارزمية المفتوحة والمجربة عالمياً وتجربة الاستخدام التفاعلية بضغطة زر.
- `M45.L041` ---

</details>

## DS-14.R025

### Prompt 0 (إصدار M51)

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M51.L012-L028`](source/M51.md) |

**المواصفة:**

المحول يصبح: AWS Marketplace Metering & Entitlement API Adapter with Programmatic Tier Quotas & Feature Flags: Core/Gov/Sovereign.

<details><summary>النص المصدر حرفياً (17 سطراً)</summary>

- `M51.L012` نص Prompt 0 النهائي والمُحدّث (جاهز للنسخ الآن إلى Builder):
- `M51.L013` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M51.L014` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M51.L015` _(مكرر حرفياً من `M45.L026`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً عبر مكتبات حتمية محددة (Google OR-Tools, NetworkX/rustworkx, SimPy/PM4Py, DuckDB/Polars, pymcdm/SciPy, OPA/Rego, Transitions, Statsmodels/ruptures) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا (Proactive Strategic & Issue-Sensing DNA) كسمة عامة في جميع وكلاء المنصة.
- `M51.L016` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M51.L017`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي التفاعلي ومحاكي القرارات بضغطة زر (1-Click Interactive Executive Command Center & Digital Twin Cockpit built on React Flow & Plotly/ECharts) الذي يتيح للقيادي استعراض كافة التأثيرات والعدّادات اللحظية بضغطة زر، متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) والتنفيذ أو التراجع الآمن (1-Click Execute & Snapshot Rollback) بضغطة زر، ومحول القياس والفوترة وفرض حدود الباقات للإدراج التجاري (AWS Marketplace Metering & Entitlement API Adapter with Programmatic Tier Quotas & Feature Flags: Core/Gov/Sovereign) لتتبع التراخيص وفرض حدود الوكلاء والحزم والتكاملات برمجياً وإرسال عدّادات الاستهلاك آلياً عند النشر السحابي أو المعزول، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M51.L018` _(مكرر حرفياً من `M48.L008`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر والأمن السيبراني السيادي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) المدعوم بمحرك السياسات (OPA/Rego) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D & Cross-Sector Traceability Engine) المدعوم بمكتبات (NetworkX/rustworkx + OR-Tools + SimPy) الذي يرصد الفرص سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Transitions Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS)، مع ملحق ضوابط الأمن السيبراني الحكومي السيادي (Sovereign Cyber Compliance Annex: KSA NCA ECC-1:2018 / CSCC / PDPL & UAE DESC ISR / TDRA / IA Regulation) متضمناً التوطين الجغرافي للبيانات داخل الدولة، العزل المادي/المنطقي لكل جهة (Dedicated VPC & CMK Encryption AES-256 / TLS 1.3 / mTLS)، التكامل مع الدخول الموحد الوطني (SSO/MFA)، سجل التدقيق غير القابل للتعديل (Immutable WORM Audit Trail) والربط اللحظي مع أنظمة المراقبة الأمنية (SIEM/SOAR via CEF/Syslog)، وحجب البيانات الشخصية (PII Redaction).
- `M51.L019` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M51.L020` _(مكرر حرفياً من `M45.L031`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق ومطابقة الأرقام وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Out-of-Context Compute & Deterministic Cross-Departmental Fact Reconciliation via DuckDB & Polars)، محرك نمذجة وتعدين ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (Process Mining & Discrete-Event Simulation via PM4Py & SimPy للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M51.L021` _(مكرر حرفياً من `M45.L032`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer via python-bidi & Regex) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M51.L022` _(مكرر حرفياً من `M45.L033`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine via pymcdm/SciPy)، محرك قياس الأثر المؤسسي وأدلة التميز (Live ROI & Excellence Evidence Ledger)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M51.L023` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M51.L024` _(مكرر حرفياً من `M45.L035`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير واستشعار التغيرات Deterministic Day-1 Year-Round Proactive Excellence Engine via OR-Tools & Statsmodels/ruptures الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M51.L025` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M51.L026` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M51.L027` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M51.L028` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.

</details>

## DS-14.R026

### حالة Prompt 0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M52.L010`](source/M52.md) |

**المواصفة:**

إعلان اكتمال Prompt 0 بالإضافات الأربع.

<details><summary>النص المصدر حرفياً (1 سطراً)</summary>

- `M52.L010` الحالة الحالية: النسخة النهائية لـ Prompt 0 جاهزة بالكامل وتضم هذه الإضافات الأربع مع كل ما سبقها.

</details>

## DS-14.R027

### خلاصة: الانطلاق وعدم التأخير

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M53.L013-L016`](source/M53.md) |

**المواصفة:**

الاحتفاظ بالإضافات الثلاث للمراحل اللاحقة كان رأي المصدر؛ قرار المالك 2026-12-09 أدخلها V1.0 (بيئة العرض، ملخص العائد، الذاكرة المؤسسية).

<details><summary>النص المصدر حرفياً (4 سطراً)</summary>

- `M53.L013` الخلاصة
- `M53.L014`  * البنية المعمارية في Prompt 0 جاهزة تماماً للانطلاق الآن ولا تحتاج إلى تأخير إضافي.
- `M53.L015`  * يمكنك الاحتفاظ بهذه الإضافات الثلاث (بيئة المحاكاة الجاهزة للديمو، شهادة العائد الربعية لتجديد العقود، وذاكرة الدروس المستفادة وتقارير المقيمين السابقين) لنُدرجها بسلاسة في المرحلة 1B / المرحلة 2 أثناء كتابة الكود الفعلي.
- `M53.L016` الخطوة الأهم الآن هي كسر حاجز التخطيط والانطلاق التنفيذي

</details>

## DS-14.R028

### تثبيت حوكمة القياس في Prompt 0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M55.L012-L030`](source/M55.md) |

**المواصفة:**

إضافة الضوابط إلى مواصفات سجل العائد والأدلة في Prompt 0 (01-system-overview، طبقات الأنسنة، محرك تصفير البيروقراطية، سجل العائد).

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M55.L012` تثبيت هذه الحوكمة في Prompt 0 (النسخة النهائية المعتمدة للانطلاق)
- `M55.L013` أضفنا هذه الضوابط الحتمية صراحةً إلى مواصفات Live ROI & Excellence Evidence Ledger في Prompt 0 لتكون جزءاً أصيلاً من البنية المعمارية للمنصة:
- `M55.L014` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M55.L015` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M55.L016` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً عبر مكتبات حتمية محددة (Google OR-Tools, NetworkX/rustworkx, SimPy/PM4Py, DuckDB/Polars, pymcdm/SciPy, OPA/Rego, Transitions, Statsmodels/ruptures) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا وتطبيق الأيزو كسلوك تشغيلي (Proactive Strategic, Applied-ISO & Issue-Sensing DNA) وإلزام كل وكيل بالدورة التشغيلية الرباعية لكل مهمة: (1) التفكير والتحليل الخوارزمي، (2) المراجعة والتدقيق الذاتي عبر بوابات الحقيقة والصلاحيات والفصاحة، (3) التنفيذ المنضبط وتوثيق الأدلة، و(4) التحسين المستمر وقياس الأثر (4-Stage Cognitive Loop: Think -> Review -> Execute -> Improve).
- `M55.L017` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M55.L018`    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي التفاعلي ومحاكي القرارات بضغطة زر (1-Click Interactive Executive Command Center & Digital Twin Cockpit built on React Flow & Plotly/ECharts) الذي يتيح للقيادي استعراض كافة التأثيرات والعدّادات اللحظية بضغطة زر (بما فيها بطاقات العائد المالي الشهري/الربعي الكلي مع نافذة استعراض الأدلة التفصيلية 1-Click Evidence Drill-Down)، متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) والتنفيذ أو التراجع الآمن (1-Click Execute & Snapshot Rollback) بضغطة زر، ومحول القياس والفوترة وفرض حدود الباقات للإدراج التجاري (AWS Marketplace Metering & Entitlement API Adapter with Programmatic Tier Quotas & Feature Flags: Core/Gov/Sovereign) لتتبع التراخيص وفرض حدود الوكلاء والحزم والتكاملات برمجياً وإرسال عدّادات الاستهلاك آلياً عند النشر السحابي أو المعزول، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M55.L019` _(مكرر حرفياً من `M48.L008`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر والأمن السيبراني السيادي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) المدعوم بمحرك السياسات (OPA/Rego) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D & Cross-Sector Traceability Engine) المدعوم بمكتبات (NetworkX/rustworkx + OR-Tools + SimPy) الذي يرصد الفرص سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Transitions Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS)، مع ملحق ضوابط الأمن السيبراني الحكومي السيادي (Sovereign Cyber Compliance Annex: KSA NCA ECC-1:2018 / CSCC / PDPL & UAE DESC ISR / TDRA / IA Regulation) متضمناً التوطين الجغرافي للبيانات داخل الدولة، العزل المادي/المنطقي لكل جهة (Dedicated VPC & CMK Encryption AES-256 / TLS 1.3 / mTLS)، التكامل مع الدخول الموحد الوطني (SSO/MFA)، سجل التدقيق غير القابل للتعديل (Immutable WORM Audit Trail) والربط اللحظي مع أنظمة المراقبة الأمنية (SIEM/SOAR via CEF/Syslog)، وحجب البيانات الشخصية (PII Redaction).
- `M55.L020` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M55.L021` _(مكرر حرفياً من `M45.L031`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق ومطابقة الأرقام وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Out-of-Context Compute & Deterministic Cross-Departmental Fact Reconciliation via DuckDB & Polars)، محرك نمذجة وتعدين ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (Process Mining & Discrete-Event Simulation via PM4Py & SimPy للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M55.L022` _(مكرر حرفياً من `M45.L032`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer via python-bidi & Regex) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M55.L023`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine via pymcdm/SciPy)، محرك قياس الأثر المؤسسي وأدلة التميز وحوكمة العائد المالي (Auditable Live ROI & Excellence Evidence Ledger via NetworkX + SimPy + DuckDB) المزود بقواعد حوكمة مالية صارمة لمنع التضخيم أو الازدواجية (Zero Double-Counting & Conservative Market Median Baseline with ±Tolerance Band) وقدرة خوارزمية لاكتشاف الوفر الخفي المتراكم عبر ترابط العمليات والإدارات (Hidden Cascading Value Discovery via Graph Attribution)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M55.L024` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M55.L025` _(مكرر حرفياً من `M45.L035`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير واستشعار التغيرات Deterministic Day-1 Year-Round Proactive Excellence Engine via OR-Tools & Statsmodels/ruptures الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، وبناء سلاسل القيمة والسيناريوهات الاستباقية والمقارنات المعيارية، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M55.L026` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M55.L027` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M55.L028` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M55.L029` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M55.L030` ---

</details>

## DS-14.R029

### تثبيت المهارات المخضرمة في Prompt 0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M56.L015-L033`](source/M56.md) |

**المواصفة:**

إضافة آلية التحميل الانتقائي للمهارات وحزمة التميز الإقليمية لكل دولة إلى Prompt 0.

<details><summary>النص المصدر حرفياً (19 سطراً)</summary>

- `M56.L015` تثبيت هذا البعد في Prompt 0 (النسخة النهائية الكاملة للانطلاق)
- `M56.L016` أضفنا صراحةً آلية التحميل الانتقائي للمهارات الاستشارية المخضرمة (Lazy-Loaded Veteran Excellence Micro-Skills) داخل Prompt 0:
- `M56.L017` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M56.L018` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M56.L019` _(مكرر حرفياً من `M55.L016`)_ 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً عبر مكتبات حتمية محددة (Google OR-Tools, NetworkX/rustworkx, SimPy/PM4Py, DuckDB/Polars, pymcdm/SciPy, OPA/Rego, Transitions, Statsmodels/ruptures) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا وتطبيق الأيزو كسلوك تشغيلي (Proactive Strategic, Applied-ISO & Issue-Sensing DNA) وإلزام كل وكيل بالدورة التشغيلية الرباعية لكل مهمة: (1) التفكير والتحليل الخوارزمي، (2) المراجعة والتدقيق الذاتي عبر بوابات الحقيقة والصلاحيات والفصاحة، (3) التنفيذ المنضبط وتوثيق الأدلة، و(4) التحسين المستمر وقياس الأثر (4-Stage Cognitive Loop: Think -> Review -> Execute -> Improve).
- `M56.L020` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M56.L021` _(مكرر حرفياً من `M55.L018`)_    - في الطبقتين 1 و 5: محرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي التفاعلي ومحاكي القرارات بضغطة زر (1-Click Interactive Executive Command Center & Digital Twin Cockpit built on React Flow & Plotly/ECharts) الذي يتيح للقيادي استعراض كافة التأثيرات والعدّادات اللحظية بضغطة زر (بما فيها بطاقات العائد المالي الشهري/الربعي الكلي مع نافذة استعراض الأدلة التفصيلية 1-Click Evidence Drill-Down)، متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) والتنفيذ أو التراجع الآمن (1-Click Execute & Snapshot Rollback) بضغطة زر، ومحول القياس والفوترة وفرض حدود الباقات للإدراج التجاري (AWS Marketplace Metering & Entitlement API Adapter with Programmatic Tier Quotas & Feature Flags: Core/Gov/Sovereign) لتتبع التراخيص وفرض حدود الوكلاء والحزم والتكاملات برمجياً وإرسال عدّادات الاستهلاك آلياً عند النشر السحابي أو المعزول، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M56.L022` _(مكرر حرفياً من `M48.L008`)_    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر والأمن السيبراني السيادي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) المدعوم بمحرك السياسات (OPA/Rego) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D & Cross-Sector Traceability Engine) المدعوم بمكتبات (NetworkX/rustworkx + OR-Tools + SimPy) الذي يرصد الفرص سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Transitions Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS)، مع ملحق ضوابط الأمن السيبراني الحكومي السيادي (Sovereign Cyber Compliance Annex: KSA NCA ECC-1:2018 / CSCC / PDPL & UAE DESC ISR / TDRA / IA Regulation) متضمناً التوطين الجغرافي للبيانات داخل الدولة، العزل المادي/المنطقي لكل جهة (Dedicated VPC & CMK Encryption AES-256 / TLS 1.3 / mTLS)، التكامل مع الدخول الموحد الوطني (SSO/MFA)، سجل التدقيق غير القابل للتعديل (Immutable WORM Audit Trail) والربط اللحظي مع أنظمة المراقبة الأمنية (SIEM/SOAR via CEF/Syslog)، وحجب البيانات الشخصية (PII Redaction).
- `M56.L023` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M56.L024` _(مكرر حرفياً من `M45.L031`)_    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision)، محرك البيانات الضخمة خارج السياق ومطابقة الأرقام وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Out-of-Context Compute & Deterministic Cross-Departmental Fact Reconciliation via DuckDB & Polars)، محرك نمذجة وتعدين ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (Process Mining & Discrete-Event Simulation via PM4Py & SimPy للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M56.L025` _(مكرر حرفياً من `M45.L032`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer via python-bidi & Regex) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M56.L026` _(مكرر حرفياً من `M55.L023`)_    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine via pymcdm/SciPy)، محرك قياس الأثر المؤسسي وأدلة التميز وحوكمة العائد المالي (Auditable Live ROI & Excellence Evidence Ledger via NetworkX + SimPy + DuckDB) المزود بقواعد حوكمة مالية صارمة لمنع التضخيم أو الازدواجية (Zero Double-Counting & Conservative Market Median Baseline with ±Tolerance Band) وقدرة خوارزمية لاكتشاف الوفر الخفي المتراكم عبر ترابط العمليات والإدارات (Hidden Cascading Value Discovery via Graph Attribution)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M56.L027` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M56.L028`      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير واستشعار التغيرات Deterministic Day-1 Year-Round Proactive Excellence Engine via OR-Tools & Statsmodels/ruptures الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، ومكتبة مهارات استشارية مخضرمة محمّلة عند الطلب لمنع حرق التوكنز Lazy-Loaded Veteran Excellence Micro-Skills عبر بناء الخوارزمي قبل الصياغة لبناء سلاسل القيمة Value Chains، المقارنات المعيارية Benchmarking، السيناريوهات الاستباقية Proactive Scenarios، واستنباط القضايا والابتكار المؤسسي، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M56.L029` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M56.L030` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M56.L031` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M56.L032` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M56.L033` ---

</details>

## DS-14.R030

### الخطوة التالية: إدماج الآليات في Prompt 0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M58.L037-L038`](source/M58.md) |

**المواصفة:**

—

<details><summary>النص المصدر حرفياً (2 سطراً)</summary>

- `M58.L037` الخطوة التالية
- `M58.L038` كل هذه الآليات (رادار المهارات الناقصة، تخصص الموظف الرقمي وتكامله مع الاستشاري، إغلاق دائرة المنهجيات الاستشارية، التدقيق النقدي للملفات الواقعية، وموصل المجلدات المحلي) متوافقة تماماً مع البنية المعمارية التي أسسناها.

</details>

## DS-14.R031

### الدائرة الكاملة: أمامي + خلفي + غرفة القيادة في Prompt 0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M60.L018-L040`](source/M60.md) |

**المواصفة:**

المكتب الأمامي (وكيل المتعاملين، مرة واحدة، عزل) + المكتب الخلفي (المتخصصون، الاستشاري، الحزم) + غرفة القيادة؛ نص Prompt 0 الجامع بطبقاته السبع ومحرك المستندات (Excel/PPTX/PDF/Vision).

<details><summary>النص المصدر حرفياً (23 سطراً)</summary>

- `M60.L018` كيف نُدرج هذا البُعد في Prompt 0 الآن؟
- `M60.L019` هذا البُعد يُعد إضافة نوعية كبرى تجعل منصتك تغطي الدائرة الكاملة للعمل الحكومي والمؤسسي:
- `M60.L020`  * المكتب الأمامي (Front-Office): وكيل المتعاملين الذكي + مبدأ "البيانات تُطلب مرة واحدة" + عزل الإجراءات السيادية للمتعامل فقط.
- `M60.L021`  * المكتب الخلفي (Back-Office): الموظفون الرقميون المتخصصون + الاستشاري الشامل + حزم الأيزو والتميز وتصفير البيروقراطية.
- `M60.L022`  * غرفة القيادة (Executive Cockpit): شاشة القرار والتأثير اللحظي والعائد المالي الموثق.
- `M60.L023` نص Prompt 0 النهائي والجامع (مُضافاً إليه ذراع خدمة المتعاملين والترابط الحكومي "مرة واحدة"):
- `M60.L024` _(مكرر حرفياً من `M28.L037`)_ اقرأ CLAUDE.md وجميع ملفات القرارات المعمارية داخل docs/decisions/ (ADR-000, ADR-001, ADR-002, ADR-003, ADR-004).
- `M60.L025` _(مكرر حرفياً من `M28.L038`)_ أنشئ فرع عمل جديد باسم phase-1/arch-1a، ونفّذ الحزمة المعمارية 1A فقط داخل مجلد docs/architecture/:
- `M60.L026` 1. 01-system-overview.md: المخطط المعماري الكامل وتدفق البيانات بين الطبقات السبع، موضحاً التكامل الكامل لجميع قرارات ADR-000 إلى ADR-004، ومعمارية الذكاء العصبي-الرمزي (Neuro-Symbolic Architecture) التي تفصل بين ذكاء النماذج اللغوية والمحركات الخوارزمية الحتمية في المنصة والوكلاء المصدّرين، مع فرض قاعدة حتمية صارمة (Deterministic-First Executive Decision Gate) تمنع أي توجيه احتمالي أو استهلاك عشوائي للتوكنز (Zero-Token-Waste Policy) في القرارات القيادية أو الإدارية أو التخطيطية أو التصعيد أو مقترحات التطوير، بحيث تُرصد الفرص وتُحسب جميع القرارات والأولويات والتوجيهات ومقترحات التحسين خوارزمياً عبر مكتبات حتمية محددة (Google OR-Tools, NetworkX/rustworkx, SimPy/PM4Py, DuckDB/Polars, pymcdm/SciPy, OPA/Rego, Transitions, Statsmodels/ruptures) ويقتصر دور النماذج اللغوية على الصياغة النهائية للمقترحات المثبتة رياضياً فقط، مع ترسيخ التفكير الاستباقي والربط بالاستراتيجية المؤسسية والأهداف الوطنية واستشعار القضايا وتطبيق الأيزو كسلوك تشغيلي (Proactive Strategic, Applied-ISO & Issue-Sensing DNA)، واعتماد نموذج الثنائية المتكاملة في الهيكل (Two-Tier Role-Scoped Consultant Architecture) الذي يجمع بين الموظف الرقمي المتخصص داخل القسم بعقلية استشارية (Micro Domain-Scoped Lens) والاستشاري الرقمي الشامل على مستوى الإدارة أو القطاع (Macro Cross-Cutting Strategic Lens) مع تزويد كليهما بكامل أدوات التطوير المؤسسي الـ +20 (Unified +20 Consultant Toolkit loaded Just-In-Time) وفرض التواصل والتنسيق بينهما عبر الجداول المهيكلة والخوارزميات بصفر حرق للتوكنز (Zero-Chatter Data-Driven Coordination)، وإلزام كل وكيل بالدورة التشغيلية الرباعية لكل مهمة: (1) التفكير والتحليل الخوارزمي، (2) المراجعة والتدقيق الذاتي عبر بوابات الحقيقة والصلاحيات والفصاحة، (3) التنفيذ المنضبط وتوثيق الأدلة، و(4) التحسين المستمر وقياس الأثر (4-Stage Cognitive Loop: Think -> Review -> Execute -> Improve).
- `M60.L027` _(مكرر حرفياً من `M28.L040`)_ 2. 02-component-specs.md: المواصفات التفصيلية لكل مكون من مكونات المنصة، مسؤولياته، حدوده، مدخلاته، مخرجاته، ومعايير نجاحه، على أن تشمل بوضوح:
- `M60.L028`    - في الطبقتين 1 و 5: وكيل خدمة المتعاملين وإنهاء المعاملات المباشر المرتكز على مبدأ البيانات تُطلب مرة واحدة (Front-Office Citizen/B2B Concierge Agent & Once-Only G2G Data Exchange) الذي يتكامل مع الهوية الرقمية الوطنية (UAE Pass / Nafath / قارئ البطاقة) وناقل البيانات الحكومي المشترك لجلب البيانات والوثائق المعتمدة مسبقاً من كافة الجهات وتعبئة المعاملة تلقائياً في الخلفية، ويحصر تدخل المتعامل البشري حصراً في الإجراءات الشخصية أو القانونية التي لا ينوب عنه فيها أحد (مثل التصاريح والإقرارات المالية، التوقيع الرقمي، التحقق الحيوي، وسداد الرسوم) مع إرسال نقاط الاحتكاك تلقائياً لمحرك تصفير البيروقراطية، ومحرك الأنسنة وفصل نبرة الخطاب (Contextual Humanization & Register Engine) للفصل التام بين خطاب المواطن/المتعامل (إنساني دافئ ومبسط)، وخطاب الموظف (تعاوني عملي)، وخطاب القيادة العليا والتقارير المؤسسية (لغة استشارية رصينة)، مع ملف التكيف القيادي والقاموس المؤسسي (Executive Persona & Institutional Lexicon Profile) وبطاقات تبرير القرارات لكسب الموظفين وتقليل مقاومة التغيير (Human-Readable Decision & Rationale Cards)، ومركز القيادة التنفيذي التفاعلي ومحاكي القرارات بضغطة زر (1-Click Interactive Executive Command Center & Digital Twin Cockpit built on React Flow & Plotly/ECharts) الذي يتيح للقيادي استعراض كافة التأثيرات والعدّادات اللحظية بضغطة زر (بما فيها بطاقات العائد المالي الشهري/الربعي الكلي مع نافذة استعراض الأدلة التفصيلية 1-Click Evidence Drill-Down)، متضمناً الخريطة التنظيمية التفاعلية ومرصد القوى العاملة الرقمية الحي (Interactive Org-Chart & Live Digital Workforce Roster) الذي يُظهر موقع كل وكيل داخل الهيكل التنظيمي (قطاعات/إدارات/أقسام) كموظف رقمي مرتبط بالاختصاصات المعتمدة وملفات الإجراءات (SOPs) ومصفوفة RACI، ويعرض كوده المؤسسي وحجم إنجازه اليومي وأثره المالي والمؤسسي ومؤشر بحثه وتطويره الذاتي (Agent R&D & Innovation Score) وباب تطويره ومجال ترقيته في الاستقلالية أو النطاق (Earned Autonomy Promotion) والتنفيذ أو التراجع الآمن (1-Click Execute & Snapshot Rollback) بضغطة زر، ومحول القياس والفوترة وفرض حدود الباقات للإدراج التجاري (AWS Marketplace Metering & Entitlement API Adapter with Programmatic Tier Quotas & Feature Flags: Core/Gov/Sovereign) لتتبع التراخيص وفرض حدود الوكلاء والحزم والتكاملات برمجياً وإرسال عدّادات الاستهلاك آلياً عند النشر السحابي أو المعزول، بالإضافة إلى استوديو بناء الوكلاء التفاعلي (Multi-Angle Deep Architect) المزود بخريطة المنهجيات القياسية المغلقة لكل مجال لإغلاق دائرة المهارات منطقياً قبل الإطلاق دون حشو عشوائي (Closed-Loop Domain Ontology & Connected Skill DAG Gate)، قناة التواصل الصوتي الفوري (WebRTC/WebSocket + Local STT/TTS)، وقنوات العمل اليومية (Omnichannel).
- `M60.L029`    - في الطبقة 2 والطبقة 5 (الحوكمة والهيكل التنظيمي وكسر الجمود والتطوير المستمر والأمن السيبراني السيادي): محرك الحوكمة التنظيمية ومصفوفة المسؤوليات (Organizational Mandate & RACI Governance Engine) المدعوم بمحرك السياسات (OPA/Rego) لتسكين الوكلاء داخل الهيكل التنظيمي للجهة (قطاعات، إدارات، أقسام) وربط مهامهم اليومية والدورية بالاختصاصات المعتمدة وأدلة الإجراءات التشغيلية (SOPs)، مع تحديد أدوار (RACI) بدقة بين الوكلاء المنفذين والوكلاء المشرفين الأعلى صلاحية والقيادات البشرية، ومحرك البحث والتطوير الذاتي الخوارزمي ورادار الفجوات ومنع حرق التوكنز (Zero-Token-Waste Deterministic R&D, Proactive Capability Gap Radar & Cross-Sector Traceability Engine) المدعوم بمكتبات (NetworkX/rustworkx + OR-Tools + SimPy) الذي يرصد الفرص ويكتشف المهارات الناقصة لدى العميل سلبياً ضمن صلاحيات الوكيل دون استهلاك توكنز، ويخضع كل مقترح لتحليل الترابط والتبعية عبر كافة القطاعات والإدارات والأقسام والاختصاصات المتأثرة (End-to-End Multi-Sector Traceability Graph) ولمعادلة الجدوى الرياضية الصافية عبر المحاكاة الحتمية قبل السماح بصياغته أو رفعه للاعتماد وفق التسلسل التنظيمي (RACI)، مع إرسال إشعارات دائمة ومستمرة للقيادة العليا بكافة المقترحات المثبتة رياضياً والمعتمدة وأثرها المحقق (Continuous Executive Visibility & Audit Feed)، وبروتوكول كسر الجمود وتصعيد تأخر المعاملات بين الإدارات عبر آلة حالات حتمية (Transitions Deterministic State-Machine SLA & Deadlock Mediator)، وتوليد حقيبة التسليم الفوري عند تغير القيادات أو مسؤولي المعايير (Instant Role & Mandate Handover Pack)، بالإضافة إلى بوابة فحص وعزل المهارات وخوادم MCP المستوردة (Skill & MCP Supply-Chain Security Scanner)، ودعم صمامات البيانات أحادية الاتجاه (Data Diode) ومصفوفات الحماية (OWASP Agentic Top 10 / MITRE ATLAS)، مع ملحق ضوابط الأمن السيبراني الحكومي السيادي (Sovereign Cyber Compliance Annex: KSA NCA ECC-1:2018 / CSCC / PDPL & UAE DESC ISR / TDRA / IA Regulation) متضمناً التوطين الجغرافي للبيانات داخل الدولة، العزل المادي/المنطقي لكل جهة (Dedicated VPC & CMK Encryption AES-256 / TLS 1.3 / mTLS)، التكامل مع الدخول الموحد الوطني (SSO/MFA)، سجل التدقيق غير القابل للتعديل (Immutable WORM Audit Trail) والربط اللحظي مع أنظمة المراقبة الأمنية (SIEM/SOAR via CEF/Syslog)، وحجب البيانات الشخصية (PII Redaction).
- `M60.L030` _(مكرر حرفياً من `M39.L035`)_    - في الطبقة 3 (مرونة النماذج واستمرارية الأعمال): بوابة النماذج المستقلة مع قاطع الدائرة والتوجيه الاحتياطي التلقائي عند الأعطال أو الذروة (Model Gateway with Fail-Safe Circuit Breaker & Graceful Degradation Mode).
- `M60.L031`    - في الطبقة 4: محرك معالجة المستندات والملفات المعقدة (Artifact Engine: Excel/PPTX/PDF/Vision) المزود بموصل المجلدات المحلي الآمن المقيد بالقائمة البيضاء (Sandboxed Local File-System MCP Connector) ومحرك الفرز والتدقيق الجنائي للملفات الواقعية لعزل المسودات والفجوات التاريخية واستخلاص الأنماط السليمة فقط (Forensic Document Triage & Critical Validation Filter)، محرك البيانات الضخمة خارج السياق ومطابقة الأرقام وتوحيد الحقيقة بين الإدارات والأنظمة عبر مطابقة حسابية حتمية (Out-of-Context Compute & Deterministic Cross-Departmental Fact Reconciliation via DuckDB & Polars)، محرك نمذجة وتعدين ومحاكاة العمليات المتوافق مع معيار BPMN 2.0 (Process Mining & Discrete-Event Simulation via PM4Py & SimPy للتكامل مع SAP Signavio, ARIS, Bizagi, Camunda, iGrafx, Trisotech, Visio, Celonis ودعم دورة As-Is, Value-Added Analysis, Bottleneck Detection, To-Be, Simulation, Impact Measurement)، وموصلات الربط الشاملة (MCP + Universal OpenAPI/DB Adapters).
- `M60.L032` _(مكرر حرفياً من `M45.L032`)_    - في الطبقة 6: بوابة الفصاحة والسبك العربي الأصيل وفلتر الأنسنة العام (Universal Output Humanization, Arabic Rhetorical & Syntactic Quality Gate, Anti-Calque & Anti-Hyperbole Filter) مع محرك الضبط الحتمي للنصوص ثنائية الاتجاه والأقواس (Deterministic BiDi & Typography Sanitizer via python-bidi & Regex) ومسار المراجعة التحريرية للتقارير التنفيذية.
- `M60.L033`    - في طبقتي القياس والحوكمة وحزم المهارات الرسمية (ADR-004): محرك تصفير البيروقراطية وهندسة الأولويات عبر خوارزميات القرار متعدد المعايير (Deterministic MCDA Zero-Bureaucracy & 3-Way Process Triage Engine via pymcdm/SciPy)، محرك قياس الأثر المؤسسي وأدلة التميز وحوكمة العائد المالي (Auditable Live ROI & Excellence Evidence Ledger via NetworkX + SimPy + DuckDB) المزود بقواعد حوكمة مالية صارمة لمنع التضخيم أو الازدواجية (Zero Double-Counting & Conservative Market Median Baseline with ±Tolerance Band) وقدرة خوارزمية لاكتشاف الوفر الخفي المتراكم عبر ترابط العمليات والإدارات (Hidden Cascading Value Discovery via Graph Attribution)، خزينة الذاكرة المؤسسية والدروس المستفادة وتقارير المقيمين السابقين (Institutional Memory & Lessons-Learned Vault)، مستخلص الأنماط الاستشارية المجردة الخالية من البيانات الحساسة لتعزيز ذكاء المنصة عبر المشاريع (Zero-PII Structural Pattern Distiller)، وحزم الوكلاء الاستشاريين الرسمية:
- `M60.L034` _(مكرر حرفياً من `M32.L035`)_      (أ) BPR & Restructuring Consultant Pack (هندسة العمليات وإعادة الهيكلة).
- `M60.L035` _(مكرر حرفياً من `M56.L028`)_      (ب) Regional Institutional Excellence & Awards Consultant Pack (برامج التميز المؤسسي الإقليمية لكل دولة مثل GEM/دبي/أبوظبي/الملك عبدالعزيز/مصر، وتشمل فئات المعايير المؤسسية سواء لإدارة واحدة أو مشتركة بين إدارات، الجوائز الفردية، والمبادرات/الفرق المشتركة؛ مع محرك التخطيط والتوجيه الاستباقي طوال العام المدفوع بخوارزميات المسار الحرج وتغطية المعايير واستشعار التغيرات Deterministic Day-1 Year-Round Proactive Excellence Engine via OR-Tools & Statsmodels/ruptures الذي يربط بالاستراتيجية والأهداف الوطنية ويستشعر القضايا المرتبطة بالنشاط الأساسي Core Business ويوجه الإدارات والموظفين منذ اليوم الأول لإطلاق المبادرات والقياسات والاستبيانات والدورات اللازمة لتغطية كافة بنود المعايير مسبقاً وتوثيقها لحظياً قبل موعد الترشح، ومكتبة مهارات استشارية مخضرمة محمّلة عند الطلب لمنع حرق التوكنز Lazy-Loaded Veteran Excellence Micro-Skills عبر بناء الخوارزمي قبل الصياغة لبناء سلاسل القيمة Value Chains، المقارنات المعيارية Benchmarking، السيناريوهات الاستباقية Proactive Scenarios، واستنباط القضايا والابتكار المؤسسي، وبناء الجوائز الداخلية ومساطر التقييم Rubrics وملفات الترشح والتعقيب، وصولاً إلى محاكي جلسات التدريب على التحكيم Interactive Jury & Assessor Rehearsal Simulator عبر الصوت والنص لتوليد أسئلة المقيمين الشاملة وتقييم إجابات المرشحين وتزويدهم بالإجابات النموذجية المدعومة بالأدلة المنفذة فعلياً).
- `M60.L036` _(مكرر حرفياً من `M40.L024`)_      (ج) ISO Clauses Implementation & Compliance Consultant Pack (تحليل وتطبيق بنود Clauses معايير الأيزو القابلة للشهادة مثل 9001/27001/22301 والإرشادية للامتثال مثل 31000/37000/56002، كشف الفجوات خوارزمياً، توليد السياسات والسجلات، والتدقيق الداخلي المستمر).
- `M60.L037` _(مكرر حرفياً من `M28.L044`)_ 3. 03-service-contracts.md: العقود البرمجية والواجهات القياسية (Schemas & Interfaces) للتواصل بين الخدمات والوكلاء والأدوات.
- `M60.L038` _(مكرر حرفياً من `M28.L045`)_ قيد صارم: يُمنع منعاً باتاً كتابة أي كود برمجي أو إنشاء ملفات داخل services/ أو apps/.
- `M60.L039` _(مكرر حرفياً من `M28.L046`)_ عند الانتهاء، نفّذ Commit على الفرع وزودني برقم الـ Commit Hash الدقيق لإرساله إلى Consultant للمراجعة.
- `M60.L040` اكتملت الآن الدائرة من شاشة المتعامل (Once-Only G2G) مروراً بـ الموظفين الرقميين والاستشاريين وصولاً إلى شاشة القيادة التنفيذية.

</details>

## DS-14.R032

### خلاصة الجاهزية

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M61.L053-L055`](source/M61.md) |

**المواصفة:**

—

<details><summary>النص المصدر حرفياً (3 سطراً)</summary>

- `M61.L053` الخلاصة
- `M61.L054` المنصة مصممة لتكون جاهزة للربط القياسي، ومحصّنة بمعايير الأمن السيبراني في AWS والسعودية والإمارات ومصر للحصول على تصاريح الربط بسهولة، ومزودة بخطوط دفاع تضمن استمرارية العمل حتى في أسوأ ظروف الأعطال.
- `M61.L055` لقد اكتملت الآن كل تفاصيل الرؤية المعمارية والتجارية والأمنية من كل زاوية؛

</details>

## DS-14.R033

### خلاصة الإغلاق

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M62.L034-L037`](source/M62.md) |

**المواصفة:**

—

<details><summary>النص المصدر حرفياً (4 سطراً)</summary>

- `M62.L034` الخلاصة للإغلاق النهائي
- `M62.L035` بوجود هذه الركائز الثلاث (الاستمرارية عبر القنوات وأصحاب الهمم، درع الحماية من الاحتيال وحقن الأوامر للجمهور، والمرونة في تحويل الحالات الإنسانية الاستثنائية)، يكون "وكيل المتعاملين" محصّناً بالكامل للعمل في أصعب البيئات الحكومية والتجارية.
- `M62.L036` وهذه النقاط الثلاث تتكامل تلقائياً مع مكونات الطبقة الأولى والخامسة الموجودة في Prompt 0 (Omnichannel, OWASP Agentic Top 10, و Warm Human Handoff).
- `M62.L037` الآن أُغلق ملف التصميم بالكامل بنجاح. Commit Hash.

</details>

## DS-14.R034

### نص الإضافة لملف الأفكار الخام

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `D-10` |
| المكونات | `—` |
| المصدر | [`M63.L023-L029`](source/M63.md) |

**المواصفة:**

تعليمات إضافة الفقرة المجمعة إلى scattered-notes (أُضيفت فعلاً).

<details><summary>النص المصدر حرفياً (7 سطراً)</summary>

- `M63.L023` كيف نُضيف هذه النقاط إلى ملف الأفكار الخام (00-inbox-raw/scattered-notes.md)؟
- `M63.L024` يمكنك نسخ هذه الفقرة المجمعة وإلصاقها مباشرة في نهاية ملف 00-inbox-raw/scattered-notes.md في مشروع التقييم المستقل (mansati-blueprint) ليدمجها Claude تراكمياً في المعمارية:
- `M63.L025` ### إضافة جديدة: ذكاء رحلة المتعامل، الاستبيان التفاعلي السريع، وتحليل الفجوات القائم على المخاطر
- `M63.L026` 1. **وكيل المتعاملين كمحسّن خدمات (Customer Journey Gap Optimizer):** يمتلك وكيل المتعاملين عقلية تحليل الفجوات وتبسيط رحلة المتعامل، فيقترح باستمرار اختصار الخطوات وتقليل الزمن بناءً على بيانات المسار الفعلي.
- `M63.L027` 2. **استبيان الرضا الاختياري الفائق السرعة (20-Second Equalizer Touch Survey):** استبيان اختياري في نهاية الخدمة (لا يُجبر المستعجل)، مصمم بواجهة لمسية تشبه مؤشرات/أعمدة الصوت (5 أسئلة سريعة بالسحب في أقل من 20 ثانية)، يُغذّي لحظياً مؤشرات الأداء (CSAT/CES KPIs) في لوحة القيادة ويُقارن بالاستبيانات الخارجية، جنباً إلى جنب مع مؤشرات الزمن المُختصر والوفر المحقق.
- `M63.L028` 3. **التفكير القائم على المخاطر وتحليل الفجوات (Risk-Based Thinking & Gap Analysis DNA):** ترسيخ تحليل الفجوات (المقارنة الحتمية بين الواقع والمستهدف/المعايير) والتفكير القائم على المخاطر (تقييم الاحتمالية والأثر استباقياً وفق ISO 31000/9001 عبر خوارزميات المخاطر) في نواة كل موظف رقمي واستشاري لتوسيع مدارك التحليل والوقاية قبل وقوع المشكلات.
- `M63.L029` بهذه الإضافة، تصبح المنظومة مغلقة من الطرفين: المتعامل يقيّم في 20 ثانية ويرى سرعة الإنجاز، والقيادة ترى المؤشرات حية، والوكلاء يتنبؤون بالمخاطر ويسدون الفجوات قبل حدوثها.

</details>

## DS-14.R035

### التفريغ الشامل وربط كل بند بالمواصفات العميقة

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `P-14` |
| المكونات | `ALL` |
| المصدر | [`D01.L030-L035`](source/D01.md) |

**المواصفة:**

التفريغ 100% للرسائل 1–63 في deep-specs؛ الاستثناء الوحيد ما تعارض مع الحوكمة السيبرانية وحُسم بقيد معماري (يُبقى مذكوراً ومعلماً بالحسم). كل بند في سجل المساءلة وفي مواصفات المكونات يرتبط بفقرة DS محددة؛ لا يُقبل PR بلا رابط DS (شرط في قالب PR والفاحص).

<details><summary>النص المصدر حرفياً (6 سطراً)</summary>

- `D01.L030` ### ثالثاً: التفريغ الشامل بنسبة 100% للـ 63 رسالة (`docs/architecture/deep-specs/`)
- `D01.L031` 1. اقرأ `master-concept.md` سطراً بسطر من الرسالة 1 إلى الرسالة 63.
- `D01.L032` 2. استثنِ فقط النقاط التي تعارضت صراحةً مع الحوكمة السيبرانية وتم حسمها بقيود معمارية في سجل التعارضات (مثل عزل المحيط الأمامي في `DMZ`).
- `D01.L033` 3. انقل **جميع التفاصيل الدقيقة المتبقية بالكامل دون اختصار أو حذف أو الاقتصار على أمثلة** (أساليب التعامل حسب الدور، أشكال التقارير، عقول الوكلاء ومهاراتهم الفطرية وطريقة بنائهم وتطورهم، الهيكل والاختصاصات و RACI، الخوارزميات، الحوكمة، لوحة القيادة `2D/3D`، المكتب الأمامي، والجوانب التجارية) إلى مجلد مرجعي محمي باسم `docs/architecture/deep-specs/` في ملفات مواصفات هندسية ووظيفية كاملة.
- `D01.L034` 4. اربط كل بند في `00-scope-accountability-ledger.md` وفي `02-component-specs.md` بالفقرة الدقيقة المقابلة له في `deep-specs/` كشرط إلزامي لا يُقبل أي PR مستقبلي بدونه.
- `D01.L035` ---

</details>

## DS-14.R036

### المطلوب لإغلاق G0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `P-15` |
| المكونات | `—` |
| المصدر | [`D01.L036-L039`](source/D01.md) |

**المواصفة:**

إعادة صياغة ADR-000 و01 و02 و04 و05؛ إنشاء deep-specs؛ عرض ملخص التحول وإثبات التغطية.

<details><summary>النص المصدر حرفياً (4 سطراً)</summary>

- `D01.L036` ### المطلوب منك الآن لإغلاق بوابة G0 وبدء البناء الصحيح:
- `D01.L037` 1. أعد صياغة تعريف المنصة ومكونات `V1.0` في الوثائق (`ADR-000`، `01`، `02`، `04`، `05`) لتعكس هذه الركائز الخمس الكاملة.
- `D01.L038` 2. أنشئ `docs/architecture/deep-specs/` وفرّغ فيه كامل تفاصيل الرسائل من 1 إلى 63 دون اختصار.
- `D01.L039` 3. اعرض لي ملخص التحول الكامل وإثبات التغطية الشاملة للـ 63 رسالة لنغلق G0 فوراً ونبدأ التنفيذ على الأساس الصحيح.

</details>

## DS-14.R037

### اعتماد CR-001 و ADR-000 المراجعة 2 وإغلاق G0

| الحقل | القيمة |
|---|---|
| الإصدار | `منجز` |
| الركيزة | PD التسليم |
| بنود السجل | `P-16` |
| المكونات | `—` |
| المصدر | [`D02.L001-L002`](source/D02.md) |

**المواصفة:**

المالك يعتمد رسمياً CR-001 (المراجعة 2) و ADR-000 (المراجعة 2) وسجل المساءلة والمواصفات العميقة؛ تُغلق G0. التعديلات المحمية تُطبّق على فرع owner/* وتُدمج في main خط أساس معتمداً.

<details><summary>النص المصدر حرفياً (2 سطراً)</summary>

- `D02.L001` تأكيد الاعتماد النهائي وتفويض إدارة التنفيذ والرفع على GitHub:
- `D02.L002` أعتمد رسمياً CR-001 (المراجعة 2) و ADR-000 (المراجعة 2) وسجل المساءلة المحدّث وموسوعة المواصفات العميقة (`docs/architecture/deep-specs/`)، وبذلك تُغلق بوابة G0.

</details>

## DS-14.R038

### تفويض قيادة التنفيذ والرفع والمراجعة والتقارير

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `P-19` |
| المكونات | `ALL` |
| المصدر | [`D02.L006-L016`](source/D02.md) |

**المواصفة:**

المعماري يقود التنفيذ: الحفظ على فرع owner/g0-five-pillars ودمجه في main، و PR مستقل لعقود البيانات (المشرف البشري، ودرجة النضج، والعدسة، وأنواع الأطر ومنها تصنيف النجوم)، ونجاح build.py --check. الباني يستلم Prompt 0 ويبدأ T-001 بالترتيب. كل PR يُراجع مقابل DS-xx.Rnnn و CI و build.py --check. تقرير للمالك عند اكتمال المرحلة 0 و α و β و GA، وعند الحاجة لقرار في G1 و G7.

<details><summary>النص المصدر حرفياً (11 سطراً)</summary>

- `D02.L006` ---
- `D02.L007` ### أنت الآن المسؤول تقنياً عن قيادة التنفيذ والرفع المنظم على GitHub وفق الضوابط المعتمدة:
- `D02.L008` 1. **إغلاق الحفظ والتوثيق فوراً على GitHub:**
- `D02.L009`    - احفظ جميع التغييرات والوثائق الجديدة والمحدّثة على فرع `owner/g0-five-pillars` (بما فيها تنفيذ تعديلات CR-001 المعتمدة على `CLAUDE.md` و `ADR-001..005` و `mvp-acceptance.md` وقالب `PR` و `pre-commit hook`)، ثم ادمجها لتكون خط الأساس المعتمد (`main`).
- `D02.L010`    - نفّذ PR مستقل لتحديث عقود البيانات في `03-data-contracts/` لتشمل الحقول الجديدة المذكورة في `02-component-specs.md` (المشرف البشري، درجة النضج، العدسة، وأنواع الأطر ومنها تصنيف النجوم).
- `D02.L011`    - تأكد من نجاح `build.py --check` بنسبة 100%.
- `D02.L012` 2. **إطلاق الباني (`Builder`) ومراقبة الجودة:**
- `D02.L013`    - سلّم الباني `Prompt 0` المعتمد ليبدأ فوراً بالمرحلة 0 (`T-001` وما يليها بالترتيب).
- `D02.L014`    - راجع كل `PR` يرفعه الباني مقابل معرّفات `DS-xx.Rnnn` وفحوصات `CI` و `build.py --check`، وادمج الـ PRs النظيفة أولاً بأول.
- `D02.L015`    - ارفع لي تقريراً موجزاً عند اكتمال المرحلة 0، وعند كل معلم رئيسي (المعلم α، المعلم β، و GA)، أو عند الحاجة لقرار مني في بوابات المالك (G1، G7).
- `D02.L016` ابدأ الآن بتنفيذ الخطوات وإطلاق الباني.

</details>

## DS-14.R039

### تفويض المعماري بالدمج والرفع التلقائي من T-004

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `P-20` |
| المكونات | `ALL` |
| المصدر | [`D03.L001-L008`](source/D03.md) |

**المواصفة:**

من T-004 فما فوق: المعماري يراجع كل مهمة، وعند نجاح build.py --check وكل فحوص CI وعدم المساس بالمسارات المحمية يدمج الفرع في main ويرفعه وينقل الباني إلى المهمة التالية دون الرجوع إلى المالك. التوقف واستدعاء المالك في ثلاث حالات فقط: بوابة مالك (G1 أو G7)، أو الحاجة لطلب تغيير أو تعديل ملف محمي (يدمجه المالك على فرع owner/*)، أو اكتمال مهام المرحلة بتقرير إنجاز مجمع.

<details><summary>النص المصدر حرفياً (8 سطراً)</summary>

- `D03.L001` تحديث حوكمة من المالك لتسريع التنفيذ:
- `D03.L002` ابتداءً من T-004 فما فوق، أفوّضكم بإدارة دورة التسليم والدمج والرفع إلى origin/main تلقائياً دون الرجوع إليّ بعد كل مهمة، وفق الضوابط التالية:
- `D03.L003` 1. بعد مراجعة المعماري واعتماد المهمة (اجتياز build.py --check وجميع فحوص CI وعدم المساس بالملفات المحمية)، يتم دمج الفرع في main ورفعه مباشرة والانتقال تلقائياً للمهمة التالية.
- `D03.L004` 2. لا يتم إيقاف العمل أو استدعائي إلا في 3 حالات فقط:
- `D03.L005`    - الوصول إلى بوابة مالك (G1 أو G7).
- `D03.L006`    - الحاجة لطلب تغيير معماري (CR) أو تعديل ملف محمي.
- `D03.L007`    - إتمام كامل مهام المرحلة وتقديم تقرير إنجاز مجمع.
- `D03.L008` استلموا عجلة القيادة الآن: أطلقوا T-004 واستمروا بالتسلسل الآلي حتى نهاية المرحلة أو بوابة G1.

</details>

## DS-14.R040

### قرارات بوابة G1 ومدخلاتها

| الحقل | القيمة |
|---|---|
| الإصدار | `V1.0` |
| الركيزة | PD التسليم |
| بنود السجل | `P-21` |
| المكونات | `ALL` |
| المصدر | [`D04.L001-L017`](source/D04.md) |

**المواصفة:**

السوق الأول الإمارات (جهة حكومية اتحادية، وصف وظيفي سري). الإطار الأول: منظومة أبوظبي للأداء والتميز الحكومي 2026 (11 محركاً، ومسرّع التكيف والابتكار، ونتيجة استدامة الأداء). تصدير SIEM في V1.0 β (CR-003). أداة Excel لتصفير البيروقراطية أساس هندسي ومنطقي لا قالب نقل حرفي، ولا كود في محركاتها قبل اعتماد المالك لوثيقة التحليل (T-200). حزمة الأسلوب المؤسسي (الفئات A–R والمسرد الموحد) مرجع إلزامي لكل مخرج نصي، والمصطلح غير المدرج يُثبَّت بمقابله الرسمي المعتمد بلا تعدد مرادفات. الاحتفاظ 365 يوماً.

<details><summary>النص المصدر حرفياً (17 سطراً)</summary>

- `D04.L001` إغلاق بوابة G1 والانتقال إلى المرحلة α — القرارات والمدخلات المعتمدة:
- `D04.L002` 1. الموافقة على طلب التغيير CR-003:
- `D04.L003` موافق على CR-003 بنقل تصدير الأحداث إلى SIEM الجهة (Syslog على TLS بصيغة CEF مع طابور حفظ عند التعطل) إلى الإصدار V1.0 في المرحلة β، مع إبقاء SOAR وOTel في V1.1.
- `D04.L004` 2. المدخلات الخمسة لإغلاق G1:
- `D04.L005` - اسم الجهة الأولى / وصفها: جهة حكومية اتحادية في دولة الإمارات العربية المتحدة (يُعتمد الوصف الوظيفي السري).
- `D04.L006` - الجائزة ونسختها المعتمدة: منظومة أبوظبي للأداء والتميز الحكومي 2026 (11 محركاً، ومسرّع التكيف والابتكار، ونتيجة استدامة الأداء).
- `D04.L007` - أداة تصفير البيروقراطية ومنهجية بناء محرك الأتمتة والتبسيط:
- `D04.L008`   مرفق ملف Excel المرجعي (`05-Platform-KSA.xlsx` — 67 ورقة عمل). هذا الملف يُعتمد بوصفه البنية الهندسية والمنطقية التأسيسية للمنصة، وليس قالباً للنقل الحرفي أو التوطين الشكلي للمصطلحات.
- `D04.L009`   يُشترط قبل البدء في برمجة محركات المنصة تنفيذ مرحلة استكشاف وتحليل معماري وفق المنهجية الآتية:
- `D04.L010` 1. التفكيك العميق للمنطق القائم: دراسة الترابط الهندسي والحسابي بين أوراق العمل الـ 67 في الملف المرفق، واستخلاص فلسفة محركات التشخيص والأتمتة الموجودة فيه (مثل محركات المعالجة، التعقيد الرقمي، ترشيح الوكيل الذكي، وتصميم المحادثة) لضمان استيعاب كامل للأساس المبني عليه.
- `D04.L011` 2. التوسيع المعرفي والربط بالمرجعيات: عدم الاكتفاء بحدود الفهم الحالي للملف، بل توسيعه وتطويره بالاستناد إلى أعمق الممارسات في المرجعيات الإماراتية (برنامج تصفير البيروقراطية الحكومية، كود الإمارات للخدمات الحكومية، دليل تطوير الخدمات الحكومية 2.0، دليل أبوظبي لتجربة متعاملين بلا جهد، ونظام النجوم العالمي) والمرجعيات العالمية (إعادة هندسة العمليات BPR، تصميم الخدمات Service Design، الحكومة الرشيقة Lean Government، ومبدأ طلب البيانات مرة واحدة Once-Only).
- `D04.L012` 3. توجيه التحليل نحو الأتمتة الشاملة بأبعادها: ترجمة كل منطق تصفير وتبسيط إلى مسارات أتمتة متكاملة تشمل: الأتمتة الكاملة للإجراءات، الربط البيني التلقائي للبيانات (Zero-Input)، تصميم الخدمات الاستباقية، وتحديد حالات استخدام الوكيل الذكي (Agentic AI) بناءً على معايير واضحة وقابلة للقياس.
- `D04.L013` 4. مخرج إثبات الفهم (بوابة ما قبل التنفيذ): تقديم وثيقة تحليلية مختصرة تلخص المنطق المستخلص من الملف، وأوجه التوسيع المضافة من المراجع العالمية والإماراتية، وكيف ستُترجم إلى محركات أتمتة ذكية داخل المنصة، وذلك لاعتمادها قبل الانتقال لكتابة الكود.
- `D04.L014` - نظام الأسلوب المؤسسي وقائمة العبارات المحظورة: مرفق الحزمة النهائية المعتمدة للإصدار الثالث بملفاتها الثلاثة (`دليل_الأسلوب_المؤسسي_والعبارات_المحظورة_3.docx`، `قائمة_العبارات_المحظورة_والبدائل_وأداة_الفحص_3.xlsx`، `تعليمات_الأسلوب_للوكيل_3.md`) بجميع فئاتها من A إلى R لتكون المرجع الإلزامي لضبط كافة المخرجات النصية في المنصة. ويُعتمد المسرد الموحد (89 مصطلحاً) كمرجعية إلزامية أولى لما ورد فيه؛ وفي حال صادف الوكيل مصطلحاً مؤسسياً إنجليزي الأصل غير مدرج في المسرد، يُلزم بالبحث عن مقابله العربي الرسمي المعتمد في المرجعيات المؤسسية في الإمارات والسعودية (مثل أدلة GEM 2.1، منظومة أبوظبي 2025، هيئة المواصفات والمقاييس، أو المعاجم الإدارية الرسمية) وتثبيته في كامل الوثيقة دون ترجمة اجتهادية حرة أو تعدد للمرادفات لضمان مرونة المعجم وعدم تقييده بمفردات المسرد الثابتة فقط.
- `D04.L015` - مدد الاحتفاظ لدى الجهة: تُعتمد 365 يوماً كمدة احتفاظ رسمية معتمدة لدى الجهة.
- `D04.L016` 3. اعتماد التعديلات على الملفات المحمية (owner/*):
- `D04.L017` معتمد تطبيق التعديلات المقترحة على ADR-000، وADR-001، وADR-003، وdocs/decisions/README.md على فرع owner/*، وإغلاق البوابة G1 لبدء المرحلة α.

</details>

