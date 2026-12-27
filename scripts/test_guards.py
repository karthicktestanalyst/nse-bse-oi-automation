import unittest
from datetime import date, datetime
from unittest.mock import patch
import daily, market_cash, reserve

DAY = date(2026, 12, 24)

class Checks(unittest.TestCase):
    def test_skip(self):
        for now in [datetime(2026,12,27,19), datetime(2026,12,24,17,59)]:
            with patch.object(daily.dt, 'datetime') as clock, patch.object(daily.oi,'download_nse_csv') as get:
                clock.now.return_value = now
                daily.main()
                get.assert_not_called()

    def test_stale_or_missing(self):
        for path in (None, 'stale'):
            with patch.object(daily.dt,'datetime') as clock, patch.object(daily.oi,'download_nse_csv',return_value=path), patch.object(daily.oi,'parse_nse_oi_csv',return_value={'report_date':date(2026,12,23)}), patch.object(daily.subprocess,'run') as run:
                clock.now.return_value=datetime(2026,12,24,19)
                daily.main()
                run.assert_not_called()

    def test_duplicate(self):
        day = DAY.isoformat()
        self.assertTrue(reserve.reserve(day, [], DAY))
        self.assertFalse(reserve.reserve(day, [{'name':'oi-delivery-'+day}], DAY))
        with self.assertRaises(ValueError):
            reserve.reserve('2026-12-23', [], DAY)

    def test_cash(self):
        rows = [dict(category=name,date='24-Dec-2026',buyValue='2',sellValue='1',netValue='1')
                for name in ('FII/FPI','DII')]
        self.assertEqual(market_cash.parse(rows, DAY)['fii_cash_net'],1)
        for change in [dict(date='23-Dec-2026'),dict(netValue='9'),dict(category='DII')]:
            with self.assertRaises(ValueError):
                market_cash.parse([dict(rows[0],**change),rows[1]],DAY)

if __name__ == '__main__':
    unittest.main()
