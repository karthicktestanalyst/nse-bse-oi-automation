"""Validate both provisional NSE cash rows before scoring."""
import json
import urllib.request
from decimal import Decimal
from datetime import datetime


def parse(rows, day):
    result = {}
    names = {"DII": "dii", "FII/FPI": "fii"}
    for row in rows:
        prefix = names.get(row["category"].strip().upper())
        if not prefix or datetime.strptime(row["date"], "%d-%b-%Y").date() != day:
            continue
        if prefix + "_cash_net" in result:
            raise ValueError("Duplicate cash row")
        buy, sell, net = [Decimal(str(row[k]).replace(",", ""))
                          for k in ("buyValue", "sellValue", "netValue")]
        if (not all(x.is_finite() for x in (buy, sell, net)) or min(buy, sell) < 0
                or abs(buy - sell - net) > Decimal("0.01")):
            raise ValueError("Cash flows did not reconcile")
        for key, value in zip(("buy", "sell", "net"), (buy, sell, net)):
            result[f"{prefix}_cash_{key}"] = float(value)
    if len(result) != 6:
        raise ValueError("No complete cash figures for this session")
    return result


def fetch(day):
    req = urllib.request.Request("https://www.nseindia.com/api/fiidiiTradeReact",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return parse(json.load(response), day)
