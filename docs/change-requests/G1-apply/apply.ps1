# تطبيق قرارات G1 (D04) على الملفات المحمية. يشغّله المالك من جذر المستودع (02-final-handoff-pack) في PowerShell 7.
$ErrorActionPreference = 'Stop'
$S = 'docs/change-requests/G1-apply'
git switch main
git fetch origin
git merge --ff-only origin/main
git switch -c owner/g1-close
Copy-Item "$S/D04.md.proposed"              'docs/architecture/deep-specs/source/D04.md' -Force
Copy-Item "$S/ADR-000.proposed.md"          'docs/decisions/ADR-000-governing-principles-and-scope.md' -Force
Copy-Item "$S/ADR-001.proposed.md"          'docs/decisions/ADR-001-licensing-and-distribution.md' -Force
Copy-Item "$S/ADR-003.proposed.md"          'docs/decisions/ADR-003-security-identity-and-compliance-baseline.md' -Force
Copy-Item "$S/decisions-README.proposed.md" 'docs/decisions/README.md' -Force
python "$S/patch.py"
python docs/architecture/deep-specs/_build/build.py
python docs/architecture/deep-specs/_build/build.py --check
if ($LASTEXITCODE -ne 0) { throw 'build.py --check failed' }
git add -A docs/architecture docs/decisions
git commit -m "G1 closed (D04): UAE, Abu Dhabi Government Performance and Excellence System 2026, dual AWS + on-prem, SIEM in V1.0 beta (CR-003), zeroing tool as foundation behind an analysis gate (T-200), corporate style pack v3 mandatory, retention 365 days" -m "Adds owner directive D04 verbatim as a source, DS-14 requirement and ledger item P-21; amends ADR-000, ADR-001, ADR-003 and closes the three G1 questions in docs/decisions/README.md." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git switch main
git merge --no-ff owner/g1-close -m "Merge owner/g1-close: G1 decisions (D04)"
git push origin main owner/g1-close
git log --oneline -3
