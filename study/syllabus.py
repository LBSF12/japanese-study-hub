"""Build the grammar syllabus (N3, N2) from the supplied lists.

Sources (read only; private; never copied into Git):
  exams/N3/JLPT Grammar.xlsx                       sheet "N3" (credits jlptsensei.com)
  exams/N3/passjapanesetest.com_N3_Grammar.pdf      5 pages with a text layer (N3 only)
  exams/N2/JLPT Grammar.xlsx                       sheet "N2" (same workbook)

Every row becomes a GrammarSourceEntry with its exact location. Rows are merged
into one GrammarPoint only when their normalised key is identical, or when an
explicit alias below says they are the same pattern. Different senses of one
form (e.g. によって "depending on" / "by means of" / "because of") stay separate.
PDF entries are listed by hand (label, page, key) because its table layout
doesn't extract cleanly; each is verified against the page text at import time.
"""

import json
import logging
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from django.conf import settings
from django.db import transaction

from .models import GrammarPoint, GrammarSourceEntry

XLSX_NAME = "JLPT Grammar.xlsx"
PDF_NAME = "passjapanesetest.com_N3_Grammar.pdf"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# xlsx pattern (normalised) -> canonical key(s). Only pairs checked to be the same pattern/sense.
ALIASES = {
    "てはじめて": ["て初めて"],
    "をはじめ": ["を始め"],
    "に関する": ["に関して・に関する"],
    "ふりをする": ["ふり"],
    "つい": ["つい〜てしまう"],
    "ずに": ["ず"],
    "べきだ": ["べき"],
    "わけだ": ["わけだ"],
    "に対して": ["に対して・に対する"],
    "とおりに": ["通り"],
    "切る": ["きる"],
    "気味": ["気味"],
    "と言えば": ["というと・といえば・といったら"],
    "と言うと": ["というと・といえば・といったら"],
    "ということだ": ["ということだ（伝聞）", "ということだ（結論）"],
    "によって/による": ["によって（〜次第）", "によって（方法）", "によって（原因）"],
}

# (page, label as printed, canonical key, text that must appear on that page)
PDF_ENTRIES = [
    (1, "V-Stem次第", "次第", "次第"), (1, "～たとたん", "たとたん", "たとたん"), (1, "～ほど", "ほど", "ほど"),
    (1, "V-るな", "な（禁止）", "V-るな"), (1, "V-ろ", "命令形", "V-ろ"), (1, "～ために", "ために", "ために"),
    (1, "～て初めて", "て初めて", "て初めて"), (1, "～によって (Depending on)", "によって（〜次第）", "Depending on"),
    (1, "～ば～ほど", "ば〜ほど", "ば～ほど"), (1, "～ばかり", "ばかり（だけ）", "Nばかり"),
    (1, "～たばかり", "たばかり", "たばかり"), (1, "～を始め", "を始め", "を始め"), (1, "～的", "的", "的"),
    (1, "～さえ～ば", "さえ〜ば", "さえ～ば"), (1, "～まま", "まま", "まま"), (1, "～としたら", "としたら", "としたら"),
    (1, "～たて", "たて", "たて"), (1, "～っぽい", "っぽい", "っぽい"), (1, "～に関して / に関する", "に関して・に関する", "に関して"),
    (1, "ふり", "ふり", "ふり"), (1, "おかげで", "おかげで", "おかげで"),
    (2, "つい～てしまう", "つい〜てしまう", "つい～てしまう"), (2, "V-ちゃう", "ちゃう", "V-ちゃう"), (2, "～さえ", "さえ", "Nさえ"),
    (2, "～に慣れる", "に慣れる", "に慣れる"), (2, "～に違いない", "に違いない", "に違いない"), (2, "V-ず", "ず", "V-ず"),
    (2, "～によると / ～によれば", "によると/によれば", "によると"), (2, "～代わりに", "代わりに", "代わりに"),
    (2, "～として", "として", "として"), (2, "～こそ", "こそ", "こそ"), (2, "～ないうちに", "ないうちに", "ないうちに"),
    (2, "～がち", "がち", "がち"), (2, "～と共に", "と共に", "と共に"), (2, "～たびに", "たびに", "たびに"),
    (2, "～について", "について", "について"), (2, "～べき", "べき", "べき"), (2, "～べきではない", "べきではない", "べきではない"),
    (2, "～ことはない", "ことはない", "ことはない"), (2, "～はずがない", "はずがない", "はずがない"),
    (2, "めったに～ない", "めったに〜ない", "めったに"),
    (3, "～わけです", "わけだ", "わけです"), (3, "～わけにはいかない", "わけにはいかない", "わけにはいかない"),
    (3, "～ないわけにはいかない", "ないわけにはいかない", "V-ないわけにはいかない"), (3, "～わけがない", "わけがない", "わけがない"),
    (3, "～ないわけがない", "ないわけがない", "ないわけがない"), (3, "～とは限らない", "とは限らない", "とは限らない"),
    (3, "～ついでに", "ついでに", "ついでに"), (3, "～ように言われた", "ように言われた", "ように言われた"),
    (3, "～ということです (Hearsay)", "ということだ（伝聞）", "(Hearsay)"),
    (3, "～ということです (Conclusion)", "ということだ（結論）", "(Conclusion)"),
    (3, "～ていく", "ていく", "V-ていく"), (3, "～てくる", "てくる", "V-てくる"), (3, "NってN", "NってN", "NってN"),
    (3, "V-Stem出す", "出す", "V-Stem出す"), (3, "V-ようとする", "ようとする", "V-ようとする"), (3, "～こともある", "こともある", "こともある"),
    (4, "～られてしまう", "られてしまう", "られてしまう"), (4, "～による / ～によって（方法）", "によって（方法）", "（方法）"),
    (4, "～に対する / ～に対して", "に対して・に対する", "に対して"), (4, "～につき～", "につき", "につき"),
    (4, "～通り", "通り", "通り"), (4, "V-ちゃいけない", "ちゃいけない", "V-ちゃいけない"),
    (4, "V-なきゃいけない", "なきゃいけない", "なきゃいけない"), (4, "V-なくちゃいけない", "なくちゃいけない", "なくちゃいけない"),
    (4, "V-なきゃ", "なきゃ", "V-なきゃ"), (4, "～っけ", "っけ", "っけ"), (4, "Nって", "って（は）", "Nって"),
    (4, "～ほど～ない", "ほど〜ない", "ほど～ない"), (4, "V-Stem、～", "連用中止形", "V-Stem、"), (4, "～きる", "きる", "きる"),
    (4, "～というと / といえば / といったら", "というと・といえば・といったら", "といえば"),
    (4, "～による / ～によって（理由・原因）", "によって（原因）", "（理由・原因）"), (4, "～うちに", "うちに", "うちに"),
    (4, "～ばいいのに", "ばいいのに", "ばいいのに"), (4, "～てもらってもいいですか？", "てもらってもいいですか", "てもらってもいい"),
    (4, "～かのよう（に、な）", "かのように", "かのよう"),
    (5, "～向け", "向け", "向け"), (5, "～最中（に）", "最中に", "最中"), (5, "～しかない", "しかない", "しかない"),
    (5, "～からこそ", "からこそ", "からこそ"), (5, "からといって", "からといって", "からといって"), (5, "～ぎみ", "気味", "ぎみ"),
    (5, "～っぱなし", "っぱなし", "っぱなし"), (5, "～とか～とか", "とか〜とか", "とか～とか"),
    (5, "～てはいけない", "てはいけない", "V-てはいけない"), (5, "～なくてはいけない", "なくてはいけない", "V-なくてはいけない"),
    (5, "～でございます", "でございます", "でございます"), (5, "～だそうです", "だそうです", "だそうです"),
]


def normalise(raw):
    """'～さえ～ば' → 'さえ〜ば'; 'によると /によれば' → 'によると/によれば'; '最中（に）' → '最中に'."""
    s = unicodedata.normalize("NFC", raw or "").strip()
    s = s.replace("～", "〜").replace("~", "〜")
    s = re.sub(r"\s+", "", s)
    s = s.replace("（", "").replace("）", "") if re.fullmatch(r".+（[^）]+）", s) and "・" not in s else s
    return s.strip("〜")


def source_dir(level="N3"):
    return Path(settings.JSH_SOURCE_DIR) / "exams" / level


def read_xlsx(path, sheet="N3"):
    """Rows of one level's sheet: [(row_number, pattern, meaning)] using only the standard library."""
    with zipfile.ZipFile(path) as z:
        shared = ["".join(t.text or "" for t in si.iter("{%s}t" % NS["m"]))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
        workbook = ET.fromstring(z.read("xl/workbook.xml"))
        names = [s.get("name") for s in workbook.find("m:sheets", NS)]
        sheet_no = names.index(sheet) + 1
        root = ET.fromstring(z.read(f"xl/worksheets/sheet{sheet_no}.xml"))
    rows = []
    for r in root.find("m:sheetData", NS):
        vals = {}
        for c in r.findall("m:c", NS):
            v = c.find("m:v", NS)
            col = re.sub(r"\d", "", c.get("r"))
            vals[col] = shared[int(v.text)] if (c.get("t") == "s" and v is not None) else (v.text if v is not None else "")
        if vals.get("B"):
            rows.append((int(r.get("r")), vals["B"].strip(), (vals.get("D") or "").strip()))
    return rows


def read_pdf_pages(path):
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    from pypdf import PdfReader

    return {i + 1: re.sub(r"\s+", "", p.extract_text() or "") for i, p in enumerate(PdfReader(str(path)).pages)}


def _point(key, pattern, level="N3"):
    point, _ = GrammarPoint.objects.get_or_create(level=level, key=key, defaults={"pattern": pattern})
    return point


@transaction.atomic
def import_lists(base=None, level="N3"):
    """Create/refresh source entries and listed grammar points of one level. Never touches review progress."""
    base = Path(base) if base else source_dir(level)
    aliases = ALIASES if level == "N3" else {}
    report = {"xlsx_rows": 0, "pdf_rows": 0, "pdf_unverified": [], "missing_files": [], "points_before": 0,
              "level": level}
    report["points_before"] = GrammarPoint.objects.filter(level=level).count()
    cache = {"xlsx": [], "pdf": []}

    xlsx = base / XLSX_NAME
    if xlsx.is_file():
        for row, pattern, meaning in read_xlsx(xlsx, level):
            keys = aliases.get(normalise(pattern), [normalise(pattern)])
            entry, _ = GrammarSourceEntry.objects.update_or_create(
                source="jlptsensei_xlsx", location=f"{XLSX_NAME} › {level} › row {row}",
                defaults={"raw_pattern": pattern, "raw_meaning": meaning})
            entry.points.set([_point(k, pattern if len(keys) == 1 else k, level) for k in keys])
            report["xlsx_rows"] += 1
            cache["xlsx"].append({"row": row, "pattern": pattern, "meaning": meaning, "keys": keys})
    else:
        report["missing_files"].append(str(xlsx))

    pdf = base / PDF_NAME
    if level != "N3":
        pass
    elif pdf.is_file():
        pages = read_pdf_pages(pdf)
        for page, label, key, needle in PDF_ENTRIES:
            if re.sub(r"\s+", "", needle) not in pages.get(page, ""):
                report["pdf_unverified"].append(f"p.{page} {label}")
                continue
            entry, _ = GrammarSourceEntry.objects.update_or_create(
                source="passjapanesetest_pdf", location=f"{PDF_NAME} p.{page} › {label}",
                defaults={"raw_pattern": label, "raw_meaning": ""})
            entry.points.set([_point(key, key)])
            report["pdf_rows"] += 1
            cache["pdf"].append({"page": page, "label": label, "key": key})
    else:
        report["missing_files"].append(str(pdf))

    report["points_after"] = GrammarPoint.objects.filter(level=level).count()
    report["listed_points"] = GrammarPoint.objects.filter(level=level, source_entries__isnull=False).distinct().count()
    out = Path(settings.DATA_DIR) / "cache" / ("grammar_syllabus.json" if level == "N3" else
                                               f"grammar_syllabus_{level.lower()}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"note": "Derived from supplied lists; private; not in Git.", **cache},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    return report
