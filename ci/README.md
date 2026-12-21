# ci: خط CI المقترح (T-003)

`.github/` مسار محمي، فالـ workflow الكامل هنا: [`ci.proposed.yml`](ci.proposed.yml). ينسخه المالك
إلى `.github/workflows/ci.yml` على فرع `owner/*`. الاختبار `tests/unit/test_ci_workflow.py` يضمن أنه
يحتفظ بخطوات `ci.yml` الحالية كلها بأوامرها وشروطها، مع تغييرين مقصودين فقط:
- كل `uses:` مثبت ببصمة commit كاملة (40 حرفاً)، والوسم تعليق بجانبها (أمن سلسلة التوريد، DS-11).
- خطوة deep-specs أُعيدت تسميتها إلى "فحص تغطية المواصفات العميقة وربط السجل (build.py --check)"،
  بحذف الادعاء المطلق من الاسم السابق (مراجعة T-003).

مهمة الواجهة (T-011) في ملف مستقل [`web-ci.proposed.yml`](web-ci.proposed.yml): `npm ci`، و lint، والأنواع،
و vitest بحد التغطية، و `npm audit`، والبناء. ينسخ المالك كتلة `web:` تحت `jobs:` في الملفين.

## المهام
| المهمة | الخطوات | يفشل عند |
|---|---|---|
| `deep-specs` | كما في `ci.yml` الحالي، بالتغييرين أعلاه | انقطاع التغطية، تعديل `source/`، وصف PR بلا DS |
| `python` | القفل (`verify` و `drift` و `wheels`: كل حزمة تشغيل لها عجلة musl أو نقية، Q-281)، و ruff، و mypy، و pytest بحد التغطية (ومعه اختبارات `tests/integration` على خدمة PostgreSQL 16 مؤقتة، T-005)، والادعاءات المطلقة | أي مخالفة، أو تعذر الاتصال بخدمة PostgreSQL |
| `dependency-audit` | `pip-audit` على القفلين | أي ثغرة معروفة |
| `images` | بناء `docker/*.Dockerfile`، و Trivy على الصور المبنية والمسحوبة، و SBOM بصيغة CycloneDX | أي ثغرة عالية أو حرجة، ومنها غير المُصلحة (A9) |
| `sign` | على `main` فقط: دفع الصور الممسوحة نفسها إلى GHCR، وتوقيع cosign keyless، وإرفاق SBOM، والتحقق | فشل التوقيع أو التحقق |

## استثناءات وقرارات موثقة
| البند | القرار | المرجع | تاريخ المراجعة |
|---|---|---|---|
| عمر الصور الأساسية | استثناء من قاعدة الأربعة عشر يوماً لـ `python:3.12.16-alpine3.25` و `postgres:16.16-alpine3.25` (بُنيتا 2026-12-08)، لأن الأمن مقدَّم على العمر: الصور الأقدم تحمل ثغرات عالية وحرجة (A9). القفل نفسه يحترم القاعدة (`--exclude-newer`). يُدرج في T-012 | مراجعة T-003 (المعماري، 2026-12-09) | 2026-12-22 (حين تبلغ الصورتان 14 يوماً) |
| بناء غير متطابق بايتياً | `apk upgrade` في `docker/python.Dockerfile` و `docker/web.Dockerfile` و `docker/postgres.Dockerfile` يجعل إعادة البناء تنتج صورة مختلفة. مقبول لأن مهمة `sign` توقّع بصمة الصورة نفسها التي فُحصت في `images` (تنتقل بينهما في `images.tar`)، فلا تُنشر صورة غير ممسوحة | مراجعة T-003 (المعماري، 2026-12-09) | مع كل تحديث للصور الأساسية |

## الأسرار
لا أسرار مخزنة. `sign` يستخدم `GITHUB_TOKEN` المدمج (`packages: write`) وهوية OIDC
(`id-token: write`) للتوقيع بلا مفاتيح. لا سر في GitHub Secrets مطلوب لهذه المرحلة.
كلمة مرور خدمة PostgreSQL في مهمة `python` (`change-me-ci-ephemeral`) قيمة وهمية مكتوبة في الملف عمداً:
الحاوية مؤقتة، منشورة على 127.0.0.1 في المشغّل وحده، وتُحذف بانتهاء المهمة، ولا تحمل بيانات.

## محلياً
```
python -m pip install --require-hashes -r requirements-dev.lock
python scripts/ci/lockfile.py verify
python scripts/ci/lockfile.py wheels
ruff check . && ruff format --check . && mypy && pytest
python scripts/ci/check_claims.py
pip-audit -r requirements.lock --require-hashes --disable-pip
```
اختبارات التكامل على PostgreSQL (تُتخطى بسبب صريح إن لم يُضبط `MANSATI_TEST_DB_HOST`؛ المتغيرات في `.env.example`):
```
docker build -f docker/postgres.Dockerfile -t mansati/postgres:dev .
docker run -d --rm --name mansati-test-pg -p 127.0.0.1:55432:5432 -e POSTGRES_USER=mansati -e POSTGRES_PASSWORD=change-me-local-test -e POSTGRES_DB=mansati mansati/postgres:dev
MANSATI_TEST_DB_HOST=127.0.0.1 MANSATI_TEST_DB_PORT=55432 MANSATI_TEST_DB_ADMIN_USER=mansati MANSATI_TEST_DB_ADMIN_PASSWORD=change-me-local-test MANSATI_TEST_DB_ADMIN_DB=mansati pytest
```
### بوابة ما قبل الدمج في `main`
لا دمج في `main` إلا بعد نجاح كل ما سبق محلياً، ومعه اختبارات التكامل على PostgreSQL أعلاه وبناء الصور الثلاث وفحص ثغراتها بنفس Trivy المثبت في `ci.proposed.yml`:
```
python scripts/ci/lockfile.py wheels
for name in python postgres web; do docker build --no-cache -t "mansati/$name:gate" -f "docker/$name.Dockerfile" . || break; done
TRIVY_IMAGE="$(sed -n 's/^  TRIVY_IMAGE: //p' ci/ci.proposed.yml)"
for image in mansati/python:gate mansati/postgres:gate mansati/web:gate $(docker compose --env-file .env.example config --images | grep '@sha256:'); do
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock "$TRIVY_IMAGE" image --scanners vuln --severity HIGH,CRITICAL --exit-code 1 "$image" || break
done
```
`--no-cache` لازم: طبقة `apk upgrade` المحفوظة محلياً تبقى بحزم قديمة، وCI يبني من الصفر (Q-287).
السبب: انكسر `main` خمس عشرة مرة بين 9 و 12 ديسمبر 2026 (سطر طويل E501، واختبارات خلف رفع إصدار عقد،
وبناء صورة Alpine لـ duckdb بلا عجلة musl، Q-281)، وكل مرة لم يُكتشف الكسر إلا بعد الرفع.

بعد تعديل التبعيات في `pyproject.toml`: `python scripts/ci/lockfile.py compile` (يتطلب uv من قفل التطوير).

## استثناءات قاعدة العمر (EXCLUDE_NEWER / --before)

| الحزمة | الإصدار | السبب | القرار |
|---|---|---|---|
| `cross-spawn` (npm، تطوير، عابرة) | 7.1.2 | سد ثغرة حرجة GHSA-ghv9-86vm-4v8m | Q-105 |
| `minimatch` (npm، تطوير، عابرة) | 11.0.12 | سد ثغرة منخفضة GHSA-3924-r96c-gp9w | Q-105 |
