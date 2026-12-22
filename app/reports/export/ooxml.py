"""حزمة OOXML بالمكتبة القياسية و ``lxml`` (C8، T-113؛ DS-12.R006): كتابة حتمية، وعزل اتجاه النص.

- ``package``: الأجزاء نفسها تعطي البايتات نفسها: ترتيب ثابت، وتاريخ ثابت في الأرشيف، وبلا ضغط
  (ناتج الضغط يتغير بإصدار zlib).
- ``clean``: يحذف محارف التحكم وعلامات BiDi الواردة في النص؛ العزل بنيوي في الملف لا بمحارف
  داخل النص (TG-021).
- ``split``: يقطع النص إلى مقاطع عربية ومقاطع لاتينية أو رقمية، فلا ينقلب رمز ولا رقم في سياق عربي.
- ``digits``: صورة الأرقام من إعداد المستأجر (``western`` أو ``arabic_indic``)؛ الرموز التي فيها حرف
  لاتيني تبقى كما هي.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping, Sequence
from typing import Any

from lxml import etree

CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CORE = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
_XML = "http://www.w3.org/XML/1998/namespace"
FIXED_DATE = (1980, 1, 1, 0, 0, 0)

_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069"
    r"\ud800-\udfff\ufffe\uffff]"
)
_D = "0-9٠-٩"
_LTR = re.compile(
    rf"(?:(?<!\S)[+\-−]|[%٪])?[A-Za-z{_D}]"
    rf"(?:[A-Za-z{_D}.,:/_@&=?#%+\-–−٪٫٬()]*[A-Za-z{_D}%٪])?"
)
_LATIN = re.compile(r"[A-Za-z]")
_WESTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬٪", "0123456789.,%")
_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def clean(text: str) -> str:
    return _CONTROL.sub("", text)


def split(text: str) -> list[tuple[str, bool]]:
    """(المقطع، أهو من اليسار إلى اليمين). رمزان متجاوران فيهما حرف لاتيني («ISO 9001») مقطع واحد؛
    ورقمان متجاوران مقطعان، فيبقى ترتيبهما عربياً."""
    out: list[tuple[str, bool]] = []
    end = 0
    for match in _LTR.finditer(text):
        between = text[end : match.start()]
        token = match.group(0)
        if between == " " and out and out[-1][1]:
            if _LATIN.search(out[-1][0] + token):
                out[-1] = (f"{out[-1][0]} {token}", True)
                end = match.end()
                continue
        if between:
            out.append((between, False))
        out.append((token, True))
        end = match.end()
    if end < len(text):
        out.append((text[end:], False))
    return out


def digits(text: str, system: str) -> str:
    def one(token: str) -> str:
        if _LATIN.search(token):
            return token
        plain = token.translate(_WESTERN)
        if system != "arabic_indic":
            return plain
        if len(re.findall(r"[./\-–]", plain.lstrip("+-−"))) < 2:  # ما فوق ذلك تاريخ أو رمز
            plain = plain.replace(".", "٫").replace(",", "٬").replace("%", "٪")
        return plain.translate(_INDIC)

    return "".join(one(part) if ltr else part for part, ltr in split(text))


def el(
    ns: str, tag: str, attrs: Mapping[str, Any] | None = None, *children: Any, prefix: str = ""
) -> Any:
    """عنصر باسم وسماته في نطاق ``ns`` (بادئة ``w:``) أو بلا نطاق (الجداول)."""
    node = etree.Element(f"{{{ns}}}{tag}", nsmap={prefix or None: ns})
    for name, value in (attrs or {}).items():
        node.set(f"{{{ns}}}{name}" if prefix and ":" not in name and "{" not in name else name,
                 str(value))  # fmt: skip
    for child in children:
        if isinstance(child, str):
            node.text = child
        elif child is not None:
            node.append(child)
    return node


def text_el(ns: str, tag: str, value: str, prefix: str = "") -> Any:
    node = el(ns, tag, None, value, prefix=prefix)
    node.set(f"{{{_XML}}}space", "preserve")
    return node


def xml(root: Any) -> bytes:
    etree.cleanup_namespaces(root)
    out: bytes = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return out


def relationships(items: Sequence[tuple[str, str]]) -> bytes:
    """(النوع، الهدف) بمعرّفات ``rId1``… بترتيبها. لا علاقة خارجية أبداً."""
    root = el(RELS, "Relationships")
    for number, (kind, target) in enumerate(items, 1):
        root.append(el(RELS, "Relationship",
                       {"Id": f"rId{number}", "Type": kind, "Target": target}))  # fmt: skip
    return xml(root)


def core_properties(title: str, classification: str) -> bytes:
    """خصائص الملف: العنوان والتصنيف واللغة. بلا اسم شخص ولا وقت إنشاء."""
    root = etree.Element(f"{{{CORE}}}coreProperties", nsmap={"cp": CORE, "dc": DC})
    for tag, value in ((f"{{{CORE}}}category", classification), (f"{{{DC}}}language", "ar"),
                       (f"{{{DC}}}title", clean(title))):  # fmt: skip
        etree.SubElement(root, tag).text = value
    return xml(root)


def package(
    parts: Mapping[str, bytes], overrides: Mapping[str, str], main: str, title: str,
    classification: str,
) -> bytes:  # fmt: skip
    """الملف كاملاً: ``parts`` أجزاء المستند، و ``overrides`` نوع محتوى كل جزء."""
    types = el(CONTENT_TYPES, "Types")
    for extension, kind in (("rels", "application/vnd.openxmlformats-package.relationships+xml"),
                            ("xml", "application/xml")):  # fmt: skip
        types.append(el(CONTENT_TYPES, "Default",
                        {"Extension": extension, "ContentType": kind}))  # fmt: skip
    core = "application/vnd.openxmlformats-package.core-properties+xml"
    for name, kind in {**overrides, "docProps/core.xml": core}.items():
        types.append(el(CONTENT_TYPES, "Override",
                        {"PartName": f"/{name}", "ContentType": kind}))  # fmt: skip
    kind = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
    everything = {
        "[Content_Types].xml": xml(types),
        "_rels/.rels": relationships([(f"{OFFICE_RELS}/officeDocument", main),
                                      (kind, "docProps/core.xml")]),
        "docProps/core.xml": core_properties(title, classification),
        **parts,
    }  # fmt: skip
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name, data in everything.items():
            info = zipfile.ZipInfo(name, FIXED_DATE)
            info.create_system = 0  # لا يتغير بنظام التشغيل
            archive.writestr(info, data)
    return buffer.getvalue()
