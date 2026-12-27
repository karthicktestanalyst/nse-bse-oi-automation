import datetime
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import publication as p
import daily

DAY = datetime.date(2026, 12, 24)

class Publication(unittest.TestCase):
    def test_calendar(self):
        for date, file in [('2026-12-24','24-Dec-2026'), ('2027-01-02','02-Jan-2027'),
                           ('2028-02-29','29-Feb-2028'), ('2027-09-09','09-Sep-2027')]:
            self.assertEqual(p.filename(datetime.date.fromisoformat(date)), f'fii_stats_{file}.xls')

    def test_contents(self):
        rows = [['FII DERIVATIVES STATISTICS FOR 24-Dec-2026']] + [[k,*range(6)] for k in p.REQUIRED]
        p.check_rows(rows, DAY)
        for bad in (rows[:-1], rows + [rows[1]], rows[:-1]+[rows[-1][:4]],
                    rows[:-1]+[rows[-1][:6]+['NaN']], [['23-Dec-2026']]+rows[1:]):
            with self.assertRaises(ValueError):
                p.check_rows(bad, DAY)

    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / p.filename(DAY)
            for data in (b'<html>not published</html>', b'x'*1024):
                file.write_bytes(data)
                with self.assertRaises(ValueError):
                    p.check_file(file, DAY)

    def test_missing_book(self):
        when = datetime.datetime(2026,12,24,19,45)
        with patch.object(daily.dt,'datetime') as clock, patch.object(daily.oi,'download_nse_csv',return_value='ok'), patch.object(daily.oi,'parse_nse_oi_csv',return_value={'report_date':DAY}), patch.object(p,'fetch',return_value=None), patch.object(daily.subprocess,'run') as run:
            clock.now.return_value = when
            daily.main()
            run.assert_not_called()
