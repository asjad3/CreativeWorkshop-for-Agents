import csv
import json
import os
import sys
import tempfile
import unittest
import zipfile

import openpyxl
import openpyxl.chart

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import adapter  # noqa: E402


class TestMarkitdownAdapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.xlsx = os.path.join(self.tmp.name, "data.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Items"
        ws.append(["Name", "Cost"])
        ws.append(["Banner", 25])
        ws.append(["Icon", 5])
        wb.create_sheet("Other").append(["Private"])
        wb.create_sheet("Other ").append(["Public"])
        wb.save(self.xlsx)

        self.html = os.path.join(self.tmp.name, "page.html")
        with open(self.html, "w", encoding="utf-8") as f:
            f.write("<html><body><h1>Hello</h1><p>World</p></body></html>")

    def tearDown(self):
        self.tmp.cleanup()

    def convert(self, path, to, sheet=""):
        return adapter.invoke({
            "capability": "document.convert.office-format@1",
            "inputs": {"document": {"path": path}},
            "settings": {"to": to, "sheet": sheet},
            "output_dir": self.tmp.name,
        })["outputs"]["document"]["path"]

    def test_exports_only_the_selected_sheet(self):
        for sheet, included, excluded in [("", "Banner", "Private"), ("Other", "Private", "Banner"),
                                          ("Other ", "Public", "Private")]:
            with open(self.convert(self.xlsx, "md", sheet), encoding="utf-8") as f:
                text = f.read()
            self.assertIn(included, text)
            self.assertNotIn(excluded, text)
        with self.assertRaisesRegex(KeyError, "Missing"):
            self.convert(self.xlsx, "csv", "Missing")
        self.assertIn("Private", adapter._extract_markdown(self.xlsx))

    def test_reads_cells_outside_a_stale_sheet_size(self):
        path = os.path.join(self.tmp.name, "stale.xlsx")
        with zipfile.ZipFile(self.xlsx) as source, zipfile.ZipFile(path, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name.endswith("sheet1.xml"):
                    data = data.replace(b'<dimension ref="A1:B3"', b'<dimension ref="A1"')
                target.writestr(name, data)
        _, rows = adapter._load_tabular(path)
        self.assertEqual(rows, [["Name", "Cost"], ["Banner", 25], ["Icon", 5]])
        self.assertIn("| Banner | 25 |", adapter._extract_markdown(path))

    def test_tabular_conversion_does_not_change_or_drop_cells(self):
        path = os.path.join(self.tmp.name, "table.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a,a\n=1+2,3\n")
        _, rows = adapter._load_tabular(self.convert(path, "xlsx"))
        self.assertEqual(rows[1], ["=1+2", "3"])
        with self.assertRaisesRegex(ValueError, "column"):
            self.convert(path, "json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a,b\n1,2,3\n")
        with self.assertRaisesRegex(ValueError, "column"):
            self.convert(path, "json")

    def test_header_only_table_exports_no_json_rows(self):
        path = os.path.join(self.tmp.name, "header.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a,b\n")
        with open(self.convert(path, "json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["rows"], [])

    def test_xlsx_rejects_oversized_cells_without_truncating_literals(self):
        path = os.path.join(self.tmp.name, "long.csv")
        literal = "=" + "x" * 32766
        with open(path, "w", encoding="utf-8") as f:
            f.write("id,text\n1," + literal + "x")
        with self.assertRaisesRegex(ValueError, "B2"):
            self.convert(path, "xlsx")
        with open(path, "w", encoding="utf-8") as f:
            f.write("id,text\n1," + literal)
        _, rows = adapter._load_tabular(self.convert(path, "xlsx"))
        self.assertEqual(rows[1][1], literal)

    def test_extract_markdown_and_office_conversions(self):
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)

        r_md = adapter.invoke({
            "capability": "document.extract.markdown@1",
            "inputs": {"document": {"path": self.html, "format": "html"}},
            "settings": {},
            "output_dir": out_dir,
        })
        with open(r_md["outputs"]["document"]["path"], encoding="utf-8") as f:
            md_text = f.read()
        self.assertIn("Hello", md_text)

        r_csv = adapter.invoke({
            "capability": "document.convert.office-format@1",
            "inputs": {"document": {"path": self.xlsx, "format": "xlsx"}},
            "settings": {"to": "csv"},
            "output_dir": out_dir,
        })
        csv_path = r_csv["outputs"]["document"]["path"]
        with open(csv_path, encoding="utf-8") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["Name", "Cost"])
        self.assertEqual(rows[1][0], "Banner")

        r_xlsx = adapter.invoke({
            "capability": "document.convert.office-format@1",
            "inputs": {"document": {"path": csv_path, "format": "csv"}},
            "settings": {"to": "xlsx"},
            "output_dir": out_dir,
        })
        self.assertTrue(os.path.isfile(r_xlsx["outputs"]["document"]["path"]))

        r_json = adapter.invoke({
            "capability": "document.convert.office-format@1",
            "inputs": {"document": {"path": self.xlsx, "format": "xlsx"}},
            "settings": {"to": "json"},
            "output_dir": out_dir,
        })
        with open(r_json["outputs"]["document"]["path"], encoding="utf-8") as f:
            parsed = json.load(f)
        self.assertEqual(len(parsed["rows"]), 2)

    def test_skips_chart_sheets(self):
        path = os.path.join(self.tmp.name, "chart.xlsx")
        wb = openpyxl.load_workbook(self.xlsx)
        chart = openpyxl.chart.BarChart()
        chart.add_data(openpyxl.chart.Reference(wb["Items"], min_col=2, min_row=2, max_row=3))
        wb.create_chartsheet("Chart", 0).add_chart(chart)
        wb.save(path)
        self.assertIn("Banner", adapter._extract_markdown(path))
        with open(self.convert(path, "csv"), encoding="utf-8") as f:
            self.assertIn("Banner", f.read())
        with self.assertRaisesRegex(ValueError, "chart sheet"):
            self.convert(path, "csv", "Chart")

    def test_names_the_encoding_of_a_csv_that_is_not_utf8(self):
        path = os.path.join(self.tmp.name, "latin.csv")
        with open(path, "wb") as f:
            f.write("name\nJos\u00e9\n".encode("cp1252"))
        with self.assertRaisesRegex(ValueError, "not UTF-8"):
            self.convert(path, "json")

    def test_reads_utf16_html_without_a_byte_order_mark(self):
        path = os.path.join(self.tmp.name, "wide.html")
        with open(path, "wb") as f:
            f.write("<html><body><h1>Hello</h1></body></html>".encode("utf-16-le"))
        with open(self.convert(path, "md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "# Hello\n")


if __name__ == "__main__":
    unittest.main()
