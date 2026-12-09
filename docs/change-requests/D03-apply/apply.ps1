# تطبيق تفويض D03: يزيل منع الدمج والرفع إلى main عن المعماري، ويسجّل التوجيه مصدراً.
# يشغّله المالك من جذر المستودع (02-final-handoff-pack) في PowerShell 7.
$ErrorActionPreference = 'Stop'
$S = 'docs/change-requests/D03-apply'
git switch main
git fetch origin
git merge --ff-only origin/main
git merge --ff-only origin/arch/d03-merge-delegation
git switch -c owner/d03-merge-delegation
Copy-Item "$S/D03.md.proposed"        'docs/architecture/deep-specs/source/D03.md' -Force
Copy-Item "$S/settings.json.proposed" '.claude/settings.json' -Force
Copy-Item "$S/CLAUDE.md.proposed"     'CLAUDE.md' -Force
python docs/architecture/deep-specs/_build/build.py
python docs/architecture/deep-specs/_build/build.py --check
if ($LASTEXITCODE -ne 0) { throw 'build.py --check failed' }
git add -A docs/architecture/deep-specs CLAUDE.md .claude/settings.json
git commit -m "D03: delegate merge and push to main to the architect from T-004" -m "Removes the git merge and git push origin main deny rules; CLAUDE.md §4 records the delegation; owner directive D03 added as a verbatim source." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git switch main
git merge --no-ff owner/d03-merge-delegation -m "Merge owner/d03-merge-delegation: architect merge delegation (D03)"
git push origin main owner/d03-merge-delegation
git log --oneline -3
