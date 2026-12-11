# بنود المالك المتراكمة للمرحلة 0

تُعرض مجمعة في تقرير نهاية المرحلة 0 (D03). لا يعدّلها إلا المالك أو بموافقته.

| # | البند | المصدر | النوع |
|---|---|---|---|
| O-01 | منع تشغيلين متزامنين لمهمة الدفع والتوقيع على `main` (`concurrency` في `ci.yml`) | فشل `1edc7fc` بـ `denied` | ملف محمي `.github/` |
| O-02 | توليد زوج مفاتيح الرخص الإنتاجي خارج المنتج، ووضع المفتاح العام في `config/licensing/production_public_key.pem`؛ وتوقيع كتالوج الباقات `config/tiers/` بالمفتاح نفسه (Q-128) | Q-55 | إجراء المالك |
| O-03 | تصحيح قيم `deployment_mode` في ADR-001 لتطابق عقد `capability-entitlement` | Q-58 | ملف محمي `docs/decisions/` |
| O-04 | توفير 30 فقرة عربية عامة حقيقية لكل سجل لتقييم G2، ومراجع بشري للتقييم | Q-98 | إجراء المالك قبل G2 |
| O-05 | تحديد عتاد التجربة (GPU أو CPU) للنموذج المحلي، واختيار النماذج المرشحة | Q-103، Q-104 | قرار المالك عند G2/G3 |
| O-06 | إضافة مهمة `web` في CI من `ci/web-ci.proposed.yml` إلى `.github/workflows/ci.yml` (و `ci/ci.proposed.yml`) | Q-113 | ملف محمي `.github/` |
| O-07 | فحص Trivy لصور ملفات التعريف (`--profile local-model`) في مهمة `images` | Q-115 | ملف محمي `.github/` |
| O-08 | قبول التزامات LGPL/GPL ورخصة NVIDIA CUDA قبل توزيع الصور | Q-117 | قرار قانوني للمالك |
| O-09 | مراجعة قيم الباقات الأربع وأسماء القدرات و `token_budget` في `config/tiers/*.yaml`، وحد الفريق `agents.loader.max_skills_per_agent = 7` (Q-167) | Q-130 | قرار المالك قبل G1 |
| O-10 | CR لإضافة `pypdf` (BSD-3-Clause) و `olefile` (BSD-2-Clause) لمحللي PDF و MSG (DS-07.R011)؛ البديل قارئ CFB بالمكتبة القياسية | Q-151 | **أُغلق:** اعتمده المالك 2026-12-10 ([CR-002](../change-requests/CR-002-pdf-msg-parsers.md)) |
| O-11 | إضافة خدمة OPA (الصورة المثبتة نفسها) إلى `ci.yml` مع `MANSATI_TEST_OPA_URL=http://localhost:8181`، وخطوة `docker run --rm -v "$PWD:/w:ro" -w /w openpolicyagent/opa:1.23.0-static@sha256:5eda3af02ff7b2c5f12bbf893a5bdebfde3adb8d6338e7fcf1f37d90b819e88d test app/policy/rego tests/rego` | Q-182 | بدونها تُتخطى اختبارات التكافؤ مع OPA الحقيقي في CI بسبب صريح |
| O-12 | مدة الاحتفاظ بسجل قرارات السياسة في ADR-005 (المؤقت 365 يوماً، وهو أيضاً أرضية دالة المحو) | Q-185 | قرار المالك؛ تغيير الأرضية بترحيل |
| O-13 | توليد زوج مفاتيح Ed25519 لتوقيع تصدير التدقيق لكل تثبيت خارج المستودع: الخاص سرٌّ عبر `MANSATI_AUDIT_EXPORT_KEY_FILE`، والعام للعميل للتحقق دون اتصال | Q-201 | بدونه `GET /audit/export` يعيد 503 (`export_key_missing`) |
| O-14 | في `ci.yml`: (1) إعادة محاولة توقيع cosign عند تعطل سجل الشفافية (Rekor أعاد 500 مرتين في 2026-12-11 فأفشل `cd4ba8a` و `80cc183`)؛ (2) خطوة `python -m scripts.ci.style_pack --check` لكشف انحراف قواعد الحزمة عن ملفها | CI 2026-12-11، T-109 | ملف محمي `.github/` |
