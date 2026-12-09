# D03-apply: تطبيق تفويض الدمج والرفع

توجيه المالك D03 (2026-12-09) يفوّض المعماري بدمج المهام المعتمدة في `main` ورفعها من T-004. لكن ثلاثة ملفات محمية تمنع ذلك الآن، والمعماري لا يعدّلها بنفسه:
- **`.claude/settings.json`:** يمنع `git merge` و `git push origin main`.
- **`CLAUDE.md` §4:** ينص على أن "المالك يدمج".
- **`deep-specs/source/`:** محمي بالـ hook، ومكان النص الحرفي للتوجيه.

| الملف الجاهز | يحل محل | التغيير |
|---|---|---|
| `settings.json.proposed` | `.claude/settings.json` | حذف المنعين `Bash(git merge*)` و `Bash(git push origin main*)` فقط. منع `--force` و `reset --hard` و `--no-verify` وفروع `owner/*` باقٍ |
| `CLAUDE.md.proposed` | `CLAUDE.md` | §4: المعماري يدمج ويرفع بعد نجاح CI؛ المسارات المحمية و CR يدمجها المالك |
| `D03.md.proposed` | `docs/architecture/deep-specs/source/D03.md` | نص التوجيه حرفياً |

السجل (P-20) وصف المتطلب (DS-14.R039) في هذا الفرع. السكربت يضيف المصدر ويعيد التوليد ويتحقق في commit واحد.

**التطبيق:** من جذر المستودع: `pwsh -File docs/change-requests/D03-apply/apply.ps1`.

**أثر جانبي:** الباني يقرأ الإعدادات نفسها، فيصبح الدمج غير ممنوع تقنياً عليه أيضاً. القاعدة في `CLAUDE.md` §4 ("لا تدمج بنفسك") تبقى ملزمة له، والمعماري يتحقق من سجل `main` عند كل مراجعة.
