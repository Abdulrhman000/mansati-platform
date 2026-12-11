# G1-apply: تطبيق قرارات بوابة G1 (D04)

اعتمد المالك في 2026-12-11 إغلاق G1 وتطبيق التعديلات على الملفات المحمية على فرع `owner/*`. قواعد المنع تمنع المعماري من إنشاء فروع `owner/*` وتعديل `docs/decisions/` و `deep-specs/source/`، فالتطبيق بيد المالك بهذا السكربت.

| الملف الجاهز | يحل محل | التغيير |
|---|---|---|
| `D04.md.proposed` | `deep-specs/source/D04.md` | نص التوجيه حرفياً (17 سطراً) |
| `ADR-000.proposed.md` | ADR-000 | قسم «تعديل G1»: الجهة والإطار، وأداة Excel ببوابة التحليل، وحزمة الأسلوب |
| `ADR-001.proposed.md` | ADR-001 | قسم «تعديل G1»: المعمارية المزدوجة AWS + On-Premise وقيم `deployment_mode` |
| `ADR-003.proposed.md` | ADR-003 | قسم «تعديل G1»: الإمارات سوقاً أولاً، و SIEM في β، و SSO، والاحتفاظ 365 يوماً |
| `decisions-README.proposed.md` | `docs/decisions/README.md` | إغلاق أسئلة G1 الثلاثة |
| `patch.py` + الصفان | `requirements.tsv` والسجل | متطلب DS-14.R040 وبند P-21 للتوجيه |

**ملاحظة على الملفات:** التوجيه يسمي ملفات الأسلوب بلاحقة `_3`، والملفات المرفقة بلا لاحقة. استُوردت كما هي إلى `docs/inputs/g1/style/`، وفيها الفئات A–R كاملة.

**التطبيق:** من جذر المستودع:

```powershell
pwsh -File docs/change-requests/G1-apply/apply.ps1
```
