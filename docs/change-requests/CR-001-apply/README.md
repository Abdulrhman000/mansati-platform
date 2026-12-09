# CR-001-apply: نصوص التعديلات المحمية الجاهزة

CR-001 معتمد من المالك (2026-12-09، [D02.L002](../../architecture/deep-specs/source/D02.md)). المسارات أدناه محمية: لا يعدلها إلا المالك على فرع `owner/*`، وإعدادات المستودع تمنع المعماري والباني من إنشاء هذا الفرع أو الدمج. لذلك جُهزت النصوص كاملة هنا، ويطبّقها المالك بأمر واحد.

| الملف الجاهز | يحل محل | بند CR-001 §3 |
|---|---|---|
| `ADR-000.proposed.md` | `docs/decisions/ADR-000-…` | 1: الحالة Accepted |
| `ADR-001..005.proposed.md` | `docs/decisions/ADR-00n-…` | 2–6: قسم "تعديل CR-001" |
| `decisions-README.proposed.md` | `docs/decisions/README.md` | حالات السجلات |
| `CLAUDE.md.proposed` | `CLAUDE.md` | 7 |
| `mvp-acceptance.proposed.md` | `docs/acceptance-criteria/mvp-acceptance.md` | 8: A11–A16، و A17 من D02 |
| `pull_request_template.proposed.md` | `.github/pull_request_template.md` | 9 |
| `ci.proposed.yml` | `.github/workflows/ci.yml` (جديد) | 10 |
| `pre-commit.proposed` | `scripts/hooks/pre-commit` | 11 |

**التطبيق:** من جذر المستودع: `pwsh -File docs/change-requests/CR-001-apply/apply.ps1`. ينشئ `owner/g0-five-pillars` من `arch/g0-five-pillars`، وينسخ الملفات، ويشغّل `build.py --check`، ويحفظ، ويدمج في `main`، ويفعّل الـ pre-commit hook.

بعد الدمج يصبح هذا المجلد سجلاً تاريخياً؛ المرجع هو الملفات في مواضعها.
