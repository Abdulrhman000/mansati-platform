# تطبيق تعديلات CR-001 المحمية على فرع المالك ودمجها في main.
# يشغّله المالك من جذر المستودع (02-final-handoff-pack) في PowerShell.
# المعماري لا يملك إنشاء فروع owner/* ولا تعديل المسارات المحمية ولا الدمج (CLAUDE.md §4 و .claude/settings.json).
$ErrorActionPreference = 'Stop'
$S = 'docs/change-requests/CR-001-apply'

git switch arch/g0-five-pillars
git switch -c owner/g0-five-pillars

Copy-Item "$S/CLAUDE.md.proposed"               'CLAUDE.md' -Force
Copy-Item "$S/ADR-000.proposed.md"              'docs/decisions/ADR-000-governing-principles-and-scope.md' -Force
Copy-Item "$S/ADR-001.proposed.md"              'docs/decisions/ADR-001-licensing-and-distribution.md' -Force
Copy-Item "$S/ADR-002.proposed.md"              'docs/decisions/ADR-002-hosting-data-residency-and-models.md' -Force
Copy-Item "$S/ADR-003.proposed.md"              'docs/decisions/ADR-003-security-identity-and-compliance-baseline.md' -Force
Copy-Item "$S/ADR-004.proposed.md"              'docs/decisions/ADR-004-agent-intelligence-skills-and-autonomy.md' -Force
Copy-Item "$S/ADR-005.proposed.md"              'docs/decisions/ADR-005-data-integration-and-retention.md' -Force
Copy-Item "$S/decisions-README.proposed.md"     'docs/decisions/README.md' -Force
Copy-Item "$S/mvp-acceptance.proposed.md"       'docs/acceptance-criteria/mvp-acceptance.md' -Force
Copy-Item "$S/pull_request_template.proposed.md" '.github/pull_request_template.md' -Force
Copy-Item "$S/pre-commit.proposed"              'scripts/hooks/pre-commit' -Force
New-Item -ItemType Directory -Force '.github/workflows' | Out-Null
Copy-Item "$S/ci.proposed.yml"                  '.github/workflows/ci.yml' -Force

python docs/architecture/deep-specs/_build/build.py --check
if ($LASTEXITCODE -ne 0) { throw 'build.py --check failed' }

git add CLAUDE.md docs/decisions docs/acceptance-criteria .github scripts/hooks
git commit -m "CR-001 (approved 2026-12-09): apply protected-doc amendments, close G0" -m "ADR-000 rev 2 Accepted; ADR-001..005 amended; CLAUDE.md five pillars and maturity gate; A11-A17; PR template DS field; CI build.py --check; pre-commit protects deep-specs/source." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"

git switch main
git merge --no-ff owner/g0-five-pillars -m "Merge owner/g0-five-pillars: G0 baseline (five pillars, deep-specs, CR-001)"
git config core.hooksPath scripts/hooks
git log --oneline -5
