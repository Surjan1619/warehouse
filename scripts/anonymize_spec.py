"""
Make a copy of a supplier's specification that is safe to keep in git, for tests.

    python scripts/anonymize_spec.py IN.xlsm OUT.xlsm [--number 999E/1]

Kept: the table header and the item rows (codes, articles, names, colours,
lengths, units, quantities, countries) and the date of the specification.
Replaced or removed:
- every other text (companies, addresses, bank details, phones, people, terms)
  becomes a neutral placeholder; the supplier and the buyer get test names;
- the number of the specification becomes --number;
- prices, sums and VAT become 0;
- macros, printer settings and document properties (author, company) are dropped.

Real supplier documents must not be committed: they hold bank details and prices.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.repo.spec_parser import _SPEC_RE, _column_index, _key, _row_number  # noqa: E402

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SUPPLIER = 'ООО "Тестовый поставщик"'
BUYER = 'ООО "Тестовый покупатель"'
PLACEHOLDER = "—"
# Columns whose numbers are money ("ст-ть" is how "стоимость" is often shortened)
MONEY_TITLES = ("цена", "стоим", "стть", "сумма", "ндс", "руб", "eur", "евро", "usd")
# calcChain lists formulas, and the money formulas are removed: Excel rebuilds it
DROPPED = ("xl/vbaProject.bin", "xl/printerSettings/", "xl/calcChain.xml")
CELL = re.compile(r'<c r="([A-Z]+\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)

CORE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Test specification</dc:title></cp:coreProperties>'
)
APP = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"/>'
)


def _strings(data: bytes) -> list[str]:
    root = ElementTree.fromstring(data)
    return ["".join(t.text or "" for t in si.iter(f"{NS}t")) for si in root.iter(f"{NS}si")]


def anonymize(data: bytes, number: str) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(data))
    strings = _strings(source.read("xl/sharedStrings.xml"))
    sheet = source.read("xl/worksheets/sheet1.xml").decode("utf-8")

    # Which string each cell shows, and where the table is
    shown: dict[str, int] = {}
    for ref, attrs, inner in CELL.findall(sheet):
        value = re.search(r"<v>([^<]*)</v>", inner or "")
        if 't="s"' in attrs and value:
            shown[ref] = int(value.group(1))
    header = next(_row_number(ref) for ref, i in shown.items() if _key(strings[i]) == "наименование")
    total = min((_row_number(ref) for ref, i in shown.items() if _key(strings[i]).startswith("итого")), default=10**9)
    titled = {_column_index(ref): _key(strings[i]) for ref, i in shown.items() if _row_number(ref) == header}
    money_columns = {column for column, title in titled.items() if any(t in title for t in MONEY_TITLES)}

    # Strings of the table stay; everything else is replaced
    keep = {i for ref, i in shown.items() if header <= _row_number(ref) < total}
    position = {(_row_number(ref), _column_index(ref)): i for ref, i in shown.items()}
    new: dict[int, str] = {}
    for ref, i in shown.items():
        if i in keep:
            continue
        text = strings[i]
        above = position.get((_row_number(ref) - 1, _column_index(ref)))
        above_key = _key(strings[above]) if above is not None else ""
        spec = _SPEC_RE.search(text)
        if spec:
            new[i] = f"Спецификация № {number} от {int(spec.group(2)):02d}.{int(spec.group(3)):02d}.{spec.group(4)}г."
        elif (text.strip().endswith(":") and len(text) < 60) or _key(text) == "итого":
            new[i] = text  # a label such as "Поставщик-продавец (Грузоотправитель):"
        elif above_key.startswith("поставщик"):
            new[i] = SUPPLIER
        elif above_key.startswith("покупатель"):
            new[i] = BUYER
        else:
            new[i] = PLACEHOLDER
    strings = [new.get(i, s) for i, s in enumerate(strings)]

    def zero(match: re.Match) -> str:
        """Prices and sums in the item rows and the total row become 0."""
        ref, attrs, inner = match.groups()
        column = _column_index(ref)
        # A number in a column without a title of the table may be anything: it goes too
        if (column in money_columns or column not in titled) and _row_number(ref) > header and inner \
                and 't="' not in attrs:
            inner = re.sub(r"<f>.*?</f>", "", inner, flags=re.S)
            inner = re.sub(r"<v>[^<]*</v>", "<v>0</v>", inner)
            return f'<c r="{ref}"{attrs}>{inner}</c>'
        return match.group(0)

    sheet = CELL.sub(zero, sheet)
    sheet = re.sub(r'(<pageSetup[^>]*?) r:id="[^"]*"', r"\1", sheet)  # printer settings are dropped

    sst = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" '
        f'uniqueCount="{len(strings)}">'
        + "".join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in strings)
        + "</sst>"
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            if name.startswith(DROPPED):
                continue
            body = source.read(name)
            if name == "xl/sharedStrings.xml":
                body = sst.encode("utf-8")
            elif name == "xl/worksheets/sheet1.xml":
                body = sheet.encode("utf-8")
            elif name == "docProps/core.xml":
                body = CORE.encode("utf-8")
            elif name == "docProps/app.xml":
                body = APP.encode("utf-8")
            elif name == "xl/worksheets/_rels/sheet1.xml.rels":
                body = re.sub(rb"<Relationship [^>]*printerSettings[^>]*/>", b"", body)
            elif name == "xl/_rels/workbook.xml.rels":
                body = re.sub(rb"<Relationship [^>]*(vbaProject|calcChain)[^>]*/>", b"", body)
            elif name == "[Content_Types].xml":
                body = re.sub(rb'<Override PartName="/xl/(vbaProject.bin|calcChain.xml)"[^>]*/>', b"", body)
            target.writestr(name, body)
    return out.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy of a supplier specification without confidential data")
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--number", default="999E/1", help="number of the specification in the copy")
    args = parser.parse_args()
    args.target.write_bytes(anonymize(args.source.read_bytes(), args.number))
    print(f"Written {args.target}")


if __name__ == "__main__":
    main()
