import unittest
import tempfile
import json
import subprocess
import sys
from pathlib import Path
import logbook

ROOT = Path(__file__).resolve().parents[1]

class LogbookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, text, **kwargs):
        file = self.root/"log.csv"
        file.write_text(text, encoding="utf-8")
        return logbook.load_csv(file, **kwargs)

    def test_summary(self):
        t,s=self.load("time_s,rpm,x\n0,1,\n1,3,\n2,5,\n8,7,\n")
        data=logbook.analyze(t,s)
        self.assertEqual(data["gap_count"],1)
        self.assertEqual(data["gaps"][0]["duration_s"],6)
        self.assertEqual(data["metrics"]["rpm"]["mean"],4)
        self.assertEqual(data["metrics"]["x"]["missing_samples"],4)
        self.assertIsNone(data["metrics"]["x"]["minimum"])

    def test_decimal_comma_and_bom(self):
        t,s=self.load("\ufefft;v\n0;13,8\n1;14,1\n", time_column="t", delimiter=";")
        self.assertEqual(s["v"], [13.8,14.1])

    def test_malformed(self):
        for text in ("time_s,x\n0,1\n0,2\n","time_s,x\n0,nan\n","time_s,x\n0,1,2\n",
                     "time_s,x,x\n0,1,2\n","time_s,x\n","time_s,x\n-1,0\n",
                     "time_s,x\n1,inf\n","wrong,x\n0,1\n","time_s,x\n0,oops\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.load(text)

    def test_one_sample(self):
        t,s=self.load("time_s,x\n0,42\n")
        report=logbook.analyze(t,s)
        self.assertEqual(report["duration_s"],0)
        self.assertIsNone(report["median_interval_s"])
        self.assertIn("<svg", logbook.render_html(t,s,report))

    def test_custom_gap(self):
        t,s=self.load("time_s,x\n0,3\n2,5\n")
        self.assertEqual(logbook.analyze(t,s,1)["gap_count"],1)
        with self.assertRaises(ValueError): logbook.analyze(t,s,0)

    def test_html_escapes_sensor_header(self):
        t,s=self.load("time_s,<script>alert(1)</script>\n0,1\n1,2\n")
        h=logbook.render_html(t,s,logbook.analyze(t,s))
        self.assertIn("&lt;script&gt;",h)
        self.assertNotIn("<script>",h)

    def test_extreme_finite_numbers(self):
        t,s=self.load("time_s,x\n0,-1e308\n1,1e308\n")
        d=logbook.analyze(t,s)
        self.assertEqual(d["metrics"]["x"]["mean"],0)
        self.assertEqual(d["metrics"]["x"]["population_stdev"],1e308)
        json.dumps(d,allow_nan=False)

    def test_cli_and_no_overwrite(self):
        command=[sys.executable,str(ROOT/"logbook.py"),str(ROOT/"examples/synthetic_drive.csv"),"--out",str(self.root/"out")]
        r=subprocess.run(command,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        report=json.loads((self.root/"out/summary.json").read_text())
        self.assertEqual(report["samples"],13)
        self.assertEqual(report["gap_count"],1)
        self.assertEqual(report["metrics"]["battery_v"]["missing_samples"],1)
        self.assertIn("Diagnostic log report",(self.root/"out/report.html").read_text())
        r=subprocess.run(command,capture_output=True,text=True)
        self.assertEqual(r.returncode,1)

if __name__=="__main__": unittest.main()
