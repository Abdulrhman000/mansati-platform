# محرك جاهزية ملف التميز المؤسسي بالأدلة

**Evidence-Locked Excellence Readiness**: أول منتج على نواة منصة الوكلاء المؤسسية السيادية.

يساعد مالك المعيار في جهة حكومية على إعداد ملف جائزة التميز من أدلة معتمدة:
- يحسب تغطية كل معيار فرعي وفجواته حسابياً قابلاً لإعادة الإنتاج.
- يصوغ الفقرات من الأدلة المعتمدة فقط، مع إسناد كل رقم إلى دليله.
- يمنع اعتماد أي نص دون مراجعة بشرية.
- يعمل داخل بيئة العميل، ويمكنه العمل دون أي اتصال خارجي.

> الحالة: **حزمة تسليم قبل البناء.** كل القرارات `Proposed` حتى توقيع المالك ومراجعة الـ Consultant. لا كود في المرحلة 1 قبل اجتياز Gates G0–G3.

## خريطة الحزمة
| المسار | المحتوى |
|---|---|
| [CLAUDE.md](CLAUDE.md) | دستور المستودع وقواعد الباني |
| [consultant-workspace/CLAUDE.md](consultant-workspace/CLAUDE.md) | دور المراجع المستقل |
| [docs/decisions/](docs/decisions/README.md) | ADR-000 إلى ADR-005 والفهرس والأسئلة المفتوحة |
| [docs/acceptance-criteria/mvp-acceptance.md](docs/acceptance-criteria/mvp-acceptance.md) | معايير القبول A1–A10 وسيناريو القبول |
| [docs/architecture/01-bounded-contexts.md](docs/architecture/01-bounded-contexts.md) | النطاقات الثمانية وخريطة السياق |
| [docs/architecture/02-component-specs.md](docs/architecture/02-component-specs.md) | مواصفات المكونات |
| [docs/architecture/03-data-contracts/](docs/architecture/03-data-contracts/README.md) | عقود البيانات (JSON Schema 2020-12) |
| [docs/architecture/04-roadmap.md](docs/architecture/04-roadmap.md) | المراحل ومعايير الخروج |
| [docs/architecture/05-builder-handoff.md](docs/architecture/05-builder-handoff.md) | ترتيب المهام وتعريف المنجز و Prompt 0 |
| [docs/architecture/pre-mortem-review.md](docs/architecture/pre-mortem-review.md) | ملخص تحليل ما قبل الفشل والبوابات |

## خطوات التأسيس (المالك، مرة واحدة)
1. أنشئ مستودعاً خاصاً وارفع محتوى هذا المجلد على `main`.
2. استبدل `@OWNER-PLACEHOLDER` في `.github/CODEOWNERS` بحسابك.
3. فعّل Branch protection على `main`: PR إلزامي، ومراجعة Code Owners، ومنع Force push.
4. فعّل الحارس المحلي:
   ```bash
   git config core.hooksPath scripts/hooks
   chmod +x scripts/hooks/pre-commit
   ```
5. شغّل الباني من جذر المستودع، والـ Consultant من `consultant-workspace/` أو من نسخة مستقلة.
6. أعطِ الباني Prompt 0 من `docs/architecture/05-builder-handoff.md` §6.

## طبقات الحماية
1. قواعد `deny` في `.claude/settings.json` تمنع الباني من تعديل المسارات المحمية ومن `--no-verify`.
2. Branch protection و CODEOWNERS يمنعان الدمج دون موافقة المالك.
3. `scripts/hooks/pre-commit` خط دفاع ثالث فقط، لأن أي مستخدم يستطيع تجاوزه.
