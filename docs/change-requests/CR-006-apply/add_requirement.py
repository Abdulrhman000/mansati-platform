"""يضيف متطلب D05 إلى requirements.tsv مرة واحدة، لأن مرساته لا تصح قبل وجود source/D05.md."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TSV = ROOT / "docs/architecture/deep-specs/_build/requirements.tsv"
ROW = "\t".join((
    "DS-14", "V1.0", "PD", "P-22", "ALL", "D05.L001-L066",
    "اعتماد خارطة M1 و CR-006 وأمر بدء التنفيذ",
    "تُنفذ خطة M1 بأولوية على بقية β و GA، مع حماية المتطلبات من السقوط، ومقاييس مستقلة لجودة القراءة،"
    " وتجربة X-04 مبكراً، وتجربة للمالك بعد كل دفعة، ومراجعة أمنية مستقلة لفهرسة النص المشفر قبل بيانات"
    " العملاء، وتقرير عند كل خمس شرائح. توزيع البنود على المهام في 06-m1-execution.md.",
))
text = TSV.read_bytes().decode("utf-8")
if "D05.L001" not in text:
    end = "\r\n" if "\r\n" in text else "\n"
    TSV.write_bytes((text.rstrip("\r\n") + end + ROW + end).encode("utf-8"))
