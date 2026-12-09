# ci: خط CI المقترح (T-003)

`.github/` مسار محمي، فالـ workflow الكامل هنا: [`ci.proposed.yml`](ci.proposed.yml). ينسخه المالك
إلى `.github/workflows/ci.yml` على فرع `owner/*`. الاختبار `tests/unit/test_ci_workflow.py` يضمن أنه
يحتفظ بخطوات `ci.yml` الحالية كلها.

## المهام
| المهمة | الخطوات | يفشل عند |
|---|---|---|
| `deep-specs` | كما في `ci.yml` الحالي حرفياً | انقطاع التغطية، تعديل `source/`، وصف PR بلا DS |
| `python` | القفل (`verify` و `drift`)، و ruff، و mypy، و pytest بحد التغطية، والادعاءات المطلقة | أي مخالفة |
| `dependency-audit` | `pip-audit` على القفلين | أي ثغرة معروفة |
| `images` | بناء `docker/*.Dockerfile`، و Trivy على الصور المبنية والمسحوبة، و SBOM بصيغة CycloneDX | أي ثغرة عالية أو حرجة، ومنها غير المُصلحة (A9) |
| `sign` | على `main` فقط: دفع الصور الممسوحة نفسها إلى GHCR، وتوقيع cosign keyless، وإرفاق SBOM، والتحقق | فشل التوقيع أو التحقق |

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
