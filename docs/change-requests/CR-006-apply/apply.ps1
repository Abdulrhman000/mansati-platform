# يطبق CR-006 على الملفات المحمية. يشغّله المالك من جذر المستودع (02-final-handoff-pack) في PowerShell 7.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:PYTHONUTF8 = '1'
$S = 'docs/change-requests/CR-006-apply'
if (git status --porcelain --untracked-files=no) { throw 'توجد تعديلات غير محفوظة. لم يتغير شيء.' }
git switch main
git fetch origin
git merge --ff-only origin/main
git switch -c owner/cr-006
git apply --index "$S/owner-protected.patch"
Copy-Item "$S/D05.md.proposed" 'docs/architecture/deep-specs/source/D05.md'
python "$S/add_requirement.py"
python docs/architecture/deep-specs/_build/build.py
python docs/architecture/deep-specs/_build/build.py --check
git add docs/architecture/deep-specs
git commit -m "CR-006: amend the protected documents and record owner directive D05" -m "Trial-run exceptions, several fixed pipelines, text segments in PostgreSQL, the local folder connector outside G5." -m "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
git switch main
git merge --no-ff owner/cr-006 -m "Merge owner/cr-006: CR-006 protected amendments (D05)"
git push origin main owner/cr-006
git log --oneline -3
