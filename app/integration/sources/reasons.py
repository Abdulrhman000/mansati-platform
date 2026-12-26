"""حالات التغطية الست وأسبابها (T-411): لكل رمز نص للناس، وما يفعله المستخدم.

الرموز ثابتة ويعتمد عليها غيرنا، والنصوص تتغير. رمز بلا نص هنا يوقفه
``tests/unit/test_file_coverage.py``، ولا يقبله ``processing``.
"""

from __future__ import annotations

READ, PARTIAL, FAILED, DUPLICATE, EXCLUDED, WAITING = STATES = (
    "read", "partial", "failed", "duplicate", "excluded", "waiting")  # fmt: skip
LABELS = {
    READ: "قُرئ", PARTIAL: "قُرئ بعضه", FAILED: "تعذرت قراءته", DUPLICATE: "مكرر",
    EXCLUDED: "مستبعد", WAITING: "ينتظر",
}  # fmt: skip

WHOLE, SOME_PAGES, NO_TEXT = "all_pages_read", "some_pages_unread", "no_text_found"
NOT_YET, DIED, NEWER = "not_extracted_yet", "attempt_died", "new_extractor_version"
EXHAUSTED, UNREADABLE_CONTENT = "attempts_exhausted", "content_unreadable"
FAILURES = frozenset({UNREADABLE_CONTENT})
"""ما يعلنه المستخرج نهائياً بلا صفحات. و``NO_TEXT`` يستنتجها ``processing`` من الصفحات."""

STORED, OPENED, PARSER_FAILED = "stored", "archive_opened", "parser_failed"
STORAGE_FULL, ARCHIVE_UNREADABLE = "source_storage_full", "archive_unreadable"
IN_SCAN = {STORED: "حُفظ في المنصة", OPENED: "أرشيف فُتح، وكل ملف فيه يُعد وحده"}
"""في الجرد وحده، وليسا سببي تغطية: المحفوظ يصير «ينتظر»، والأرشيف المفتوح لا يُعد."""

_RESCAN = "ثم أعد الجرد"
_SPLIT = f"قسّم الملف إلى ملفات أصغر {_RESCAN}"
_SAVE_AGAIN = f"افتح الملف في برنامجه واحفظ نسخة جديدة منه في المجلد {_RESCAN}"
_ZIP_AGAIN = f"فك الأرشيف على جهازك وأعد ضغطه بصيغة ZIP عادية {_RESCAN}"
_NOTHING = "لا يلزمك شيء"
REASONS: dict[str, tuple[str, str]] = {
    WHOLE: ("قُرئت كل صفحاته", _NOTHING),
    SOME_PAGES: ("في الملف صفحات لم يُستخرج منها نص",
                 "راجع الصفحات الناقصة، فقد تكون صوراً. نسخة نصية من الملف تكملها"),
    NO_TEXT: ("لا نص في الملف؛ غالباً صفحاته صور ممسوحة",
              f"ضع نسخة نصية منه في المجلد {_RESCAN}"),
    UNREADABLE_CONTENT: ("حُفظ الملف وتعذر استخراج نصه", _SAVE_AGAIN),
    EXHAUSTED: ("توقفت قراءته أكثر من مرة",
                f"{_SAVE_AGAIN}، أو أبلغ مشغّل المنصة"),
    NOT_YET: ("حُفظ في المنصة ولم يُستخرج نصه بعد", _NOTHING),
    DIED: ("انقطعت قراءته وستُعاد", _NOTHING),
    NEWER: ("تعذرت قراءته سابقاً، وستُعاد بأداة أحدث", _NOTHING),
    "same_content": ("محتواه مطابق لملف آخر في المصدر نفسه، والآخر هو المحسوب", _NOTHING),
    "excluded_by_person": ("استبعده شخص بسبب مسجل", "أعد إدراجه إن أردت قراءته"),
    "missing_from_source": ("لم يعد في المجلد",
                            f"إن كنت تحتاجه فأعده إلى المجلد {_RESCAN}"),
    # ما لم يُحفظ في الجرد
    "empty": ("الملف فارغ", f"ضع نسخة سليمة منه في المجلد {_RESCAN}، أو استبعده"),
    "too_large": ("الملف أكبر من الحد المسموح", _SPLIT),
    "unsupported_type": ("نوع الملف غير مدعوم",
                         f"احفظه بصيغة PDF أو Word أو Excel حديثة {_RESCAN}، أو استبعده"),
    "extension_mismatch": ("امتداد اسم الملف لا يطابق نوعه الفعلي",
                           f"صحح الامتداد أو احفظه من برنامجه {_RESCAN}"),
    "macro_content": ("في الملف وحدات ماكرو", f"احفظه بصيغة بلا ماكرو {_RESCAN}"),
    "encrypted": ("الملف محمي بكلمة مرور", f"أزل كلمة المرور من نسخة المجلد {_RESCAN}"),
    "archive_limits": ("محتوى الملف بعد فكه يتجاوز الحد المسموح", _SPLIT),
    "archive_bomb": ("نسبة ضغط الملف غير معتادة، فلم يُفتح حمايةً للجهاز", _SAVE_AGAIN),
    "xml_forbidden": ("في بنية الملف تعريفات لا تسمح بها المنصة", _SAVE_AGAIN),
    "xml_limits": ("بنية الملف أعمق من الحد المسموح", _SAVE_AGAIN),
    "malformed": ("الملف تالف أو غير مكتمل", f"ضع نسخة سليمة منه في المجلد {_RESCAN}"),
    "table_limits": ("الجدول أكبر من الحد المسموح", f"قسّم الجدول إلى ملفات أصغر {_RESCAN}"),
    "page_limits": ("عدد الصفحات يتجاوز الحد المسموح", _SPLIT),
    "pdf_limits": ("بنية ملف PDF تتجاوز الحد المسموح", _SAVE_AGAIN),
    "old_office_format": ("صيغة Office قديمة: DOC أو XLS أو PPT",
                          f"افتحه في برنامجه واحفظه بصيغة DOCX أو XLSX أو PPTX {_RESCAN}"),
    # الأرشيفات (T-413)
    "archive_not_opened": ("ملف مضغوط بصيغة لا تفتحها المنصة، مثل RAR و 7z",
                           f"فك ضغطه في المجلد، أو أعد ضغطه بصيغة ZIP {_RESCAN}"),
    "archive_too_deep": ("أرشيف داخل أرشيفات أكثر من الحد المسموح، فلم يُفتح",
                         f"فك هذا الأرشيف في المجلد {_RESCAN}"),
    "archive_unsafe": ("بنية الأرشيف غير سليمة: ملفاته متراكبة، فلم يُفتح", _ZIP_AGAIN),
    "archive_method": ("ضُغط بطريقة لا تفكها المنصة", _ZIP_AGAIN),
    "archive_path_unsafe": ("اسمه في الأرشيف يشير إلى مكان خارجه أو أطول من الحد",
                            f"ضع الملف نفسه في المجلد باسم عادي {_RESCAN}"),
    ARCHIVE_UNREADABLE: ("تعذر فتح الأرشيف الذي يحويه في آخر جرد",
                         f"أغلق الأرشيف أو اسمح بقراءته {_RESCAN}"),
    STORAGE_FULL: ("بلغت ملفات المصدر المحفوظة حدها، فلم يُحفظ هذا الملف",
                   "انقله إلى مجلد آخر وأضفه مصدراً، أو اطلب من مشغّل المنصة رفع الحد"),
    PARSER_FAILED: ("تعذر فحص الملف", _SAVE_AGAIN),
    "cannot_open": ("تعذر فتح الملف؛ قد يكون مفتوحاً في برنامج آخر أو بلا إذن قراءة",
                    f"أغلقه أو اسمح بقراءته {_RESCAN}"),
    "changed_while_reading": ("تغيّر الملف أثناء قراءته", "أعد الجرد بعد انتهاء تعديله"),
    "folder_unreadable": ("تعذر فتح المجلد الذي يحويه",
                          f"اسمح للمنصة بقراءة هذا المجلد {_RESCAN}"),
    "link": ("اختصار أو رابط أو ملف سحابي غير محفوظ على الجهاز",
             f"ضع الملف نفسه في المجلد {_RESCAN}، أو استبعد الرابط"),
    "special_file": ("ليس ملفاً عادياً", "استبعده"),
}  # fmt: skip


def said(reason: str) -> str:
    """نص سبب في صفحة الجرد."""
    return IN_SCAN[reason] if reason in IN_SCAN else REASONS[reason][0]


def explain(reason: str) -> dict[str, str]:
    text, action = REASONS[reason]
    return {"reason_ar": text, "action_ar": action}
