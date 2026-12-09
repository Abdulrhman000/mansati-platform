# ci: خط CI المقترح (T-003)

`.github/` مسار محمي، فالـ workflow الكامل هنا: [`ci.proposed.yml`](ci.proposed.yml). ينسخه المالك
إلى `.github/workflows/ci.yml` على فرع `owner/*`. الاختبار `tests/unit/test_ci_workflow.py` يضمن أنه
يحتفظ بخطوات `ci.yml` الحالية كلها بأوامرها وشروطها، مع تغييرين مقصودين فقط:
- كل `uses:` مثبت ببصمة commit كاملة (40 حرفاً)، والوسم تعليق بجانبها (أمن سلسلة التوريد، DS-11).
- خطوة deep-specs أُعيدت تسميتها إلى "فحص تغطية المواصفات العميقة وربط السجل (build.py --check)"،
  بحذف الادعاء المطلق من الاسم السابق (مراجعة T-003).

## المهام
| المهمة | الخطوات | يفشل عند |
|---|---|---|
| `deep-specs` | كما في `ci.yml` الحالي، بالتغييرين أعلاه | انقطاع التغطية، تعديل `source/`، وصف PR بلا DS |
| `python` | القفل (`verify` و `drift`)، و ruff، و mypy، و pytest بحد التغطية، والادعاءات المطلقة | أي مخالفة |
| `dependency-audit` | `pip-audit` على القفلين | أي ثغرة معروفة |
| `images` | بناء `docker/*.Dockerfile`، و Trivy على الصور المبنية والمسحوبة، و SBOM بصيغة CycloneDX | أي ثغرة عالية أو حرجة، ومنها غير المُصلحة (A9) |
| `sign` | على `main` فقط: دفع الصور الممسوحة نفسها إلى GHCR، وتوقيع cosign keyless، وإرفاق SBOM، والتحقق | فشل التوقيع أو التحقق |

## استثناءات وقرارات موثقة
| البند | القرار | المرجع | تاريخ المراجعة |
|---|---|---|---|
| عمر الصور الأساسية | استثناء من قاعدة الأربعة عشر يوماً لـ `python:3.12.16-alpine3.25` و `postgres:16.16-alpine3.25` (بُنيتا 2026-12-08)، لأن الأمن مقدَّم على العمر: الصور الأقدم تحمل ثغرات عالية وحرجة (A9). القفل نفسه يحترم القاعدة (`--exclude-newer`). يُدرج في T-012 | مراجعة T-003 (المعماري، 2026-12-09) | 2026-12-22 (حين تبلغ الصورتان 14 يوماً) |
| بناء غير متطابق بايتياً | `apk upgrade` في `docker/web.Dockerfile` و `docker/postgres.Dockerfile` يجعل إعادة البناء تنتج صورة مختلفة. مقبول لأن مهمة `sign` توقّع بصمة الصورة نفسها التي فُحصت في `images` (تنتقل بينهما في `images.tar`)، فلا تُنشر صورة غير ممسوحة | مراجعة T-003 (المعماري، 2026-12-09) | مع كل تحديث للصور الأساسية |

## الأسرار
لا أسرار مخزنة. `sign` يستخدم `GITHUB_TOKEN` المدمج (`packages: write`) وهوية OIDC
(`id-token: write`) للتوقيع بلا مفاتيح. لا سر في GitHub Secrets مطلوب لهذه المرحلة.

## محلياً
```
python -m pip install --require-hashes -r requirements-dev.lock
python scripts/ci/lockfile.py verify
ruff check . && ruff format --check . && mypy && pytest
python scripts/ci/check_claims.py
pip-audit -r requirements.lock --require-hashes --disable-pip
```
بعد تعديل التبعيات في `pyproject.toml`: `python scripts/ci/lockfile.py compile` (يتطلب uv من قفل التطوير).
