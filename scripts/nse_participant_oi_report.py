#!/usr/bin/env python3
"""Fetch, parse, validate, reconcile, and analyze NSE F&O Participant-wise Open Interest
CSVs (latest vs. prior completed trading session), compute the Calculation-Based Summary
(directional scorecard, FII+Pro swing, Index OI PCR, flow classifications), print the
bilingual English + Tamil report, and automatically send BOTH the full report and the
calculation-based summary to Telegram.
"""

import argparse
import calendar
import csv
import datetime
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import option3_analytics as opt3

try:
    import winreg
except ImportError:
    winreg = None

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

NSE_ARCHIVE_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{ddmmyyyy}.csv"

SEGMENTS = [
    ("Index Futures", "Idx Fut", "Future Index Long", "Future Index Short"),
    ("Stock Futures", "Stk Fut", "Future Stock Long", "Future Stock Short"),
    ("Index Calls", "Idx Call", "Option Index Call Long", "Option Index Call Short"),
    ("Index Puts", "Idx Put", "Option Index Put Long", "Option Index Put Short"),
    ("Stock Calls", "Stk Call", "Option Stock Call Long", "Option Stock Call Short"),
    ("Stock Puts", "Stk Put", "Option Stock Put Long", "Option Stock Put Short"),
]

PARTICIPANTS = ["FII", "DII", "Pro", "Client"]
PART_SHORT = {"FII": "FII", "DII": "DII", "Pro": "Pro", "Client": "Clnt"}

FLOW_SHORT = {
    "Long Build + Short Covering": "LongBld+ShrtCov",
    "Long Unwind + Short Build": "LongUnw+ShrtBld",
    "Fresh Long Build (Net)": "FreshLong(Net)",
    "Fresh Short Build (Net)": "FreshShrt(Net)",
    "Short Covering (Net)": "Short Cov (Net)",
    "Long Unwind (Net)": "Long Unw (Net)",
    "Long Build": "Long Build",
    "Long Unwind": "Long Unwind",
    "Short Build": "Short Build",
    "Short Covering": "Short Covering",
    "Balanced Build": "Balanced Build",
    "Balanced Unwind": "Balanced Unwind",
    "Unchanged": "Unchanged",
}

FLOW_TA = {
    "Long Build + Short Covering": "Long உருவாக்கம் + Short மூடல்",
    "Long Unwind + Short Build": "Long வெளியேற்றம் + Short உருவாக்கம்",
    "Fresh Long Build (Net)": "புதிய Long உருவாக்கம் (நிகரம்)",
    "Fresh Short Build (Net)": "புதிய Short உருவாக்கம் (நிகரம்)",
    "Short Covering (Net)": "Short மூடல் (நிகரம்)",
    "Long Unwind (Net)": "Long வெளியேற்றம் (நிகரம்)",
    "Long Build": "Long உருவாக்கம்",
    "Long Unwind": "Long வெளியேற்றம்",
    "Short Build": "Short உருவாக்கம்",
    "Short Covering": "Short மூடல்",
    "Balanced Build": "சமநிலை உருவாக்கம்",
    "Balanced Unwind": "சமநிலை வெளியேற்றம்",
    "Unchanged": "மாற்றமில்லை",
}

FLOW_ML = {
    "Long Build + Short Covering": "Long ബിൽഡ് + Short കവറിംഗ്",
    "Long Unwind + Short Build": "Long അൺവൈൻഡ് + Short ബിൽഡ്",
    "Fresh Long Build (Net)": "പുതിയ Long ബിൽഡ് (നെറ്റ്)",
    "Fresh Short Build (Net)": "പുതിയ Short ബിൽഡ് (നെറ്റ്)",
    "Short Covering (Net)": "Short കവറിംഗ് (നെറ്റ്)",
    "Long Unwind (Net)": "Long അൺവൈൻഡ് (നെറ്റ്)",
    "Long Build": "Long ബിൽഡ്",
    "Long Unwind": "Long അൺവൈൻഡ്",
    "Short Build": "Short ബിൽഡ്",
    "Short Covering": "Short കവറിംഗ്",
    "Balanced Build": "സന്തുലിത ബിൽഡ്",
    "Balanced Unwind": "സന്തുലിത അൺവൈൻഡ്",
    "Unchanged": "മാറ്റമില്ല",
}


# ---------------------------------------------------------------------------
# Fetch helpers
# ---------------------------------------------------------------------------
def download_nse_csv(dt: datetime.date, out_dir: Path):
    ddmmyyyy = dt.strftime("%d%m%Y")
    url = NSE_ARCHIVE_URL.format(ddmmyyyy=ddmmyyyy)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/csv,*/*",
            "Referer": "https://www.nseindia.com/all-reports-derivatives",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
        text = raw.decode("utf-8-sig", errors="replace")
        if "Participant wise Open Interest" not in text or "Client Type" not in text:
            return None
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"fao_participant_oi_{ddmmyyyy}.csv"
        out_path.write_bytes(raw)
        return out_path
    except Exception:
        return None


def auto_fetch_latest_two(out_dir: Path, start_date: datetime.date = None, max_lookback: int = 12, allow_today: bool = False):
    ref = start_date or opt3.latest_allowed_date(allow_today=allow_today)
    found = []
    for delta in range(max_lookback):
        d = ref - datetime.timedelta(days=delta)
        # Special sessions can be the target date or the previous session.
        path = download_nse_csv(d, out_dir)
        if path is not None:
            found.append(path)
            if len(found) == 2:
                return found[0], found[1]
    raise RuntimeError(
        f"Could not fetch 2 NSE Participant-wise OI CSVs within {max_lookback} days of {ref.isoformat()}."
    )


# ---------------------------------------------------------------------------
# Parsing, validation & reconciliation
# ---------------------------------------------------------------------------
def parse_nse_oi_csv(path: Path):
    raw_lines = path.read_text(encoding="utf-8-sig").splitlines()
    if not raw_lines:
        raise ValueError(f"Empty CSV: {path}")

    banner_raw = raw_lines[0].rstrip(",").strip()
    date_match = re.search(r"as on ([A-Za-z]{3}\s+\d{1,2},\s+\d{4})", banner_raw)
    if not date_match:
        raise ValueError(f"Could not parse report date from banner: {banner_raw!r}")
    report_date_str = " ".join(date_match.group(1).split())
    report_date = datetime.datetime.strptime(report_date_str, "%b %d, %Y").date()

    # Check filename date consistency if present
    fn_match = re.search(r"(\d{8})", path.name)
    if fn_match:
        fn_date = datetime.datetime.strptime(fn_match.group(1), "%d%m%Y").date()
        if fn_date != report_date:
            raise ValueError(
                f"Filename date {fn_date} does not match internal report date {report_date} in {path.name}"
            )

    header_idx = None
    for i, line in enumerate(raw_lines):
        if line.strip().startswith("Client Type"):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError(f"Header row ('Client Type') not found in {path}")

    cleaned_rows = []
    for line in raw_lines[header_idx:]:
        if not line.strip():
            continue
        row = [c.strip() for c in next(csv.reader([line]))]
        cleaned_rows.append(row)

    headers = [h.strip() for h in cleaned_rows[0]]
    while headers and headers[-1] == "":
        headers.pop()

    data = {}
    for row in cleaned_rows[1:]:
        row = row[: len(headers)]
        ctype = row[0]
        rec = {}
        for h, val in zip(headers[1:], row[1:]):
            rec[h] = int(val.replace(",", ""))
        data[ctype] = rec

    for req_key in PARTICIPANTS + ["TOTAL"]:
        if req_key not in data:
            raise ValueError(f"Missing participant row {req_key!r} in {path}")
        if len(data[req_key]) != 14 or any(x < 0 for x in data[req_key].values()):
            raise ValueError("Incomplete or invalid participant OI values")

    return {
        "path": str(path),
        "filename": path.name,
        "banner": banner_raw,
        "report_date_str": report_date_str,
        "report_date": report_date,
        "data": data,
    }


def reconcile_dataset(parsed):
    d = parsed["data"]
    col_flags = []
    row_flags = []

    for seg_name, _short, l_col, s_col in SEGMENTS:
        sum_l = sum(d[p][l_col] for p in PARTICIPANTS)
        sum_s = sum(d[p][s_col] for p in PARTICIPANTS)
        tot_l = d["TOTAL"][l_col]
        tot_s = d["TOTAL"][s_col]
        net_sum = sum(d[p][l_col] - d[p][s_col] for p in PARTICIPANTS)
        if sum_l != tot_l or sum_s != tot_s or tot_l != tot_s or net_sum != 0:
            col_flags.append(
                {
                    "segment": seg_name,
                    "sum_l": sum_l,
                    "tot_l": tot_l,
                    "diff_l": sum_l - tot_l,
                    "sum_s": sum_s,
                    "tot_s": tot_s,
                    "diff_s": sum_s - tot_s,
                    "net_sum": net_sum,
                }
            )

    for p in PARTICIPANTS + ["TOTAL"]:
        calc_l = sum(d[p][l_col] for _, _, l_col, _ in SEGMENTS)
        calc_s = sum(d[p][s_col] for _, _, _, s_col in SEGMENTS)
        rep_l = d[p]["Total Long Contracts"]
        rep_s = d[p]["Total Short Contracts"]
        if calc_l != rep_l or calc_s != rep_s:
            row_flags.append(
                {
                    "participant": p,
                    "calc_l": calc_l,
                    "rep_l": rep_l,
                    "diff_l": calc_l - rep_l,
                    "calc_s": calc_s,
                    "rep_s": rep_s,
                    "diff_s": calc_s - rep_s,
                }
            )

    sum_tot_l = sum(d[p]["Total Long Contracts"] for p in PARTICIPANTS)
    sum_tot_s = sum(d[p]["Total Short Contracts"] for p in PARTICIPANTS)
    grand_diff_l = sum_tot_l - d["TOTAL"]["Total Long Contracts"]
    grand_diff_s = sum_tot_s - d["TOTAL"]["Total Short Contracts"]

    return {
        "col_flags": col_flags,
        "row_flags": row_flags,
        "grand_diff_l": grand_diff_l,
        "grand_diff_s": grand_diff_s,
        "clean": (not col_flags and not row_flags and grand_diff_l == 0 and grand_diff_s == 0),
    }


def classify_flow(d_long: int, d_short: int):
    if d_long > 0 and d_short < 0:
        return "Long Build + Short Covering"
    if d_long < 0 and d_short > 0:
        return "Long Unwind + Short Build"
    if d_long > 0 and d_short > 0:
        if d_long > d_short:
            return "Fresh Long Build (Net)"
        if d_short > d_long:
            return "Fresh Short Build (Net)"
        return "Balanced Build"
    if d_long < 0 and d_short < 0:
        if abs(d_short) > abs(d_long):
            return "Short Covering (Net)"
        if abs(d_long) > abs(d_short):
            return "Long Unwind (Net)"
        return "Balanced Unwind"
    if d_long > 0 and d_short == 0:
        return "Long Build"
    if d_long < 0 and d_short == 0:
        return "Long Unwind"
    if d_long == 0 and d_short > 0:
        return "Short Build"
    if d_long == 0 and d_short < 0:
        return "Short Covering"
    return "Unchanged"


def last_weekday_of_month(year: int, month: int, weekday: int) -> datetime.date:
    last_day = calendar.monthrange(year, month)[1]
    d = datetime.date(year, month, last_day)
    while d.weekday() != weekday:
        d -= datetime.timedelta(days=1)
    return d


def expiry_classification(d: datetime.date):
    """Classify NSE/BSE expiry cadence (EN, TA, ML, is_nse_expiry):
    - Tuesdays: Nifty weekly expiry; last Tuesday of month = Monthly Nifty, Bank Nifty & Stock F&O expiry
    - Thursdays: BSE Sensex weekly expiry
    """
    last_tue = last_weekday_of_month(d.year, d.month, 1)  # 1 = Tuesday
    if d == last_tue:
        return (
            "Monthly Expiry (Nifty, Bank Nifty & Stock F&O — NSE)",
            "மாதாந்திர காலாவதி (Nifty, Bank Nifty & பங்கு F&O — NSE)",
            "പ്രതിമാസ എക്സ്പയറി (Nifty, Bank Nifty & സ്റ്റോക്ക് F&O — NSE)",
            True,
        )
    if d.weekday() == 1:
        return (
            "Nifty Weekly Expiry (Tuesday — NSE)",
            "Nifty வாராந்திர காலாவதி (செவ்வாய் — NSE)",
            "Nifty പ്രതിവാര എക്സ്പയറി (ചൊവ്വ — NSE)",
            True,
        )
    if d.weekday() == 3:
        return (
            "BSE Sensex Weekly Expiry (Thursday; Non-Expiry on NSE)",
            "BSE Sensex வாராந்திர காலாவதி (வியாழன்; NSE-க்கு காலாவதி அல்ல)",
            "BSE Sensex പ്രതിവാര എക്സ്പയറി (വ്യാഴം; NSE എക്സ്പയറി അല്ല)",
            False,
        )
    return (
        "Non-Expiry Session (NSE & BSE)",
        "காலாவதி அல்லாத அமர்வு (NSE & BSE)",
        "എക്സ്പയറി ഇല്ലാത്ത സെഷൻ (NSE & BSE)",
        False,
    )


def next_expiry_dates(d: datetime.date):
    def next_wd(start: datetime.date, wd: int):
        diff = (wd - start.weekday()) % 7
        if diff == 0:
            diff = 7
        return start + datetime.timedelta(days=diff)

    next_nifty_wk = next_wd(d, 1)  # Tuesday
    next_sensex_wk = next_wd(d, 3)  # Thursday
    monthly = last_weekday_of_month(d.year, d.month, 1)
    if monthly <= d:
        ny = d.year + (1 if d.month == 12 else 0)
        nm = 1 if d.month == 12 else d.month + 1
        monthly = last_weekday_of_month(ny, nm, 1)
    return next_nifty_wk, next_sensex_wk, monthly


# ---------------------------------------------------------------------------
# Core analytics engine
# ---------------------------------------------------------------------------
def compute_analytics(curr, prev):
    cd, pd = curr["data"], prev["data"]
    rec_curr = reconcile_dataset(curr)
    rec_prev = reconcile_dataset(prev)

    segments_out = {}
    for seg_name, short_name, l_col, s_col in SEGMENTS:
        tot_curr = cd["TOTAL"][l_col]
        tot_prev = pd["TOTAL"][l_col]
        tot_chg = tot_curr - tot_prev
        tot_pct = (tot_chg / tot_prev * 100.0) if tot_prev else 0.0
        rows = {}
        for p in PARTICIPANTS:
            cl, cs = cd[p][l_col], cd[p][s_col]
            pl, ps = pd[p][l_col], pd[p][s_col]
            cn, pn = cl - cs, pl - ps
            dl, ds, dn = cl - pl, cs - ps, cn - pn
            lp = (cl / (cl + cs) * 100.0) if (cl + cs) else 0.0
            plp = (pl / (pl + ps) * 100.0) if (pl + ps) else 0.0
            ls = (cl / cs) if cs else 0.0
            rows[p] = {
                "long": cl,
                "short": cs,
                "net": cn,
                "prev_net": pn,
                "d_long": dl,
                "d_short": ds,
                "d_net": dn,
                "long_pct": lp,
                "prev_long_pct": plp,
                "ls_ratio": ls,
                "flow": classify_flow(dl, ds),
            }
        segments_out[seg_name] = {
            "short_name": short_name,
            "tot_oi": tot_curr,
            "prev_tot_oi": tot_prev,
            "tot_chg": tot_chg,
            "tot_pct": tot_pct,
            "rows": rows,
            "d_net_sum": sum(rows[p]["d_net"] for p in PARTICIPANTS),
        }

    # Directional scorecard per participant
    scorecard = {}
    for p in PARTICIPANTS:
        if_r = segments_out["Index Futures"]["rows"][p]
        sf_r = segments_out["Stock Futures"]["rows"][p]
        ic_r = segments_out["Index Calls"]["rows"][p]
        ip_r = segments_out["Index Puts"]["rows"][p]
        sc_r = segments_out["Stock Calls"]["rows"][p]
        sp_r = segments_out["Stock Puts"]["rows"][p]

        dir_io = ic_r["net"] - ip_r["net"]
        prev_dir_io = ic_r["prev_net"] - ip_r["prev_net"]
        d_dir_io = dir_io - prev_dir_io

        comb_idx = if_r["net"] + dir_io
        d_comb_idx = if_r["d_net"] + d_dir_io

        dir_so = sc_r["net"] - sp_r["net"]
        prev_dir_so = sc_r["prev_net"] - sp_r["prev_net"]
        d_dir_so = dir_so - prev_dir_so

        scorecard[p] = {
            "d_idx_fut": if_r["d_net"],
            "dir_idx_opt": dir_io,
            "d_dir_idx_opt": d_dir_io,
            "comb_idx": comb_idx,
            "d_comb_idx": d_comb_idx,
            "d_stk_fut": sf_r["d_net"],
            "dir_stk_opt": dir_so,
            "d_dir_stk_opt": d_dir_so,
        }

    pcr_curr = (
        cd["TOTAL"]["Option Index Put Long"] / cd["TOTAL"]["Option Index Call Long"]
        if cd["TOTAL"]["Option Index Call Long"]
        else 0.0
    )
    pcr_prev = (
        pd["TOTAL"]["Option Index Put Long"] / pd["TOTAL"]["Option Index Call Long"]
        if pd["TOTAL"]["Option Index Call Long"]
        else 0.0
    )

    fii_pro_idx_swing = scorecard["FII"]["d_comb_idx"] + scorecard["Pro"]["d_comb_idx"]
    fii_pro_put_short_d = (
        segments_out["Index Puts"]["rows"]["FII"]["d_short"]
        + segments_out["Index Puts"]["rows"]["Pro"]["d_short"]
    )
    fii_pro_call_short_d = (
        segments_out["Index Calls"]["rows"]["FII"]["d_short"]
        + segments_out["Index Calls"]["rows"]["Pro"]["d_short"]
    )

    # Determine dynamic bias
    bull_score = 0
    if fii_pro_idx_swing > 50000:
        bull_score += 2
    elif fii_pro_idx_swing < -50000:
        bull_score -= 2
    if segments_out["Index Futures"]["rows"]["FII"]["d_net"] > 1000:
        bull_score += 1
    elif segments_out["Index Futures"]["rows"]["FII"]["d_net"] < -1000:
        bull_score -= 1
    if (pcr_curr - pcr_prev) > 0.04:
        bull_score += 1
    elif (pcr_curr - pcr_prev) < -0.04:
        bull_score -= 1

    if bull_score >= 2:
        bias_en = "🟢 Mildly Bullish / Buy-on-Dips"
        bias_ta = "🟢 மிதமான நேர்மறை / சரிவில் வாங்கல் (Buy-on-Dips)"
        bias_ml = "🟢 നേരിയ പോസിറ്റീവ് / താഴ്ചയിൽ വാങ്ങൽ (Buy-on-Dips)"
    elif bull_score <= -2:
        bias_en = "🔴 Cautious / Sell-on-Rallies"
        bias_ta = "🔴 எச்சரிக்கை / உயர்வில் விற்பனை (Sell-on-Rallies)"
        bias_ml = "🔴 ജാഗ്രത / ഉയർച്ചയിൽ വിൽപ്പന (Sell-on-Rallies)"
    else:
        bias_en = "🟡 Neutral / Range-Bound"
        bias_ta = "🟡 நடுநிலை / வரம்புக்குட்பட்ட வர்த்தகம் (Range-Bound)"
        bias_ml = "🟡 ന്യൂട്രൽ / പരിധിയിലുള്ള വ്യാപാരം (Range-Bound)"

    return {
        "rec_curr": rec_curr,
        "rec_prev": rec_prev,
        "segments": segments_out,
        "scorecard": scorecard,
        "pcr_curr": pcr_curr,
        "pcr_prev": pcr_prev,
        "pcr_chg": pcr_curr - pcr_prev,
        "fii_pro_idx_swing": fii_pro_idx_swing,
        "fii_pro_put_short_d": fii_pro_put_short_d,
        "fii_pro_call_short_d": fii_pro_call_short_d,
        "bias_en": bias_en,
        "bias_ta": bias_ta,
        "bias_ml": bias_ml,
    }


def summarize_recon_en(label, rec):
    if rec["clean"]:
        return f"<b>{label}:</b> All 6 segments &amp; row/column totals reconcile cleanly (0-contract delta)."
    parts = []
    for cf in rec["col_flags"]:
        parts.append(
            f"{cf['segment']} Short sum {cf['sum_s']:,} vs TOTAL {cf['tot_s']:,} ({cf['diff_s']:+d}; NetSum {cf['net_sum']:+d})"
            if cf["diff_s"] != 0
            else f"{cf['segment']} Long sum {cf['sum_l']:,} vs TOTAL {cf['tot_l']:,} ({cf['diff_l']:+d}; NetSum {cf['net_sum']:+d})"
        )
    for rf in rec["row_flags"]:
        if rf["diff_s"] != 0:
            parts.append(
                f"{rf['participant']} 6-col Short sum {rf['calc_s']:,} vs published Total Short {rf['rep_s']:,} ({rf['diff_s']:+d})"
            )
        if rf["diff_l"] != 0:
            parts.append(
                f"{rf['participant']} 6-col Long sum {rf['calc_l']:,} vs published Total Long {rf['rep_l']:,} ({rf['diff_l']:+d})"
            )
    return f"<b>{label} Flag:</b> " + "; ".join(parts) + "."


def summarize_recon_ta(label, rec):
    if rec["clean"]:
        return f"<b>{label}:</b> 6 பிரிவுகளும் வரிசை/நெடுவரிசை மொத்தங்களும் 0 வேறுபாட்டுடன் துல்லியமாக ஒத்திசைகின்றன."
    parts = []
    for cf in rec["col_flags"]:
        parts.append(
            f"{cf['segment']} Short கூட்டு {cf['sum_s']:,} vs TOTAL {cf['tot_s']:,} ({cf['diff_s']:+d}; NetSum {cf['net_sum']:+d})"
            if cf["diff_s"] != 0
            else f"{cf['segment']} Long கூட்டு {cf['sum_l']:,} vs TOTAL {cf['tot_l']:,} ({cf['diff_l']:+d})"
        )
    for rf in rec["row_flags"]:
        if rf["diff_s"] != 0:
            parts.append(
                f"{rf['participant']} 6-பிரிவு Short {rf['calc_s']:,} vs Total Short {rf['rep_s']:,} ({rf['diff_s']:+d})"
            )
    return f"<b>{label} எச்சரிக்கை:</b> " + "; ".join(parts) + "."


def summarize_recon_ml(label, rec):
    if rec["clean"]:
        return f"<b>{label}:</b> 6 വിഭാഗങ്ങളും ആകെ തുകയും 0 വ്യത്യാസത്തോടെ കൃത്യമായി ഒത്തുചേരുന്നു."
    parts = []
    for cf in rec["col_flags"]:
        parts.append(
            f"{cf['segment']} Short ആകെ {cf['sum_s']:,} vs TOTAL {cf['tot_s']:,} ({cf['diff_s']:+d}; NetSum {cf['net_sum']:+d})"
            if cf["diff_s"] != 0
            else f"{cf['segment']} Long ആകെ {cf['sum_l']:,} vs TOTAL {cf['tot_l']:,} ({cf['diff_l']:+d})"
        )
    for rf in rec["row_flags"]:
        if rf["diff_s"] != 0:
            parts.append(
                f"{rf['participant']} 6-വിഭാഗം Short {rf['calc_s']:,} vs Total Short {rf['rep_s']:,} ({rf['diff_s']:+d})"
            )
    return f"<b>{label} മുന്നറിയിപ്പ്:</b> " + "; ".join(parts) + "."


def fmt_rupee_signed(v):
    if v is None:
        return "N/A"
    return f"+₹{v:,.2f} Cr" if v >= 0 else f"-₹{abs(v):,.2f} Cr"


def fmt_rupee_signed_ta(v):
    if v is None:
        return "தகவல் இல்லை"
    return f"+₹{v:,.2f} கோடி" if v >= 0 else f"-₹{abs(v):,.2f} கோடி"


def fmt_rupee_signed_ml(v):
    if v is None:
        return "ലഭ്യമല്ല"
    return f"+₹{v:,.2f} കോടി" if v >= 0 else f"-₹{abs(v):,.2f} കോടി"


# ---------------------------------------------------------------------------
# Telegram HTML builder (6 parts: 3 English + 3 Tamil)
# ---------------------------------------------------------------------------
def build_telegram_messages(curr, prev, an, ctx, opt3_bundle=None):
    c_date = curr["report_date_str"]
    p_date = prev["report_date_str"]
    c_dt = curr["report_date"]
    p_dt = prev["report_date"]

    exp_en, exp_ta, exp_ml, _ = expiry_classification(c_dt)
    p_exp_en, p_exp_ta, p_exp_ml, _ = expiry_classification(p_dt)
    exp_en_h, exp_ta_h, exp_ml_h = html.escape(exp_en), html.escape(exp_ta), html.escape(exp_ml)
    p_exp_en_h, p_exp_ta_h, p_exp_ml_h = html.escape(p_exp_en), html.escape(p_exp_ta), html.escape(p_exp_ml)
    n_nifty, n_sensex, n_monthly = next_expiry_dates(c_dt)

    # Tables
    idx_f = an["segments"]["Index Futures"]
    idx_fut_tbl_en = [
        "Part   |    Net   | 1D ΔNet | Long% | L:S  | Flow",
        "-------+----------+---------+-------+------+----------------",
    ]
    for p in PARTICIPANTS:
        r = idx_f["rows"][p]
        idx_fut_tbl_en.append(
            f"{p:6s} | {r['net']:>+8,d} | {r['d_net']:>+7,d} | {r['long_pct']:>4.1f}% | {r['ls_ratio']:>4.2f} | {FLOW_SHORT[r['flow']]}"
        )

    idx_fut_tbl_ta = [
        "Part   |    Net   | 1D ΔNet | Long% | L:S  | செயல்பாடு",
        "-------+----------+---------+-------+------+----------------",
    ] + idx_fut_tbl_en[2:]

    idx_fut_tbl_ml = [
        "Part   |    Net   | 1D ΔNet | Long% | L:S  | പ്രവർത്തനം",
        "-------+----------+---------+-------+------+----------------",
    ] + idx_fut_tbl_en[2:]

    full_tbl_en = [
        "Segment (OI Δ%)  | Part |     Net    |  1D ΔNet | Long% | L:S",
        "-----------------+------+------------+----------+-------+-----",
    ]
    flagged_segs = {cf["segment"] for cf in an["rec_curr"]["col_flags"]}
    for seg_name, short_name, _, _ in SEGMENTS:
        s = an["segments"][seg_name]
        star = "*" if seg_name in flagged_segs else ""
        label = f"{short_name}{star}({s['tot_pct']:+.1f}%)"
        for i, p in enumerate(PARTICIPANTS):
            r = s["rows"][p]
            p_lbl = PART_SHORT[p] + (star if (star and p == "Pro") else "")
            seg_col = f"{label:16s}" if i == 0 else " " * 16
            full_tbl_en.append(
                f"{seg_col} | {p_lbl:4s} | {r['net']:>+10,d} | {r['d_net']:>+8,d} | {r['long_pct']:>4.1f}% |{r['ls_ratio']:>5.2f}"
            )

    full_tbl_ta = [
        "பிரிவு (OI Δ%)   | Part |     Net    |  1D ΔNet | Long% | L:S",
        "-----------------+------+------------+----------+-------+-----",
    ] + full_tbl_en[2:]

    full_tbl_ml = [
        "വിഭാഗം (OI Δ%)   | Part |     Net    |  1D ΔNet | Long% | L:S",
        "-----------------+------+------------+----------+-------+-----",
    ] + full_tbl_en[2:]

    sc = an["scorecard"]
    sc_tbl = [
        "Part   | 1D IdxFut | 1D IdxOpt | 1D CombIdx | Curr Idx  | 1D StkFut | 1D StkOpt",
        "-------+-----------+-----------+------------+-----------+-----------+----------",
    ]
    for p in PARTICIPANTS:
        s = sc[p]
        sc_tbl.append(
            f"{p:6s} | {s['d_idx_fut']:>+9,d} | {s['d_dir_idx_opt']:>+9,d} | {s['d_comb_idx']:>+10,d} | {s['comb_idx']:>+9,d} | {s['d_stk_fut']:>+9,d} | {s['d_dir_stk_opt']:>+9,d}"
        )

    # Cash context lines
    if ctx.get("fii_cash_net") is not None:
        comb_cash = ctx["fii_cash_net"] + (ctx.get("dii_cash_net") or 0.0)
        cash_en = (
            f"• <b>{c_date} Cash (Provisional):</b> FII <b>{fmt_rupee_signed(ctx['fii_cash_net'])}</b>"
            + (
                f" (Buy ₹{ctx['fii_cash_buy']:,.2f} | Sell ₹{ctx['fii_cash_sell']:,.2f})"
                if ctx.get("fii_cash_buy") is not None
                else ""
            )
            + f" | DII <b>{fmt_rupee_signed(ctx.get('dii_cash_net'))}</b>"
            + f" | Net <b>{fmt_rupee_signed(comb_cash)}</b>."
        )
        cash_ta = (
            f"• <b>{c_date} ரொக்கம் (தற்காலிகம்):</b> FII <b>{fmt_rupee_signed_ta(ctx['fii_cash_net'])}</b>"
            + f" | DII <b>{fmt_rupee_signed_ta(ctx.get('dii_cash_net'))}</b>"
            + f" | மொத்தம் <b>{fmt_rupee_signed_ta(comb_cash)}</b>."
        )
        cash_ml = (
            f"• <b>{c_date} ക്യാഷ് (താൽക്കാലികം):</b> FII <b>{fmt_rupee_signed_ml(ctx['fii_cash_net'])}</b>"
            + f" | DII <b>{fmt_rupee_signed_ml(ctx.get('dii_cash_net'))}</b>"
            + f" | ആകെ <b>{fmt_rupee_signed_ml(comb_cash)}</b>."
        )
        if ctx.get("nsdl_mtd_equity") is not None:
            cash_en += f"\n• <b>NSDL MTD FPI Equity:</b> {fmt_rupee_signed(ctx['nsdl_mtd_equity'])}."
            cash_ta += f"\n• <b>NSDL மாதாந்திர FPI பங்கு வரவு:</b> {fmt_rupee_signed_ta(ctx['nsdl_mtd_equity'])}."
            cash_ml += f"\n• <b>NSDL പ്രതിമാസ FPI ഇക്വിറ്റി:</b> {fmt_rupee_signed_ml(ctx['nsdl_mtd_equity'])}."
    else:
        cash_en = "• <b>Cash Flows:</b> Pair with NSE provisional FII/DII cash &amp; NSDL settled FPI equity flows."
        cash_ta = "• <b>ரொக்கப் பணப்புழக்கம்:</b> NSE தற்காலிக FII/DII ரொக்கத் தரவு &amp; NSDL FPI தரவுடன் ஒப்பிடவும்."
        cash_ml = "• <b>ക്യാഷ് ഫ്ലോ:</b> NSE താൽക്കാലിക FII/DII ക്യാഷ് &amp; NSDL FPI ഡാറ്റയുമായി താരതമ്യം ചെയ്യുക."

    extra_exp_en = f" {html.escape(ctx['expiry_note_en'])}" if ctx.get("expiry_note_en") else ""
    extra_exp_ta = f" {html.escape(ctx['expiry_note_ta'])}" if ctx.get("expiry_note_ta") else ""
    extra_exp_ml = f" {html.escape(ctx['expiry_note_ml'])}" if ctx.get("expiry_note_ml") else (extra_exp_en if extra_exp_en else "")

    fii_if = idx_f["rows"]["FII"]
    fii_sf = an["segments"]["Stock Futures"]["rows"]["FII"]
    fii_ic = an["segments"]["Index Calls"]["rows"]["FII"]
    fii_ip = an["segments"]["Index Puts"]["rows"]["FII"]
    pro_if = idx_f["rows"]["Pro"]
    pro_ic = an["segments"]["Index Calls"]["rows"]["Pro"]
    pro_ip = an["segments"]["Index Puts"]["rows"]["Pro"]
    cl_if = idx_f["rows"]["Client"]
    cl_ic = an["segments"]["Index Calls"]["rows"]["Client"]
    cl_ip = an["segments"]["Index Puts"]["rows"]["Client"]
    dii_if = idx_f["rows"]["DII"]

    # Next trading session date
    if ctx.get("next_open_label"):
        next_str = ctx["next_open_label"]
    else:
        holidays = {datetime.date(c_dt.year, 12, 25), datetime.date(c_dt.year + 1, 1, 26)}
        next_dt = c_dt + datetime.timedelta(days=1)
        while next_dt.weekday() >= 5 or next_dt in holidays:
            next_dt += datetime.timedelta(days=1)
        next_str = next_dt.strftime("%a, %b %d, %Y")

    outlook_en = (
        html.escape(ctx["outlook_en"])
        if ctx.get("outlook_en")
        else (
            f"Combined FII + Pro Index Put writing ({an['fii_pro_put_short_d']:+,d}) &amp; Call short change "
            f"({an['fii_pro_call_short_d']:+,d}) ahead of {n_nifty.strftime('%a %b %d')} Nifty weekly &amp; "
            f"{n_monthly.strftime('%a %b %d')} monthly Bank Nifty/Nifty expiry sets a {an['bias_en']} tone for "
            f"Nifty 50, Bank Nifty &amp; Sensex."
        )
    )
    outlook_ta = (
        html.escape(ctx["outlook_ta"])
        if ctx.get("outlook_ta")
        else (
            f"{n_nifty.strftime('%b %d')} Nifty வாராந்திர &amp; {n_monthly.strftime('%b %d')} மாதாந்திர Bank Nifty/Nifty "
            f"காலாவதிக்கு முன் FII + Pro Put விற்பனை ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short மாற்றம் "
            f"({an['fii_pro_call_short_d']:+,d}) Nifty 50, Bank Nifty &amp; Sensex-க்கு {an['bias_ta']} சூழலைக் காட்டுகிறது."
        )
    )
    outlook_ml = (
        html.escape(ctx["outlook_ml"])
        if ctx.get("outlook_ml")
        else (
            f"{n_nifty.strftime('%b %d')} Nifty പ്രതിവാര &amp; {n_monthly.strftime('%b %d')} പ്രതിമാസ Bank Nifty/Nifty "
            f"എക്സ്പയറിക്ക് മുന്നോടിയായി FII + Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Shorts "
            f"({an['fii_pro_call_short_d']:+,d}) Nifty 50, Bank Nifty &amp; Sensex-ന് {an['bias_ml']} സൂചന നൽകുന്നു."
        )
    )

    msg1 = (
        f"📊 <b>NSE F&amp;O Participant-Wise OI Analysis — {c_date} (vs. {p_date})</b>\n"
        f"<i>[ENGLISH — Part 1/3: Validation, Cash Flows &amp; Tables]</i>\n\n"
        f"<b>1. Source &amp; Reconciliation Audit</b>\n"
        f"• <b>Source:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); dates verified.\n"
        f"• {summarize_recon_en(c_date, an['rec_curr'])}\n"
        f"• {summarize_recon_en(p_date, an['rec_prev'])}\n\n"
        f"<b>2. Expiry Context &amp; Cash Flows</b>\n"
        f"• <b>Session:</b> {c_date} = <b>{exp_en_h}</b> (Prior {p_date}: {p_exp_en_h}; Next: Nifty wk {n_nifty.strftime('%b %d')}, Sensex wk {n_sensex.strftime('%b %d')}, Monthly {n_monthly.strftime('%b %d')}).{extra_exp_en}\n"
        f"{cash_en}\n\n"
        f"<b>3. Index Futures Net &amp; 1D Change (OI: {idx_f['tot_oi']:,} | {idx_f['tot_pct']:+.2f}%)</b>\n"
        f"<pre>{chr(10).join(idx_fut_tbl_en)}</pre>\n"
        f"<i>1D ΔL/ΔS: FII {fii_if['d_long']:+,d}/{fii_if['d_short']:+,d} | DII {dii_if['d_long']:+,d}/{dii_if['d_short']:+,d} | Pro {pro_if['d_long']:+,d}/{pro_if['d_short']:+,d} | Client {cl_if['d_long']:+,d}/{cl_if['d_short']:+,d}</i>\n\n"
        f"<b>4. Full Segment Net Positioning ({c_date} vs {p_date})</b>\n"
        f"<pre>{chr(10).join(full_tbl_en)}</pre>"
    )

    msg2 = (
        f"🧠 <b>Institutional Read — {c_date} (Next Open: {next_str})</b>\n"
        f"<i>[ENGLISH — Part 2/3]</i>\n\n"
        f"• <b>FII Futures / Options Skew:</b> Index Futures net {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {fii_if['flow']}); "
        f"Stock Futures net {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Options net Calls {fii_ic['net']:+,d} (1D {fii_ic['d_net']:+,d}) vs net Puts {fii_ip['net']:+,d} (1D {fii_ip['d_net']:+,d}) "
        f"→ directional Index Options skew {sc['FII']['dir_idx_opt']:+,d} (<b>1D swing {sc['FII']['d_dir_idx_opt']:+,d}</b>).\n\n"
        f"• <b>Pro vs. Client Divergence:</b> <b>Pro</b> posted a <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> Index Options directional swing "
        f"(Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) "
        f"versus <b>Client</b> at <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> "
        f"(Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}).\n\n"
        f"• <b>Next-Session Opening Context ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_en}"
    )

    # Expanded Section 3 dynamic evidence & risk notes
    fii_if_short = fii_if["short"]
    fii_comb = sc["FII"]["comb_idx"]
    cl_comb_d = sc["Client"]["d_comb_idx"]
    cash_align_en = (
        f"FII cash {fmt_rupee_signed(ctx['fii_cash_net'])} (combined {fmt_rupee_signed(ctx['fii_cash_net'] + (ctx.get('dii_cash_net') or 0.0))}"
        + (f"; NSDL MTD {fmt_rupee_signed(ctx['nsdl_mtd_equity'])}" if ctx.get("nsdl_mtd_equity") is not None else "")
        + f") aligned with FII F&amp;O flows (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d})."
        if ctx.get("fii_cash_net") is not None
        else f"FII 1D F&amp;O flows across segments: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."
    )
    cash_align_ta = (
        f"FII ரொக்கம் {fmt_rupee_signed_ta(ctx['fii_cash_net'])} (மொத்தம் {fmt_rupee_signed_ta(ctx['fii_cash_net'] + (ctx.get('dii_cash_net') or 0.0))}"
        + (f"; NSDL மாதாந்திரம் {fmt_rupee_signed_ta(ctx['nsdl_mtd_equity'])}" if ctx.get("nsdl_mtd_equity") is not None else "")
        + f") &amp; F&amp;O ஓட்டங்கள் (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}) ஒத்திசைவாக உள்ளன."
        if ctx.get("fii_cash_net") is not None
        else f"FII 1-நாள் F&amp;O ஓட்டங்கள்: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."
    )
    cash_align_ml = (
        f"FII ക്യാഷ് {fmt_rupee_signed_ml(ctx['fii_cash_net'])} (ആകെ {fmt_rupee_signed_ml(ctx['fii_cash_net'] + (ctx.get('dii_cash_net') or 0.0))}"
        + (f"; NSDL പ്രതിമാസം {fmt_rupee_signed_ml(ctx['nsdl_mtd_equity'])}" if ctx.get("nsdl_mtd_equity") is not None else "")
        + f") &amp; F&amp;O ഒഴുക്കുകൾ (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}) ഒരേ ദിശയിലാണ്."
        if ctx.get("fii_cash_net") is not None
        else f"FII 1-ദിവസ F&amp;O ഒഴുക്കുകൾ: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."
    )

    risk_en = (
        html.escape(ctx["risk_note_en"])
        if ctx.get("risk_note_en")
        else (
            f"FIIs still hold a structural net Index book of {fii_comb:+,d} (Idx Fut {fii_if['net']:+,d} + Idx Opt {sc['FII']['dir_idx_opt']:+,d}); "
            f"prefer disciplined level-based / buy-on-dips entries over chasing opening gaps, and reassess if key support breaks on a closing basis."
        )
    )
    risk_ta = (
        html.escape(ctx["risk_note_ta"])
        if ctx.get("risk_note_ta")
        else (
            f"FII-கள் ஒட்டுமொத்த Index நிலைப்பாட்டில் இன்னும் {fii_comb:+,d} (Idx Fut {fii_if['net']:+,d} + Idx Opt {sc['FII']['dir_idx_opt']:+,d}) உள்ளதால், "
            f"தொடக்க உயர்வைத் துரத்தி வாங்காமல் சரிவில் ஆதரவு நிலைகளில் வாங்குவதே சிறந்தது; முக்கிய ஆதரவுக்குக் கீழ் முடிந்தால் பார்வை வலுவிழக்கும்."
        )
    )
    risk_ml = (
        html.escape(ctx["risk_note_ml"])
        if ctx.get("risk_note_ml")
        else (
            f"FII-കളുടെ ആകെ Index നില ഇപ്പോഴും {fii_comb:+,d} (Idx Fut {fii_if['net']:+,d} + Idx Opt {sc['FII']['dir_idx_opt']:+,d}) ആയതിനാൽ, "
            f"തുടക്കത്തിലെ കുതിപ്പിന് പിന്നാലെ ഓടാതെ കൃത്യമായ ലെവലുകളിൽ മാത്രം വ്യാപാരം ചെയ്യുക; പ്രധാന പിന്തുണ തകർന്നാൽ വീണ്ടും വിലയിരുത്തുക."
        )
    )

    if an["pcr_chg"] >= 0:
        wall_en = (
            f"• <b>Floor &amp; Expiry Cushion:</b> On a {exp_en_h}, FII+Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short change ({an['fii_pro_call_short_d']:+,d}) "
            f"lifted PCR to <b>{an['pcr_curr']:.3f}</b> ahead of {n_nifty.strftime('%a %b %d')} Nifty weekly &amp; {n_monthly.strftime('%a %b %d')} monthly expiry, building downside support."
        )
        wall_ta = (
            f"• <b>வலுவான ஆதரவுத் தளம்:</b> {exp_ta_h} நாளில் FII+Pro Put விற்பனை ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short மாற்றம் ({an['fii_pro_call_short_d']:+,d}) "
            f"PCR-ஐ <b>{an['pcr_curr']:.3f}</b> ஆக உயர்த்தி, {n_nifty.strftime('%b %d')} Nifty வாராந்திர &amp; {n_monthly.strftime('%b %d')} மாதாந்திர காலாவதிக்கு முன் கீழ்நிலை ஆதரவை வலுப்படுத்துகிறது."
        )
        wall_ml = (
            f"• <b>ശക്തമായ താഴ്ന്ന പിന്തുണ:</b> {exp_ml_h} ദിനത്തിൽ FII+Pro Put വിൽപ്പന ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short മാറ്റം ({an['fii_pro_call_short_d']:+,d}) "
            f"PCR-നെ <b>{an['pcr_curr']:.3f}</b> ആയി ഉയർത്തി, {n_nifty.strftime('%b %d')} Nifty പ്രതിവാര &amp; {n_monthly.strftime('%b %d')} പ്രതിമാസ എക്സ്പയറിക്ക് മുൻപ് താഴ്ന്ന പിന്തുണ ശക്തിപ്പെടുത്തുന്നു."
        )
    else:
        wall_en = (
            f"• <b>Overhead Call Wall &amp; Expiry Pressure:</b> On a {exp_en_h}, FII+Pro Call Shorts ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short change ({an['fii_pro_put_short_d']:+,d}) "
            f"pulled PCR down to <b>{an['pcr_curr']:.3f}</b> ahead of {n_nifty.strftime('%a %b %d')} Nifty weekly &amp; {n_monthly.strftime('%a %b %d')} monthly expiry, capping upside rallies."
        )
        wall_ta = (
            f"• <b>மேல்நிலை தடை &amp; காலாவதி அழுத்தம்:</b> {exp_ta_h} நாளில் FII+Pro Call விற்பனை ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short மாற்றம் ({an['fii_pro_put_short_d']:+,d}) "
            f"PCR-ஐ <b>{an['pcr_curr']:.3f}</b> ஆகக் குறைத்து, {n_nifty.strftime('%b %d')} Nifty வாராந்திர &amp; {n_monthly.strftime('%b %d')} மாதாந்திர காலாவதிக்கு முன் மேல்நிலை ஏற்றத்திற்குக் கடுமையான தடையை உருவாக்குகிறது."
        )
        wall_ml = (
            f"• <b>മേൽനില തടസ്സവും എക്സ്പയറി സമ്മർദ്ദവും:</b> {exp_ml_h} ദിനത്തിൽ FII+Pro ശക്തമായ Call വിൽപ്പന ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short മാറ്റം ({an['fii_pro_put_short_d']:+,d}) "
            f"PCR-നെ <b>{an['pcr_curr']:.3f}</b> ആയി താഴ്ത്തി, {n_nifty.strftime('%b %d')} Nifty പ്രതിവാര &amp; {n_monthly.strftime('%b %d')} പ്രതിമാസ എക്സ്പയറിക്ക് മുൻപ് ഉയർച്ചയ്ക്ക് കടുത്ത തടസ്സം സൃഷ്ടിക്കുന്നു."
        )

    if an["fii_pro_idx_swing"] >= 0:
        tension_en = (
            f"• <b>Short-Covering Fuel:</b> FII Idx Fut Long% remains at <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} gross shorts) "
            f"while Clients swung <b>{cl_comb_d:+,d}</b> — sustained trade above resistance risks triggering FII short covering."
        )
        tension_ta = (
            f"• <b>Short-Covering வாய்ப்பு:</b> FII Index Futures Long% இன்னும் <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) என்ற நிலையில் "
            f"Client-கள் <b>{cl_comb_d:+,d}</b> மாறியுள்ளதால், தடைக்கு மேல் நிலைத்தால் FII Short மூடல் ஏற்றத்தை வேகப்படுத்தலாம்."
        )
        tension_ml = (
            f"• <b>Short-Covering സാധ്യത:</b> FII Index Futures Long% ഇപ്പോഴും <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) ആയതിനാലും "
            f"Clients <b>{cl_comb_d:+,d}</b> മാറിയതിനാലും, തടസ്സത്തിന് മുകളിൽ നിലനിന്നാൽ FII Short കവറിംഗ് വേഗത്തിലാകാം."
        )
    else:
        tension_en = (
            f"• <b>Positioning Tension (Client Longs vs. FII Shorts):</b> FII Idx Fut Long% slipped to <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} gross shorts) "
            f"while Clients added <b>{cl_comb_d:+,d}</b> bullish bets — risks retail long-liquidation if support cracks, though deeply short FIIs remain prone to sharp short-covering bounces above resistance."
        )
        tension_ta = (
            f"• <b>நிலைப்பாட்டு அழுத்தம் (Client Long vs FII Short):</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) எனக் குறைந்த நிலையில் "
            f"Client-கள் <b>{cl_comb_d:+,d}</b> நேர்மறை நிலை சேர்த்துள்ளனர் — ஆதரவு உடைந்தால் சில்லறை Long வெளியேற்றம் ஏற்படலாம்; ஆனால் தடைக்கு மேல் மீண்டால் FII Short மூடல் வர வாய்ப்புள்ளது."
        )
        tension_ml = (
            f"• <b>നിലപാട് സമ്മർദ്ദം (Client Long vs FII Short):</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) ആയി കുറഞ്ഞപ്പോൾ "
            f"Clients <b>{cl_comb_d:+,d}</b> പോസിറ്റീവ് നില ചേർത്തു — പിന്തുണ തകർന്നാൽ റീട്ടെയിൽ Long വിൽപ്പനയ്ക്ക് സാധ്യത; തടസ്സത്തിന് മുകളിൽ തിരിച്ചുവന്നാൽ FII Short കവറിംഗ് ഉണ്ടാകാം."
        )

    nf = opt3.compute_noise_filter(curr, prev, an, ctx, opt3_bundle=opt3_bundle)
    msg3 = (
        f"📐 <b>Calculation-Based Summary — NSE F&amp;O OI ({c_date} vs. {p_date})</b>\n"
        f"<i>[ENGLISH — Part 3/3: Directional Scorecard &amp; 8-Point Noise-Filtered Metrics]</i>\n\n"
        f"<b>1. Directional Scorecard (Computed 1D Net Flows)</b>\n"
        f"<i>Dir Opt = Net Calls − Net Puts | Comb Idx = Idx Fut + Dir Idx Opt</i>\n"
        f"<pre>{chr(10).join(sc_tbl)}</pre>\n\n"
        f"<b>2. Key Calculated &amp; Noise-Filtered Takeaways</b>\n"
        f"• <b>FII + Pro Index Swing:</b> Raw <b>{nf['raw_idx_swing']:+,d}</b> → <b>Noise-Filtered Eff {nf['eff_idx_swing']:+,d}</b> "
        f"(w_opt={nf['w_opt']:.2f}x; thr ±{nf['swing_thr']:,}) vs. Client <b>{cl_comb_d:+,d}</b>.\n"
        f"• <b>Noise Filter Control:</b> <b>{html.escape(nf['regime_en'])}</b> | {html.escape(nf['flags_en'])}.\n"
        f"• <b>8-Point Conviction Score:</b> <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>).\n"
        f"• <b>Institutional Options Supply:</b> FII + Pro Put Shorts <b>{an['fii_pro_put_short_d']:+,d}</b> "
        f"(Put OI <b>{an['segments']['Index Puts']['tot_pct']:+.2f}%</b>) | Call Shorts <b>{an['fii_pro_call_short_d']:+,d}</b> "
        f"(Call OI <b>{an['segments']['Index Calls']['tot_pct']:+.2f}%</b>) | Dir-Eff <b>{nf['opt_eff_pct']:.1f}%</b>.\n"
        f"• <b>Index OI PCR Shift:</b> <b>{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f}</b> (<b>{an['pcr_chg']:+.3f}</b>; thr ±{nf['pcr_thr']:.3f}) | "
        f"FII IdxFut Long% {fii_if['prev_long_pct']:.2f}% → <b>{fii_if['long_pct']:.2f}%</b> (Churn <b>{nf['fii_churn_pct']:.1f}%</b>).\n\n"
        f"<b>3. Bottom-Line Bias &amp; Detailed Summary ({next_str})</b>\n"
        f"• <b>8-Pt Noise-Filtered Bias ({nf['nf_score']:+d}/8):</b> <b>{nf['nf_bias_en']}</b> <i>(Raw 4-Pt: {nf['raw_bias_en']})</i>\n"
        f"• <b>Cash + F&amp;O Alignment:</b> {cash_align_en}\n"
        f"{wall_en}\n"
        f"{tension_en}\n"
        f"• <b>Levels &amp; Context:</b> {outlook_en}\n"
        f"• <b>Risk / Invalidation:</b> {risk_en}"
    )

    msg4 = (
        f"📊 <b>NSE F&amp;O பங்கேற்பாளர் வாரியான OI பகுப்பாய்வு — {c_date} (vs {p_date})</b>\n"
        f"<i>[தமிழ் — பகுதி 1/3: சரிபார்ப்பு, ரொக்கப் பணப்புழக்கம் &amp; அட்டவணைகள்]</i>\n\n"
        f"<b>1. தரவு சரிபார்ப்பு &amp; ஒத்திசைவு</b>\n"
        f"• <b>ஆதாரம்:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); தேதிகள் உறுதிப்படுத்தப்பட்டன.\n"
        f"• {summarize_recon_ta(c_date, an['rec_curr'])}\n"
        f"• {summarize_recon_ta(p_date, an['rec_prev'])}\n\n"
        f"<b>2. காலாவதி சூழல் &amp; ரொக்கச் சந்தை</b>\n"
        f"• <b>அமர்வு:</b> {c_date} = <b>{exp_ta_h}</b> (முந்தைய நாள்: {p_exp_ta_h}; அடுத்து: Nifty வாராந்திரம் {n_nifty.strftime('%b %d')}, Sensex {n_sensex.strftime('%b %d')}, மாதாந்திரம் {n_monthly.strftime('%b %d')}).{extra_exp_ta}\n"
        f"{cash_ta}\n\n"
        f"<b>3. Index Futures நிகர நிலை &amp; 1-நாள் மாற்றம் (OI: {idx_f['tot_oi']:,} | {idx_f['tot_pct']:+.2f}%)</b>\n"
        f"<pre>{chr(10).join(idx_fut_tbl_ta)}</pre>\n\n"
        f"<b>4. அனைத்துப் பிரிவு நிகர நிலைப்பாடு ({c_date} vs {p_date})</b>\n"
        f"<pre>{chr(10).join(full_tbl_ta)}</pre>"
    )

    msg5 = (
        f"🧠 <b>நிறுவன நிலைப்பாட்டுப் பார்வை — {c_date} (அடுத்த தொடக்கம்: {next_str})</b>\n"
        f"<i>[தமிழ் — பகுதி 2/3]</i>\n\n"
        f"• <b>FII Futures / Options சாய்வு:</b> Index Futures நிகரம் {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {FLOW_TA[fii_if['flow']]}); "
        f"Stock Futures {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Calls {fii_ic['net']:+,d} (1D {fii_ic['d_net']:+,d}) vs Index Puts {fii_ip['net']:+,d} (1D {fii_ip['d_net']:+,d}) "
        f"→ Index Options திசை சாய்வு {sc['FII']['dir_idx_opt']:+,d} (<b>1D மாற்றம் {sc['FII']['d_dir_idx_opt']:+,d}</b>).\n\n"
        f"• <b>Pro vs Client முரண்பாடு:</b> <b>Pro</b> Index Options திசை மாற்றம் <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> "
        f"(Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) "
        f"என்ற நிலையில், <b>Client</b> நேர்எதிராக <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> "
        f"(Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}) செயல்பட்டனர்.\n\n"
        f"• <b>அடுத்த அமர்வு தொடக்கச் சூழல் ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_ta}"
    )

    msg6 = (
        f"📐 <b>கணக்கீட்டு அடிப்படையிலான சுருக்கம் — NSE F&amp;O OI ({c_date} vs {p_date})</b>\n"
        f"<i>[தமிழ் — பகுதி 3/3: திசை மதிப்பெண் &amp; சத்த வடிகட்டி (Noise Filter)]</i>\n\n"
        f"<b>1. திசை மதிப்பெண் அட்டவணை (1-நாள் நிகர மாற்றம்)</b>\n"
        f"<i>Dir Opt = Net Calls − Net Puts | Comb Idx = Idx Fut + Dir Idx Opt</i>\n"
        f"<pre>{chr(10).join(sc_tbl)}</pre>\n\n"
        f"<b>2. முக்கிய கணக்கீடு &amp; சத்த வடிகட்டி (Noise Filter)</b>\n"
        f"• <b>FII + Pro Index மாற்றம்:</b> மூல <b>{nf['raw_idx_swing']:+,d}</b> → <b>வடிகட்டியது {nf['eff_idx_swing']:+,d}</b> "
        f"(w_opt={nf['w_opt']:.2f}x) vs Client <b>{cl_comb_d:+,d}</b>.\n"
        f"• <b>சத்த வடிகட்டி (Noise Control):</b> <b>{html.escape(nf['regime_ta'])}</b> | {html.escape(nf['flags_ta'])}.\n"
        f"• <b>8-புள்ளி மதிப்பெண் (8-Pt Score):</b> <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>).\n"
        f"• <b>நிறுவன Options:</b> Put Shorts <b>{an['fii_pro_put_short_d']:+,d}</b> ({an['segments']['Index Puts']['tot_pct']:+.2f}%) | "
        f"Call Shorts <b>{an['fii_pro_call_short_d']:+,d}</b> ({an['segments']['Index Calls']['tot_pct']:+.2f}%) | திறன் <b>{nf['opt_eff_pct']:.1f}%</b>.\n"
        f"• <b>PCR &amp; Rollover:</b> PCR <b>{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f}</b> ({an['pcr_chg']:+.3f}) | "
        f"FII Long% <b>{fii_if['long_pct']:.2f}%</b> (Rollover சுழற்சி <b>{nf['fii_churn_pct']:.1f}%</b>).\n\n"
        f"<b>3. இறுதிப் பார்வை &amp; விரிவான சுருக்கம் ({next_str})</b>\n"
        f"• <b>8-புள்ளி வடிகட்டிய போக்கு ({nf['nf_score']:+d}/8):</b> <b>{nf['nf_bias_ta']}</b> <i>(மூல 4-புள்ளி: {nf['raw_bias_ta']})</i>\n"
        f"• <b>ரொக்க + F&amp;O ஒத்திசைவு:</b> {cash_align_ta}\n"
        f"{wall_ta}\n"
        f"{tension_ta}\n"
        f"• <b>முக்கிய நிலைகள்:</b> {outlook_ta}\n"
        f"• <b>எச்சரிக்கை / அபாய நிலை:</b> {risk_ta}"
    )

    msg7 = (
        f"📊 <b>NSE F&amp;O പങ്കാളി തിരിച്ചുള്ള OI വിശകലനം — {c_date} (vs {p_date})</b>\n"
        f"<i>[മലയാളം — ഭാഗം 1/4: പരിശോധന, ക്യാഷ് ഫ്ലോ &amp; പട്ടികകൾ]</i>\n\n"
        f"<b>1. ഡാറ്റ പരിശോധന &amp; ഒത്തുചേരൽ</b>\n"
        f"• <b>ഉറവിടം:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); തീയതികൾ സ്ഥിരീകരിച്ചു.\n"
        f"• {summarize_recon_ml(c_date, an['rec_curr'])}\n"
        f"• {summarize_recon_ml(p_date, an['rec_prev'])}\n\n"
        f"<b>2. എക്സ്പയറി &amp; ക്യാഷ് മാർക്കറ്റ്</b>\n"
        f"• <b>സെഷൻ:</b> {c_date} = <b>{exp_ml_h}</b> (മുൻ ദിവസം: {p_exp_ml_h}; അടുത്തത്: Nifty പ്രതിവാരം {n_nifty.strftime('%b %d')}, Sensex {n_sensex.strftime('%b %d')}, പ്രതിമാസം {n_monthly.strftime('%b %d')}).{extra_exp_ml}\n"
        f"{cash_ml}\n\n"
        f"<b>3. Index Futures നെറ്റ് നില &amp; 1-ദിവസ മാറ്റം (OI: {idx_f['tot_oi']:,} | {idx_f['tot_pct']:+.2f}%)</b>\n"
        f"<pre>{chr(10).join(idx_fut_tbl_ml)}</pre>\n\n"
        f"<b>4. എല്ലാ വിഭാഗങ്ങളിലെയും നെറ്റ് നില ({c_date} vs {p_date})</b>\n"
        f"<pre>{chr(10).join(full_tbl_ml)}</pre>"
    )

    msg8 = (
        f"🧠 <b>ഇൻസ്റ്റിറ്റ്യൂഷണൽ വിലയിരുത്തൽ — {c_date} (അടുത്ത തുടക്കം: {next_str})</b>\n"
        f"<i>[മലയാളം — ഭാഗം 2/4]</i>\n\n"
        f"• <b>FII Futures / Options ചായ്വ്:</b> Index Futures നെറ്റ് {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {FLOW_ML[fii_if['flow']]}); "
        f"Stock Futures {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Calls {fii_ic['net']:+,d} (1D {fii_ic['d_net']:+,d}) vs Index Puts {fii_ip['net']:+,d} (1D {fii_ip['d_net']:+,d}) "
        f"→ Index Options ദിശാ ചായ്വ് {sc['FII']['dir_idx_opt']:+,d} (<b>1D മാറ്റം {sc['FII']['d_dir_idx_opt']:+,d}</b>).\n\n"
        f"• <b>Pro vs Client വ്യത്യാസം:</b> <b>Pro</b> Index Options ദിശാ മാറ്റം <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> "
        f"(Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) ആയപ്പോൾ, "
        f"<b>Client</b> നേരെ വിപരീതമായി <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> "
        f"(Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}) നീങ്ങി.\n\n"
        f"• <b>അടുത്ത സെഷൻ തുടക്ക സൂചന ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_ml}"
    )

    msg9 = (
        f"📐 <b>കണക്കുകൂട്ടൽ അടിസ്ഥാനമാക്കിയുള്ള സംഗ്രഹം — NSE F&amp;O OI ({c_date} vs {p_date})</b>\n"
        f"<i>[മലയാളം — ഭാഗം 3/4: ദിശാ സ്കോർകാർഡ് &amp; നോയ്സ് ഫിൽട്ടർ (Noise Filter)]</i>\n\n"
        f"<b>1. ദിശാ സ്കോർകാർഡ് (1-ദിവസ നെറ്റ് മാറ്റം)</b>\n"
        f"<i>Dir Opt = Net Calls − Net Puts | Comb Idx = Idx Fut + Dir Idx Opt</i>\n"
        f"<pre>{chr(10).join(sc_tbl)}</pre>\n\n"
        f"<b>2. പ്രധാന കണക്കുകൂട്ടലും നോയ്സ് ഫിൽട്ടറും</b>\n"
        f"• <b>FII + Pro Index മാറ്റം:</b> റോ <b>{nf['raw_idx_swing']:+,d}</b> → <b>ഫിൽട്ടർ ചെയ്തത് {nf['eff_idx_swing']:+,d}</b> "
        f"(w_opt={nf['w_opt']:.2f}x) vs Client <b>{cl_comb_d:+,d}</b>.\n"
        f"• <b>നോയ്സ് ഫിൽട്ടർ:</b> <b>{html.escape(nf['regime_ml'])}</b> | {html.escape(nf['flags_ml'])}.\n"
        f"• <b>8-പോയിന്റ് സ്കോർ (8-Pt Score):</b> <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>).\n"
        f"• <b>ഇൻസ്റ്റിറ്റ്യൂഷണൽ Options:</b> Put Shorts <b>{an['fii_pro_put_short_d']:+,d}</b> ({an['segments']['Index Puts']['tot_pct']:+.2f}%) | "
        f"Call Shorts <b>{an['fii_pro_call_short_d']:+,d}</b> ({an['segments']['Index Calls']['tot_pct']:+.2f}%) | കാര്യക്ഷമത <b>{nf['opt_eff_pct']:.1f}%</b>.\n"
        f"• <b>PCR &amp; Rollover:</b> PCR <b>{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f}</b> ({an['pcr_chg']:+.3f}) | "
        f"FII Long% <b>{fii_if['long_pct']:.2f}%</b> (Rollover ചലനം <b>{nf['fii_churn_pct']:.1f}%</b>).\n\n"
        f"<b>3. അന്തിമ വിലയിരുത്തലും വിശദമായ സംഗ്രഹവും ({next_str})</b>\n"
        f"• <b>8-പോയിന്റ് ഫിൽട്ടർ പ്രവണത ({nf['nf_score']:+d}/8):</b> <b>{nf['nf_bias_ml']}</b> <i>(റോ 4-പോയിന്റ്: {nf['raw_bias_ml']})</i>\n"
        f"• <b>ക്യാഷ് + F&amp;O യോജിപ്പ്:</b> {cash_align_ml}\n"
        f"{wall_ml}\n"
        f"{tension_ml}\n"
        f"• <b>പ്രധാന ലെവലുകൾ:</b> {outlook_ml}\n"
        f"• <b>ജാഗ്രത / റിസ്ക് നില:</b> {risk_ml}"
    )

    return [msg1, msg2, msg3, msg4, msg5, msg6, msg7, msg8, msg9]


# ---------------------------------------------------------------------------
# Bilingual PDF generator (English + Tamil via headless Edge/Chrome)
# ---------------------------------------------------------------------------
def _num_cls(val):
    if val > 0:
        return "pos"
    if val < 0:
        return "neg"
    return "neu"


def find_chromium_browser():
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    for exe in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(exe)
        if found:
            return found
    raise RuntimeError("No Chromium/Edge browser found for headless PDF generation.")


def build_bilingual_pdf_html(curr, prev, an, ctx, opt3_bundle=None):
    c_date = curr["report_date_str"]
    p_date = prev["report_date_str"]
    c_dt = curr["report_date"]
    p_dt = prev["report_date"]

    exp_en, exp_ta, exp_ml, _ = expiry_classification(c_dt)
    p_exp_en, p_exp_ta, p_exp_ml, _ = expiry_classification(p_dt)
    n_nifty, n_sensex, n_monthly = next_expiry_dates(c_dt)
    if ctx.get("next_open_label"):
        next_str = ctx["next_open_label"]
    else:
        holidays = {datetime.date(c_dt.year, 12, 25), datetime.date(c_dt.year + 1, 1, 26)}
        next_dt = c_dt + datetime.timedelta(days=1)
        while next_dt.weekday() >= 5 or next_dt in holidays:
            next_dt += datetime.timedelta(days=1)
        next_str = next_dt.strftime("%a, %b %d, %Y")

    idx_f = an["segments"]["Index Futures"]
    sc = an["scorecard"]
    fii_if = idx_f["rows"]["FII"]
    fii_sf = an["segments"]["Stock Futures"]["rows"]["FII"]
    fii_ic = an["segments"]["Index Calls"]["rows"]["FII"]
    fii_ip = an["segments"]["Index Puts"]["rows"]["FII"]
    pro_if = idx_f["rows"]["Pro"]
    pro_ic = an["segments"]["Index Calls"]["rows"]["Pro"]
    pro_ip = an["segments"]["Index Puts"]["rows"]["Pro"]
    cl_if = idx_f["rows"]["Client"]
    cl_ic = an["segments"]["Index Calls"]["rows"]["Client"]
    cl_ip = an["segments"]["Index Puts"]["rows"]["Client"]
    cl_comb_d = sc["Client"]["d_comb_idx"]
    fii_if_short = fii_if["short"]
    fii_comb = sc["FII"]["comb_idx"]

    # Cash context
    if ctx.get("fii_cash_net") is not None:
        comb_cash = ctx["fii_cash_net"] + (ctx.get("dii_cash_net") or 0.0)
        buy_sell = (
            f" (Buy ₹{ctx['fii_cash_buy']:,.2f} Cr | Sell ₹{ctx['fii_cash_sell']:,.2f} Cr)"
            if ctx.get("fii_cash_buy") is not None
            else ""
        )
        cash_en = f"FII <b>{fmt_rupee_signed(ctx['fii_cash_net'])}</b>{buy_sell} | DII <b>{fmt_rupee_signed(ctx.get('dii_cash_net'))}</b> | Combined <b>{fmt_rupee_signed(comb_cash)}</b>"
        cash_ta = f"FII <b>{fmt_rupee_signed_ta(ctx['fii_cash_net'])}</b> | DII <b>{fmt_rupee_signed_ta(ctx.get('dii_cash_net'))}</b> | மொத்தம் <b>{fmt_rupee_signed_ta(comb_cash)}</b>"
        cash_ml = f"FII <b>{fmt_rupee_signed_ml(ctx['fii_cash_net'])}</b> | DII <b>{fmt_rupee_signed_ml(ctx.get('dii_cash_net'))}</b> | ആകെ <b>{fmt_rupee_signed_ml(comb_cash)}</b>"
        if ctx.get("nsdl_mtd_equity") is not None:
            cash_en += f" | NSDL MTD FPI Equity: <b>{fmt_rupee_signed(ctx['nsdl_mtd_equity'])}</b>"
            cash_ta += f" | NSDL மாதாந்திர FPI: <b>{fmt_rupee_signed_ta(ctx['nsdl_mtd_equity'])}</b>"
            cash_ml += f" | NSDL പ്രതിമാസ FPI: <b>{fmt_rupee_signed_ml(ctx['nsdl_mtd_equity'])}</b>"
        cash_align_en = f"FII cash {fmt_rupee_signed(ctx['fii_cash_net'])} (combined {fmt_rupee_signed(comb_cash)}) aligned with FII F&amp;O flows (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d})."
        cash_align_ta = f"FII ரொக்கம் {fmt_rupee_signed_ta(ctx['fii_cash_net'])} (மொத்தம் {fmt_rupee_signed_ta(comb_cash)}) &amp; F&amp;O ஓட்டங்கள் (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}) ஒத்திசைவாக உள்ளன."
        cash_align_ml = f"FII ക്യാഷ് {fmt_rupee_signed_ml(ctx['fii_cash_net'])} (ആകെ {fmt_rupee_signed_ml(comb_cash)}) &amp; F&amp;O ഒഴുക്കുകൾ (Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}) ഒരേ ദിശയിലാണ്."
    else:
        cash_en = "Pair with NSE provisional FII/DII cash &amp; NSDL settled FPI equity flows."
        cash_ta = "NSE தற்காலிக FII/DII ரொக்கத் தரவு &amp; NSDL FPI தரவுடன் ஒப்பிடவும்."
        cash_ml = "NSE താൽക്കാലിക FII/DII ക്യാഷ് &amp; NSDL FPI ഡാറ്റയുമായി താരതമ്യം ചെയ്യുക."
        cash_align_en = f"FII 1D F&amp;O flows: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."
        cash_align_ta = f"FII 1-நாள் F&amp;O ஓட்டங்கள்: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."
        cash_align_ml = f"FII 1-ദിവസ F&amp;O ഒഴുക്കുകൾ: Idx Fut {fii_if['d_net']:+,d}, Stk Fut {fii_sf['d_net']:+,d}, Idx Opt {sc['FII']['d_dir_idx_opt']:+,d}, Stk Opt {sc['FII']['d_dir_stk_opt']:+,d}."

    extra_exp_en = f" {html.escape(ctx['expiry_note_en'])}" if ctx.get("expiry_note_en") else ""
    extra_exp_ta = f" {html.escape(ctx['expiry_note_ta'])}" if ctx.get("expiry_note_ta") else ""
    extra_exp_ml = f" {html.escape(ctx['expiry_note_ml'])}" if ctx.get("expiry_note_ml") else extra_exp_en
    outlook_en = html.escape(ctx["outlook_en"]) if ctx.get("outlook_en") else f"Combined FII+Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Shorts ({an['fii_pro_call_short_d']:+,d}) ahead of {n_nifty.strftime('%b %d')} Nifty weekly expiry."
    outlook_ta = html.escape(ctx["outlook_ta"]) if ctx.get("outlook_ta") else f"{n_nifty.strftime('%b %d')} Nifty வாராந்திர காலாவதிக்கு முன் FII+Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Shorts ({an['fii_pro_call_short_d']:+,d})."
    outlook_ml = html.escape(ctx["outlook_ml"]) if ctx.get("outlook_ml") else f"{n_nifty.strftime('%b %d')} Nifty പ്രതിവാര എക്സ്പയറിക്ക് മുൻപ് FII+Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Shorts ({an['fii_pro_call_short_d']:+,d})."
    risk_en = html.escape(ctx["risk_note_en"]) if ctx.get("risk_note_en") else f"FII structural Index book stands at {fii_comb:+,d}; prefer disciplined level-based entries."
    risk_ta = html.escape(ctx["risk_note_ta"]) if ctx.get("risk_note_ta") else f"FII ஒட்டுமொத்த Index நிலை {fii_comb:+,d}; முக்கிய நிலைகளில் கவனமாக வர்த்தகம் செய்யவும்."
    risk_ml = html.escape(ctx["risk_note_ml"]) if ctx.get("risk_note_ml") else f"FII ആകെ Index നില {fii_comb:+,d}; പ്രധാന ലെവലുകളിൽ മാത്രം ജാഗ്രതയോടെ വ്യാപാരം ചെയ്യുക."

    if an["pcr_chg"] >= 0:
        wall_en = f"<b>Floor &amp; Expiry Cushion:</b> On a {html.escape(exp_en)}, FII+Pro Put Shorts ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short change ({an['fii_pro_call_short_d']:+,d}) lifted PCR to <b>{an['pcr_curr']:.3f}</b> ahead of {n_nifty.strftime('%a %b %d')} Nifty weekly &amp; {n_monthly.strftime('%a %b %d')} monthly expiry."
        wall_ta = f"<b>வலுவான ஆதரவுத் தளம்:</b> {html.escape(exp_ta)} நாளில் FII+Pro Put விற்பனை ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short மாற்றம் ({an['fii_pro_call_short_d']:+,d}) PCR-ஐ <b>{an['pcr_curr']:.3f}</b> ஆக உயர்த்தி கீழ்நிலை ஆதரவை வலுப்படுத்துகிறது."
        wall_ml = f"<b>ശക്തമായ താഴ്ന്ന പിന്തുണ:</b> {html.escape(exp_ml)} ദിനത്തിൽ FII+Pro Put വിൽപ്പന ({an['fii_pro_put_short_d']:+,d}) &amp; Call Short മാറ്റം ({an['fii_pro_call_short_d']:+,d}) PCR-നെ <b>{an['pcr_curr']:.3f}</b> ആയി ഉയർത്തി താഴ്ന്ന പിന്തുണ ശക്തിപ്പെടുത്തുന്നു."
    else:
        wall_en = f"<b>Overhead Call Wall &amp; Expiry Pressure:</b> On a {html.escape(exp_en)}, FII+Pro Call Shorts ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short change ({an['fii_pro_put_short_d']:+,d}) pulled PCR down to <b>{an['pcr_curr']:.3f}</b> ahead of {n_nifty.strftime('%a %b %d')} Nifty weekly &amp; {n_monthly.strftime('%a %b %d')} monthly expiry, capping rallies."
        wall_ta = f"<b>மேல்நிலை தடை &amp; காலாவதி அழுத்தம்:</b> {html.escape(exp_ta)} நாளில் FII+Pro Call விற்பனை ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short மாற்றம் ({an['fii_pro_put_short_d']:+,d}) PCR-ஐ <b>{an['pcr_curr']:.3f}</b> ஆகக் குறைத்து மேல்நிலைத் தடையை உருவாக்குகிறது."
        wall_ml = f"<b>മേൽനില തടസ്സവും എക്സ്പയറി സമ്മർദ്ദവും:</b> {html.escape(exp_ml)} ദിനത്തിൽ FII+Pro Call വിൽപ്പന ({an['fii_pro_call_short_d']:+,d}) &amp; Put Short മാറ്റം ({an['fii_pro_put_short_d']:+,d}) PCR-നെ <b>{an['pcr_curr']:.3f}</b> ആയി താഴ്ത്തി ഉയർച്ചയ്ക്ക് തടസ്സം സൃഷ്ടിക്കുന്നു."

    if an["fii_pro_idx_swing"] >= 0:
        tension_en = f"<b>Short-Covering Fuel:</b> FII Index Futures Long% remains at <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} gross shorts) while Clients swung <b>{cl_comb_d:+,d}</b> — sustained trade above resistance risks FII short covering."
        tension_ta = f"<b>Short-Covering வாய்ப்பு:</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) என்ற நிலையில் Client-கள் <b>{cl_comb_d:+,d}</b> மாறியுள்ளதால் தடைக்கு மேல் FII Short மூடல் வேகமெடுக்கலாம்."
        tension_ml = f"<b>Short-Covering സാധ്യത:</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) ആയതിനാലും Clients <b>{cl_comb_d:+,d}</b> മാറിയതിനാലും തടസ്സത്തിന് മുകളിൽ FII Short കവറിംഗ് വേഗത്തിലാകാം."
    else:
        tension_en = f"<b>Positioning Tension (Client Longs vs. FII Shorts):</b> FII Index Futures Long% slipped to <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} gross shorts) while Clients added <b>{cl_comb_d:+,d}</b> bullish bets — risks long liquidation if support cracks, while deeply short FIIs remain prone to bounces above resistance."
        tension_ta = f"<b>நிலைப்பாட்டு அழுத்தம் (Client Long vs FII Short):</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) ஆகக் குறைந்த நிலையில் Client-கள் <b>{cl_comb_d:+,d}</b> நேர்மறை நிலை சேர்த்துள்ளனர் — ஆதரவு உடைந்தால் Long வெளியேற்றம் ஏற்படலாம்; தடைக்கு மேல் மீண்டால் FII Short மூடல் வரலாம்."
        tension_ml = f"<b>നിലപാട് സമ്മർദ്ദം (Client Long vs FII Short):</b> FII Index Futures Long% <b>{fii_if['long_pct']:.2f}%</b> ({fii_if_short:,} Short) ആയി കുറഞ്ഞപ്പോൾ Clients <b>{cl_comb_d:+,d}</b> പോസിറ്റീവ് നില ചേർത്തു — പിന്തുണ തകർന്നാൽ Long വിൽപ്പനയ്ക്ക് സാധ്യത; തടസ്സത്തിന് മുകളിൽ തിരിച്ചുവന്നാൽ FII Short കവറിംഗ് ഉണ്ടാകാം."

    def build_idx_fut_rows(lang):
        out = []
        for p in PARTICIPANTS:
            r = idx_f["rows"][p]
            flow = r["flow"] if lang == "en" else (FLOW_TA[r["flow"]] if lang == "ta" else FLOW_ML[r["flow"]])
            out.append(
                f"<tr><td><b>{p}</b></td><td class='num'>{r['long']:,}</td><td class='num'>{r['short']:,}</td>"
                f"<td class='num {_num_cls(r['net'])}'><b>{r['net']:+,}</b></td>"
                f"<td class='num {_num_cls(r['d_long'])}'>{r['d_long']:+,}</td>"
                f"<td class='num {_num_cls(r['d_short'])}'>{r['d_short']:+,}</td>"
                f"<td class='num {_num_cls(r['d_net'])}'><b>{r['d_net']:+,}</b></td>"
                f"<td class='num'>{r['long_pct']:.2f}% ({r['prev_long_pct']:.2f}%)</td>"
                f"<td class='num'>{r['ls_ratio']:.2f}</td><td>{html.escape(flow)}</td></tr>"
            )
        return "\n".join(out)

    def build_full_seg_rows(lang):
        out = []
        for seg_name, _sn, _, _ in SEGMENTS:
            s = an["segments"][seg_name]
            out.append("<tbody style='break-inside:avoid; page-break-inside:avoid;'>")
            for i, p in enumerate(PARTICIPANTS):
                r = s["rows"][p]
                flow = r["flow"] if lang == "en" else (FLOW_TA[r["flow"]] if lang == "ta" else FLOW_ML[r["flow"]])
                seg_cell = (
                    f"<td rowspan='4' class='seg'><b>{seg_name}</b><br><span class='muted'>OI {s['tot_oi']:,}<br>({s['tot_pct']:+.2f}%)</span></td>"
                    if i == 0
                    else ""
                )
                out.append(
                    f"<tr>{seg_cell}<td><b>{p}</b></td>"
                    f"<td class='num {_num_cls(r['net'])}'>{r['net']:+,}</td>"
                    f"<td class='num {_num_cls(r['d_net'])}'><b>{r['d_net']:+,}</b></td>"
                    f"<td class='num'>{r['long_pct']:.2f}%</td>"
                    f"<td class='num'>{r['ls_ratio']:.2f}</td><td>{html.escape(flow)}</td></tr>"
                )
            out.append("</tbody>")
        return "\n".join(out)

    def build_scorecard_rows():
        out = []
        for p in PARTICIPANTS:
            s = sc[p]
            out.append(
                f"<tr><td><b>{p}</b></td>"
                f"<td class='num {_num_cls(s['d_idx_fut'])}'>{s['d_idx_fut']:+,}</td>"
                f"<td class='num {_num_cls(s['d_dir_idx_opt'])}'>{s['d_dir_idx_opt']:+,}</td>"
                f"<td class='num {_num_cls(s['d_comb_idx'])}'><b>{s['d_comb_idx']:+,}</b></td>"
                f"<td class='num {_num_cls(s['comb_idx'])}'>{s['comb_idx']:+,}</td>"
                f"<td class='num {_num_cls(s['d_stk_fut'])}'>{s['d_stk_fut']:+,}</td>"
                f"<td class='num {_num_cls(s['d_dir_stk_opt'])}'>{s['d_dir_stk_opt']:+,}</td></tr>"
            )
        return "\n".join(out)

    nf = opt3.compute_noise_filter(curr, prev, an, ctx, opt3_bundle=opt3_bundle)
    bias_cls = "badge-bull" if "Bullish" in nf["nf_bias_en"] else ("badge-bear" if ("Cautious" in nf["nf_bias_en"] or "Bearish" in nf["nf_bias_en"]) else "badge-neu")
    opt3_en_html = (
        opt3.build_option3_pdf_html("en", opt3_bundle["stk"], opt3_bundle["bhav"], opt3_bundle["fii"], opt3_bundle["bse"])
        if opt3_bundle
        else ""
    )
    opt3_ta_html = (
        opt3.build_option3_pdf_html("ta", opt3_bundle["stk"], opt3_bundle["bhav"], opt3_bundle["fii"], opt3_bundle["bse"])
        if opt3_bundle
        else ""
    )
    opt3_ml_html = (
        opt3.build_option3_pdf_html("ml", opt3_bundle["stk"], opt3_bundle["bhav"], opt3_bundle["fii"], opt3_bundle["bse"])
        if opt3_bundle
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>NSE &amp; BSE F&amp;O Participant-Wise OI — {c_date}</title>
<style>
  @page {{ size: A4; margin: 10mm 10mm 11mm 10mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "Nirmala UI", "Latha", "Kartika", Arial, sans-serif;
    font-size: 8.9pt;
    line-height: 1.34;
    color: #1a202c;
    margin: 0;
  }}
  .header {{
    background: linear-gradient(135deg, #0f172a, #1e3a5f);
    color: #fff;
    padding: 12px 15px;
    border-radius: 7px;
    margin-bottom: 10px;
  }}
  .header h1 {{ margin: 0 0 3px 0; font-size: 13.5pt; letter-spacing: 0.2px; }}
  .header .sub {{ font-size: 8.8pt; opacity: 0.92; }}
  .kpi-bar {{
    display: flex;
    gap: 8px;
    margin: 8px 0 10px 0;
  }}
  .kpi {{
    flex: 1;
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 9px;
  }}
  .kpi .lbl {{ font-size: 7.5pt; color: #475569; text-transform: uppercase; letter-spacing: 0.3px; }}
  .kpi .val {{ font-size: 10pt; font-weight: 700; margin-top: 2px; }}
  .badge-bull {{ background: #dcfce7; border-color: #16a34a; color: #166534; }}
  .badge-bear {{ background: #fee2e2; border-color: #dc2626; color: #991b1b; }}
  .badge-neu  {{ background: #fef9c3; border-color: #ca8a04; color: #854d0e; }}
  h2 {{
    font-size: 10.3pt;
    color: #0f172a;
    border-bottom: 1.5px solid #2563eb;
    padding-bottom: 2px;
    margin: 8px 0 4px 0;
    page-break-after: avoid;
  }}
  ul {{ margin: 3px 0 6px 16px; padding: 0; }}
  li {{ margin-bottom: 2.2px; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 8.1pt;
    margin: 4px 0 8px 0;
  }}
  th {{
    background: #e2e8f0;
    color: #0f172a;
    font-weight: 700;
    text-align: left;
    padding: 4px 5px;
    border: 1px solid #cbd5e1;
  }}
  td {{
    padding: 3.5px 5px;
    border: 1px solid #cbd5e1;
    vertical-align: middle;
  }}
  th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  td.seg {{ background: #f8fafc; }}
  .muted {{ color: #64748b; font-size: 7.4pt; }}
  .pos {{ color: #15803d; }}
  .neg {{ color: #b91c1c; }}
  .neu {{ color: #334155; }}
  .box {{
    background: #f8fafc;
    border-left: 3.5px solid #2563eb;
    padding: 7px 10px;
    border-radius: 4px;
    margin: 6px 0;
  }}
  .page-break {{ page-break-before: always; }}
  .footer {{
    margin-top: 8px;
    font-size: 7.4pt;
    color: #64748b;
    text-align: right;
    border-top: 1px solid #e2e8f0;
    padding-top: 4px;
  }}
</style>
</head>
<body>

<!-- ==================== ENGLISH SECTION ==================== -->
<div class="header">
  <h1>NSE F&amp;O Participant-Wise Open Interest Summary — {c_date} (vs. {p_date})</h1>
  <div class="sub">ENGLISH SECTION • Primary NSE Archives Verified • Full OI Positioning + Calculation-Based Summary</div>
</div>

<div class="kpi-bar">
  <div class="kpi {bias_cls}"><div class="lbl">8-Pt Filtered Bias ({next_str} | {nf['nf_score']:+d}/8)</div><div class="val">{nf['nf_bias_en']}</div></div>
  <div class="kpi"><div class="lbl">FII+Pro Swing (Eff / Raw)</div><div class="val {_num_cls(nf['eff_idx_swing'])}">{nf['eff_idx_swing']:+,} <span class="muted">(Raw {nf['raw_idx_swing']:+,})</span></div></div>
  <div class="kpi"><div class="lbl">Index OI PCR (1D)</div><div class="val">{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f} ({an['pcr_chg']:+.3f})</div></div>
  <div class="kpi"><div class="lbl">Noise Filter ({nf['regime_code']})</div><div class="val">w={nf['w_opt']:.2f}x | Churn {nf['fii_churn_pct']:.0f}% | Eff {nf['opt_eff_pct']:.1f}%</div></div>
</div>

<h2>1. Source Validation, Expiry &amp; Cash-Market Context</h2>
<ul>
  <li><b>Source:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); banners &amp; trailing commas stripped; internal dates verified.</li>
  <li>{summarize_recon_en(c_date, an['rec_curr'])} | {summarize_recon_en(p_date, an['rec_prev'])}</li>
  <li><b>Expiry Cadence:</b> {c_date} = <b>{html.escape(exp_en)}</b> (Prior {p_date}: {html.escape(p_exp_en)}; Next: Nifty weekly {n_nifty.strftime('%b %d')}, Sensex weekly {n_sensex.strftime('%b %d')}, Monthly {n_monthly.strftime('%b %d')}).{extra_exp_en}</li>
  <li><b>Cash Flows:</b> {cash_en}</li>
</ul>

<h2>2. Index Futures Net &amp; 1D Change (Total OI: {idx_f['tot_oi']:,} | 1D Δ: {idx_f['tot_chg']:+,} / {idx_f['tot_pct']:+.2f}%)</h2>
<table>
  <thead><tr><th>Participant</th><th class="num">Long</th><th class="num">Short</th><th class="num">Net OI</th><th class="num">1D ΔL</th><th class="num">1D ΔS</th><th class="num">1D ΔNet</th><th class="num">Long% (Prev)</th><th class="num">L:S</th><th>Classification</th></tr></thead>
  <tbody>{build_idx_fut_rows('en')}</tbody>
</table>

<h2>3. Full Segment Net Positioning ({c_date} vs. {p_date})</h2>
<table>
  <thead><tr><th>Segment</th><th>Part</th><th class="num">Net OI</th><th class="num">1D ΔNet</th><th class="num">Long%</th><th class="num">L:S</th><th>Flow Classification</th></tr></thead>
  {build_full_seg_rows('en')}
</table>

<h2>4. Institutional Read (3-Bullet Summary)</h2>
<ul>
  <li><b>FII Futures / Options Skew:</b> Index Futures net {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {fii_if['flow']}); Stock Futures {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Calls {fii_ic['net']:+,d} ({fii_ic['d_net']:+,d}) vs. Puts {fii_ip['net']:+,d} ({fii_ip['d_net']:+,d}) → directional Index Options skew {sc['FII']['dir_idx_opt']:+,d} (<b>1D swing {sc['FII']['d_dir_idx_opt']:+,d}</b>).</li>
  <li><b>Pro vs. Client Divergence:</b> <b>Pro</b> Index Options swing <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> (Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) vs. <b>Client</b> at <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> (Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}).</li>
  <li><b>Next-Session Opening Context ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_en}</li>
</ul>

<h2>5. Calculation-Based Summary — Directional Scorecard &amp; Bottom-Line Bias</h2>
<table>
  <thead><tr><th>Participant</th><th class="num">1D Δ IdxFut</th><th class="num">1D Δ IdxOpt (Dir)</th><th class="num">1D CombIdx Swing</th><th class="num">Current Idx Stance</th><th class="num">1D Δ StkFut</th><th class="num">1D Δ StkOpt (Dir)</th></tr></thead>
  <tbody>{build_scorecard_rows()}</tbody>
</table>
<div class="box">
  <ul>
    <li><b>8-Pt Noise-Filtered Bias ({next_str}):</b> <b>{nf['nf_bias_en']}</b> — Score <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>) <span class="muted">(Raw 4-Pt: {nf['raw_bias_en']})</span></li>
    <li><b>Expiry / Non-Expiry Noise Control:</b> <b>{html.escape(nf['regime_en'])}</b> — Eff Swing <b>{nf['eff_idx_swing']:+,d}</b> vs Raw {nf['raw_idx_swing']:+,d} (thr ±{nf['swing_thr']:,}) | {html.escape(nf['flags_en'])}.</li>
    <li><b>Cash + F&amp;O Alignment:</b> {cash_align_en}</li>
    <li>{wall_en}</li>
    <li>{tension_en}</li>
    <li><b>Key Levels &amp; Approach:</b> {outlook_en}</li>
    <li><b>Risk / Invalidation:</b> {risk_en}</li>
  </ul>
</div>
{opt3_en_html}

<!-- ==================== TAMIL SECTION ==================== -->
<div class="page-break"></div>
<div class="header">
  <h1>NSE F&amp;O பங்கேற்பாளர் வாரியான OI சுருக்கம் — {c_date} (vs. {p_date})</h1>
  <div class="sub">தமிழ் பகுதி (TAMIL SECTION) • முதன்மை NSE தரவு சரிபார்க்கப்பட்டது • முழு அறிக்கை + கணக்கீட்டு சுருக்கம்</div>
</div>

<div class="kpi-bar">
  <div class="kpi {bias_cls}"><div class="lbl">8-புள்ளி வடிகட்டிய போக்கு ({next_str} | {nf['nf_score']:+d}/8)</div><div class="val">{nf['nf_bias_ta']}</div></div>
  <div class="kpi"><div class="lbl">FII+Pro மாற்றம் (Eff / மூல)</div><div class="val {_num_cls(nf['eff_idx_swing'])}">{nf['eff_idx_swing']:+,} <span class="muted">({nf['raw_idx_swing']:+,})</span></div></div>
  <div class="kpi"><div class="lbl">Index OI PCR (1D)</div><div class="val">{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f} ({an['pcr_chg']:+.3f})</div></div>
  <div class="kpi"><div class="lbl">Noise Filter ({nf['regime_code']})</div><div class="val">w={nf['w_opt']:.2f}x | Churn {nf['fii_churn_pct']:.0f}% | Eff {nf['opt_eff_pct']:.1f}%</div></div>
</div>

<h2>1. தரவு சரிபார்ப்பு, காலாவதி சூழல் &amp; ரொக்கச் சந்தை</h2>
<ul>
  <li><b>ஆதாரம்:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); தேதிகள் உறுதிப்படுத்தப்பட்டன.</li>
  <li>{summarize_recon_ta(c_date, an['rec_curr'])} | {summarize_recon_ta(p_date, an['rec_prev'])}</li>
  <li><b>காலாவதி சூழல்:</b> {c_date} = <b>{html.escape(exp_ta)}</b> (முந்தைய நாள்: {html.escape(p_exp_ta)}; அடுத்து: Nifty வாராந்திரம் {n_nifty.strftime('%b %d')}, Sensex {n_sensex.strftime('%b %d')}, மாதாந்திரம் {n_monthly.strftime('%b %d')}).{extra_exp_ta}</li>
  <li><b>ரொக்கச் சந்தை:</b> {cash_ta}</li>
</ul>

<h2>2. Index Futures நிகர நிலை &amp; 1-நாள் மாற்றம் (மொத்த OI: {idx_f['tot_oi']:,} | 1D Δ: {idx_f['tot_chg']:+,} / {idx_f['tot_pct']:+.2f}%)</h2>
<table>
  <thead><tr><th>பங்கேற்பாளர்</th><th class="num">Long</th><th class="num">Short</th><th class="num">நிகர OI</th><th class="num">1D ΔL</th><th class="num">1D ΔS</th><th class="num">1D ΔNet</th><th class="num">Long% (முன்)</th><th class="num">L:S</th><th>செயல்பாடு</th></tr></thead>
  <tbody>{build_idx_fut_rows('ta')}</tbody>
</table>

<h2>3. அனைத்துப் பிரிவு நிகர நிலைப்பாடு ({c_date} vs {p_date})</h2>
<table>
  <thead><tr><th>பிரிவு</th><th>பங்கேற்பாளர்</th><th class="num">நிகர OI</th><th class="num">1D ΔNet</th><th class="num">Long%</th><th class="num">L:S</th><th>செயல்பாட்டு வகைப்பாடு</th></tr></thead>
  {build_full_seg_rows('ta')}
</table>

<h2>4. நிறுவன நிலைப்பாட்டுப் பார்வை (3-புள்ளி சுருக்கம்)</h2>
<ul>
  <li><b>FII Futures / Options சாய்வு:</b> Index Futures நிகரம் {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {FLOW_TA[fii_if['flow']]}); Stock Futures {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Calls {fii_ic['net']:+,d} ({fii_ic['d_net']:+,d}) vs Puts {fii_ip['net']:+,d} ({fii_ip['d_net']:+,d}) → Index Options திசை சாய்வு {sc['FII']['dir_idx_opt']:+,d} (<b>1D மாற்றம் {sc['FII']['d_dir_idx_opt']:+,d}</b>).</li>
  <li><b>Pro vs Client முரண்பாடு:</b> <b>Pro</b> Index Options மாற்றம் <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> (Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) என்ற நிலையில், <b>Client</b> நேர்எதிராக <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> (Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}) செயல்பட்டனர்.</li>
  <li><b>அடுத்த அமர்வு தொடக்கச் சூழல் ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_ta}</li>
</ul>

<h2>5. கணக்கீட்டு அடிப்படையிலான சுருக்கம் &amp; இறுதிப் பார்வை</h2>
<table>
  <thead><tr><th>பங்கேற்பாளர்</th><th class="num">1D IdxFut</th><th class="num">1D IdxOpt</th><th class="num">1D CombIdx</th><th class="num">தற்போதைய நிலை</th><th class="num">1D StkFut</th><th class="num">1D StkOpt</th></tr></thead>
  <tbody>{build_scorecard_rows()}</tbody>
</table>
<div class="box">
  <ul>
    <li><b>8-புள்ளி வடிகட்டிய போக்கு ({next_str}):</b> <b>{nf['nf_bias_ta']}</b> — மதிப்பெண் <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>) <span class="muted">(மூல 4-புள்ளி: {nf['raw_bias_ta']})</span></li>
    <li><b>காலாவதி / சத்த வடிகட்டி (Noise Filter):</b> <b>{html.escape(nf['regime_ta'])}</b> — வடிகட்டிய மாற்றம் <b>{nf['eff_idx_swing']:+,d}</b> vs மூல {nf['raw_idx_swing']:+,d} | {html.escape(nf['flags_ta'])}.</li>
    <li><b>ரொக்க + F&amp;O ஒத்திசைவு:</b> {cash_align_ta}</li>
    <li>{wall_ta}</li>
    <li>{tension_ta}</li>
    <li><b>முக்கிய நிலைகள்:</b> {outlook_ta}</li>
    <li><b>எச்சரிக்கை / அபாய நிலை:</b> {risk_ta}</li>
  </ul>
</div>
{opt3_ta_html}

<!-- ==================== MALAYALAM SECTION ==================== -->
<div class="page-break"></div>
<div class="header">
  <h1>NSE F&amp;O പങ്കാളി തിരിച്ചുള്ള OI സംഗ്രഹം — {c_date} (vs. {p_date})</h1>
  <div class="sub">മലയാളം വിഭാഗം (MALAYALAM SECTION) • NSE &amp; BSE ഔദ്യോഗിക ഡാറ്റ • പൂർണ്ണ റിപ്പോർട്ട് + കണക്കുകൂട്ടൽ സംഗ്രഹം</div>
</div>

<div class="kpi-bar">
  <div class="kpi {bias_cls}"><div class="lbl">8-പോയിന്റ് ഫിൽട്ടർ ({next_str} | {nf['nf_score']:+d}/8)</div><div class="val">{nf['nf_bias_ml']}</div></div>
  <div class="kpi"><div class="lbl">FII+Pro മാറ്റം (Eff / റോ)</div><div class="val {_num_cls(nf['eff_idx_swing'])}">{nf['eff_idx_swing']:+,} <span class="muted">({nf['raw_idx_swing']:+,})</span></div></div>
  <div class="kpi"><div class="lbl">Index OI PCR (1D)</div><div class="val">{an['pcr_prev']:.3f} → {an['pcr_curr']:.3f} ({an['pcr_chg']:+.3f})</div></div>
  <div class="kpi"><div class="lbl">Noise Filter ({nf['regime_code']})</div><div class="val">w={nf['w_opt']:.2f}x | Churn {nf['fii_churn_pct']:.0f}% | Eff {nf['opt_eff_pct']:.1f}%</div></div>
</div>

<h2>1. ഡാറ്റ പരിശോധന, എക്സ്പയറി &amp; ക്യാഷ് മാർക്കറ്റ്</h2>
<ul>
  <li><b>ഉറവിടം:</b> NSE Archives (<code>{curr['filename']}</code> &amp; <code>{prev['filename']}</code>); തീയതികൾ സ്ഥിരീകരിച്ചു.</li>
  <li>{summarize_recon_ml(c_date, an['rec_curr'])} | {summarize_recon_ml(p_date, an['rec_prev'])}</li>
  <li><b>എക്സ്പയറി:</b> {c_date} = <b>{html.escape(exp_ml)}</b> (മുൻ ദിവസം: {html.escape(p_exp_ml)}; അടുത്തത്: Nifty പ്രതിവാരം {n_nifty.strftime('%b %d')}, Sensex {n_sensex.strftime('%b %d')}, പ്രതിമാസം {n_monthly.strftime('%b %d')}).{extra_exp_ml}</li>
  <li><b>ക്യാഷ് മാർക്കറ്റ്:</b> {cash_ml}</li>
</ul>

<h2>2. Index Futures നെറ്റ് നില &amp; 1-ദിവസ മാറ്റം (ആകെ OI: {idx_f['tot_oi']:,} | 1D Δ: {idx_f['tot_chg']:+,} / {idx_f['tot_pct']:+.2f}%)</h2>
<table>
  <thead><tr><th>പങ്കാളി</th><th class="num">Long</th><th class="num">Short</th><th class="num">നെറ്റ് OI</th><th class="num">1D ΔL</th><th class="num">1D ΔS</th><th class="num">1D ΔNet</th><th class="num">Long% (മുൻ)</th><th class="num">L:S</th><th>പ്രവർത്തനം</th></tr></thead>
  <tbody>{build_idx_fut_rows('ml')}</tbody>
</table>

<h2>3. എല്ലാ വിഭാഗങ്ങളിലെയും നെറ്റ് നില ({c_date} vs {p_date})</h2>
<table>
  <thead><tr><th>വിഭാഗം</th><th>പങ്കാളി</th><th class="num">നെറ്റ് OI</th><th class="num">1D ΔNet</th><th class="num">Long%</th><th class="num">L:S</th><th>പ്രവർത്തന വർഗ്ഗീകരണം</th></tr></thead>
  {build_full_seg_rows('ml')}
</table>

<h2>4. ഇൻസ്റ്റിറ്റ്യൂഷണൽ വിലയിരുത്തൽ (3-പോയിന്റ് സംഗ്രഹം)</h2>
<ul>
  <li><b>FII Futures / Options ചായ്വ്:</b> Index Futures നെറ്റ് {fii_if['net']:+,d} (Long {fii_if['long_pct']:.2f}%, L:S {fii_if['ls_ratio']:.2f}; 1D {fii_if['d_net']:+,d}: {FLOW_ML[fii_if['flow']]}); Stock Futures {fii_sf['net']:+,d} (1D {fii_sf['d_net']:+,d}); Index Calls {fii_ic['net']:+,d} ({fii_ic['d_net']:+,d}) vs Puts {fii_ip['net']:+,d} ({fii_ip['d_net']:+,d}) → Index Options ദിശാ ചായ്വ് {sc['FII']['dir_idx_opt']:+,d} (<b>1D മാറ്റം {sc['FII']['d_dir_idx_opt']:+,d}</b>).</li>
  <li><b>Pro vs Client വ്യത്യാസം:</b> <b>Pro</b> Index Options മാറ്റം <b>{sc['Pro']['d_dir_idx_opt']:+,d}</b> (Calls {pro_ic['d_net']:+,d} → {pro_ic['net']:+,d}; Puts {pro_ip['d_net']:+,d} → {pro_ip['net']:+,d}; Idx Fut {pro_if['d_net']:+,d}) ആയപ്പോൾ, <b>Client</b> നേരെ വിപരീതമായി <b>{sc['Client']['d_dir_idx_opt']:+,d}</b> (Calls {cl_ic['d_net']:+,d} → {cl_ic['net']:+,d}; Puts {cl_ip['d_net']:+,d} → {cl_ip['net']:+,d}; Idx Fut {cl_if['d_net']:+,d}) നീങ്ങി.</li>
  <li><b>അടുത്ത സെഷൻ തുടക്ക സൂചന ({next_str} — Nifty 50, Bank Nifty, Sensex):</b> {outlook_ml}</li>
</ul>

<h2>5. കണക്കുകൂട്ടൽ അടിസ്ഥാനമാക്കിയുള്ള സംഗ്രഹവും അന്തിമ വിലയിരുത്തലും</h2>
<table>
  <thead><tr><th>പങ്കാളി</th><th class="num">1D IdxFut</th><th class="num">1D IdxOpt</th><th class="num">1D CombIdx</th><th class="num">നിലവിലെ നില</th><th class="num">1D StkFut</th><th class="num">1D StkOpt</th></tr></thead>
  <tbody>{build_scorecard_rows()}</tbody>
</table>
<div class="box">
  <ul>
    <li><b>8-പോയിന്റ് ഫിൽട്ടർ പ്രവണത ({next_str}):</b> <b>{nf['nf_bias_ml']}</b> — സ്കോർ <b>{nf['nf_score']:+d}/{nf['nf_max']}</b> (<code>{nf['pts_str']}</code>) <span class="muted">(റോ 4-പോയിന്റ്: {nf['raw_bias_ml']})</span></li>
    <li><b>എക്സ്പയറി / നോയ്സ് ഫിൽട്ടർ (Noise Filter):</b> <b>{html.escape(nf['regime_ml'])}</b> — ഫിൽട്ടർ ചെയ്ത മാറ്റം <b>{nf['eff_idx_swing']:+,d}</b> vs റോ {nf['raw_idx_swing']:+,d} | {html.escape(nf['flags_ml'])}.</li>
    <li><b>ക്യാഷ് + F&amp;O യോജിപ്പ്:</b> {cash_align_ml}</li>
    <li>{wall_ml}</li>
    <li>{tension_ml}</li>
    <li><b>പ്രധാന ലെവലുകൾ:</b> {outlook_ml}</li>
    <li><b>ജാഗ്രത / റിസ്ക് നില:</b> {risk_ml}</li>
  </ul>
</div>
{opt3_ml_html}

<div class="footer">Generated automatically from NSE &amp; BSE Official EOD Derivatives Data • English + தமிழ் + മലയാളം Trilingual Copy</div>
</body>
</html>"""


def generate_bilingual_pdf(curr, prev, an, ctx, pdf_path: Path, opt3_bundle=None):
    browser = find_chromium_browser()
    pdf_path = pdf_path.resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    html_text = build_bilingual_pdf_html(curr, prev, an, ctx, opt3_bundle=opt3_bundle)
    with tempfile.TemporaryDirectory(prefix="nse_oi_pdf_") as td:
        html_file = Path(td) / "report.html"
        html_file.write_text(html_text, encoding="utf-8")
        profile_dir = Path(td) / "edge_profile"
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={pdf_path}",
            html_file.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90, env={k:v for k,v in os.environ.items() if not k.upper().endswith(("_TOKEN","_API_KEY","_CHAT_ID","_BOT_ID","_SECRET","_PASSWORD"))})
        if res.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            raise RuntimeError(f"PDF generation failed (rc={res.returncode}): {res.stderr.strip()}")
    return pdf_path


# ---------------------------------------------------------------------------
# Telegram delivery
# ---------------------------------------------------------------------------
def get_env_value(name):
    val = os.environ.get(name)
    if val and val.strip():
        return val.strip()
    if winreg is not None:
        for root, subkey in [
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        ]:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    v, _ = winreg.QueryValueEx(key, name)
                    if v and str(v).strip():
                        return str(v).strip()
            except OSError:
                pass
    return None


def expected_identity():
    # Never read a runner's local Windows settings for a hosted Actions job.
    if os.getenv("GITHUB_ACTIONS"):
        chat = os.getenv("TELEGRAM_CHAT_ID")
        bot = os.getenv("TELEGRAM_BOT_ID")
    else:
        chat = get_env_value("NSE_OI_CHAT_ID") or get_env_value("TELEGRAM_CHAT_ID")
        bot = get_env_value("NSE_OI_BOT_ID") or get_env_value("TELEGRAM_BOT_ID")
    if not re.fullmatch(r"-[0-9]+", chat or "") or not re.fullmatch(r"[0-9]+", bot or ""):
        raise RuntimeError("Missing or invalid Telegram destination or bot identity.")
    return chat, int(bot)


def bot_token():
    if os.getenv("GITHUB_ACTIONS"):
        if os.getenv("GITHUB_EVENT_NAME") not in ("schedule", "workflow_dispatch") or os.getenv("GITHUB_REF") != "refs/heads/main":
            raise RuntimeError("Telegram disabled for this event or branch.")
        token = os.getenv("TELEGRAM_BOT_TOKEN")
    else:
        token = get_env_value("TELEGRAM_BOT_TOKEN") or get_env_value("TG_BOT_TOKEN")
    if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]{30,}", token or ""):
        raise RuntimeError("Missing or invalid Telegram credential.")
    if token.split(":", 1)[0] != str(expected_identity()[1]):
        raise RuntimeError("Unexpected Telegram bot identity.")
    return token


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Rejected(RuntimeError):
    """Explicit Telegram rejection. A later scheduled retry is safe."""


class Migrated(Rejected):
    def __init__(self, target):
        self.target = str(target)
        super().__init__('Telegram reported a group migration')


def _telegram_post(req, timeout):
    # Never log request URLs, response bodies, or transport exceptions.
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=timeout) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        if not isinstance(result, dict) or not result.get("ok"):
            raise RuntimeError()
        return result
    except urllib.error.HTTPError as exc:
        if exc.code in (400,401,403,404,413,429):
            reason = 'unclassified'
            try:
                error = json.loads(exc.read(8192))
                desc = error.get('description','').lower()
                for hint in ('migrated','upgraded','not enough rights','chat not found',
                             'message is too long','message text is empty',"can't parse entities",
                             'topic closed','topic_closed','bot was kicked','write forbidden',
                             'not allowed','not a member','not enough permissions','too many requests'):
                    if hint in desc:
                        reason = hint
                        break
                target=error.get('parameters',{}).get('migrate_to_chat_id')
                if exc.code==400 and type(target) is int and target<0:
                    raise Migrated(target) from None
            except (OSError,ValueError,AttributeError):
                pass
            raise Rejected(f"Telegram rejected request (HTTP {exc.code}, {reason}).") from None
        raise RuntimeError(f"Telegram HTTP {exc.code}. Check delivery before retrying.") from None
    except Exception:
        raise RuntimeError("Telegram request failed. Check delivery before retrying.") from None


def tg_call(token, method, payload):
    url = f"https://api.telegram.org/bot{token}/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return _telegram_post(req, 20)


def verify_fii_bot(token, chat_id):
    if str(chat_id) != expected_identity()[0]:
        raise RuntimeError("This report is configured for Fii data only.")
    me = tg_call(token, "getMe", {}).get("result", {})
    if not me.get("is_bot") or me.get("id") != expected_identity()[1]:
        raise RuntimeError("Unexpected bot. No report sent.")
    group = tg_call(token, "getChat", {"chat_id": str(chat_id)}).get("result", {})
    if str(group.get("id")) != str(chat_id) or group.get("title", "").strip().casefold() != "fii data":
        raise RuntimeError("Unexpected Telegram group. No report sent.")
    return me["first_name"], group["title"]


def verify_fii_receipt(sent, chat_id):
    if (sent.get("from", {}).get("id") != expected_identity()[1]
            or str(sent.get("chat", {}).get("id")) != str(chat_id)
            or not sent.get("message_id")):
        raise RuntimeError("Delivery unconfirmed. Check Telegram before retrying.")


def send_messages(messages, chat_id_override=None):
    token = bot_token()
    chat_id = (
        chat_id_override
        or get_env_value("TELEGRAM_CHAT_ID")
        or get_env_value("TG_CHAT_ID")
        or expected_identity()[0]
    )
    verify_fii_bot(token, chat_id)
    results = []
    for i, m in enumerate(messages, 1):
        if len(m) > 4096:
            raise ValueError(f"Telegram message {i}/{len(messages)} exceeds 4096 chars ({len(m)})")
        res = tg_call(
            token,
            "sendMessage",
            {"chat_id": str(chat_id), "text": m, "parse_mode": "HTML"},
        )
        if not res.get("ok"):
            raise RuntimeError(f"Telegram sendMessage failed on part {i}: {res}")
        sent = res["result"]
        verify_fii_receipt(sent, chat_id)
        chat = sent.get("chat", {})
        title = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
        results.append((i, len(messages), sent.get("message_id"), str(chat.get("id", chat_id)), title))
    return results


def tg_upload_document(token, chat_id, file_path: Path, caption: str):
    boundary = f"----AgyBoundary{uuid.uuid4().hex}"
    if any(ch in file_path.name for ch in (chr(34), chr(10), chr(13))):
        raise ValueError("Invalid upload filename.")
    file_bytes = file_path.read_bytes()
    parts = []
    for name, val in [
        ("chat_id", str(chat_id)),
        ("caption", caption),
        ("parse_mode", "HTML"),
    ]:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{val}\r\n"
        )
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if file_path.suffix == ".xlsx" else "application/pdf"
    header = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document"; filename="{file_path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    )
    body = (
        "".join(parts).encode("utf-8")
        + header.encode("utf-8")
        + file_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    url = f"https://api.telegram.org/bot{token}/sendDocument"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    return _telegram_post(req, 30)


def send_document_to_telegram(file_path: Path, caption: str, chat_id_override=None):
    token = bot_token()
    chat_id = (
        chat_id_override
        or get_env_value("TELEGRAM_CHAT_ID")
        or get_env_value("TG_CHAT_ID")
        or expected_identity()[0]
    )
    verify_fii_bot(token, chat_id)
    res = tg_upload_document(token, chat_id, file_path, caption)
    if not res.get("ok"):
        raise RuntimeError(f"Telegram sendDocument failed: {res}")
    sent = res["result"]
    verify_fii_receipt(sent, chat_id)
    if not sent.get("document"):
        raise RuntimeError("Missing document receipt. Check Telegram before retrying.")
    chat = sent.get("chat", {})
    title = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
    return sent.get("message_id"), str(chat.get("id", chat_id)), title


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Compute NSE/BSE F&O Participant-wise OI + Stock Opts + Bank Nifty + Sensex + bilingual PDF and auto-send to Telegram."
    )
    parser.add_argument("--curr-csv", help="Path to latest completed trading session NSE OI CSV")
    parser.add_argument("--prev-csv", help="Path to prior completed trading session NSE OI CSV")
    parser.add_argument("--nse-bhav-curr", default=None, help="Path to latest NSE F&O UDiFF Bhavcopy (.csv.zip)")
    parser.add_argument("--nse-bhav-prev", default=None, help="Path to prior NSE F&O UDiFF Bhavcopy (.csv.zip)")
    parser.add_argument("--bse-bhav-curr", default=None, help="Path to latest BSE F&O UDiFF Bhavcopy (.CSV/.zip)")
    parser.add_argument("--bse-bhav-prev", default=None, help="Path to prior BSE F&O UDiFF Bhavcopy (.CSV/.zip)")
    parser.add_argument("--fii-stats-curr", default=None, help="Path to latest NSE fii_stats_DD-MMM-YYYY.xls")
    parser.add_argument("--fii-stats-prev", default=None, help="Path to prior NSE fii_stats_DD-MMM-YYYY.xls")
    parser.add_argument("--bse-part-json", default=None, help="Path to BSE 4-participant OI JSON (from BSE Market Disclosures)")
    parser.add_argument(
        "--auto-fetch",
        action="store_true",
        help="Automatically fetch the latest 2 fully published trading sessions (respects 18:00 IST guard)",
    )
    parser.add_argument(
        "--target-date",
        default=None,
        help="Optional explicit latest date (DDMMYYYY) when using --auto-fetch",
    )
    parser.add_argument(
        "--allow-today",
        action="store_true",
        help="Allow fetching today's date before 18:00 IST (default: False — strictly published-only)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Directory to save downloaded CSVs and generated PDF",
    )
    parser.add_argument(
        "--context-json",
        default=None,
        help="Optional JSON file with cash flows, index closes, expiry notes, and outlook",
    )
    parser.add_argument("--chat-id", default=None, help="Must match the configured Telegram group")
    parser.add_argument("--parts", default=None, help="Optional comma-separated 1-based part numbers to send (e.g., 4,8)")
    parser.add_argument("--pdf-out", default=None, help="Optional output path for the bilingual English+Tamil PDF")
    parser.add_argument("--only-pdf", action="store_true", help="Send only the bilingual PDF document to Telegram")
    parser.add_argument("--no-pdf", action="store_true", help="Skip bilingual PDF generation/sending")
    parser.add_argument("--no-send", action="store_true", help="Compute and validate without sending to Telegram")
    parser.add_argument("--print-draft", action="store_true", help="Print the Telegram message drafts")
    parser.add_argument("--bundle-dir", help="Generate pre-trade PDF, guide and Excel calculator")
    args = parser.parse_args()

    comp_files = {}
    if args.auto_fetch:
        out_dir = Path(args.out_dir) if args.out_dir else Path(tempfile.mkdtemp(prefix="nse_oi_"))
        start_dt = (
            datetime.datetime.strptime(args.target_date, "%d%m%Y").date()
            if args.target_date
            else None
        )
        curr_path, prev_path = auto_fetch_latest_two(out_dir, start_date=start_dt, allow_today=args.allow_today)
        if start_dt and parse_nse_oi_csv(curr_path)["report_date"] != start_dt:
            raise RuntimeError("No published report for requested date. Refusing fallback.")
        print(f"FETCHED_CSVS: curr={curr_path} prev={prev_path}")
    else:
        if not args.curr_csv or not args.prev_csv:
            parser.error("Provide --curr-csv and --prev-csv, or pass --auto-fetch")
        curr_path, prev_path = Path(args.curr_csv), Path(args.prev_csv)
        out_dir = Path(args.out_dir) if args.out_dir else curr_path.parent

    ctx = {}
    if args.context_json:
        ctx = json.loads(Path(args.context_json).read_text(encoding="utf-8"))

    curr = parse_nse_oi_csv(curr_path)
    prev = parse_nse_oi_csv(prev_path)
    if args.auto_fetch and start_dt:
        for p, entry in [(curr_path,curr),(prev_path,prev)]:
            if p.name != entry['report_date'].strftime('fao_participant_oi_%d%m%Y.csv'):
                raise RuntimeError("Archive date mismatch")
        if prev['report_date'] >= start_dt:
            raise RuntimeError("Invalid previous session")
    if args.auto_fetch:
        comp_files = opt3.auto_fetch_companion_files(curr["report_date"], prev["report_date"], out_dir,
            Path(args.fii_stats_curr) if args.fii_stats_curr else None)

    an = compute_analytics(curr, prev)

    # Option 3 Extended Analytics (Stock Options + Bhavcopy Indices + FII Stats + BSE 4-Part)
    nse_bhav_c = Path(args.nse_bhav_curr) if args.nse_bhav_curr else comp_files.get("nse_bhav_curr")
    nse_bhav_p = Path(args.nse_bhav_prev) if args.nse_bhav_prev else comp_files.get("nse_bhav_prev")
    bse_bhav_c = Path(args.bse_bhav_curr) if args.bse_bhav_curr else comp_files.get("bse_bhav_curr")
    bse_bhav_p = Path(args.bse_bhav_prev) if args.bse_bhav_prev else comp_files.get("bse_bhav_prev")
    fii_xls_c = Path(args.fii_stats_curr) if args.fii_stats_curr else comp_files.get("fii_stats_curr")
    fii_xls_p = Path(args.fii_stats_prev) if args.fii_stats_prev else comp_files.get("fii_stats_prev")
    if args.auto_fetch:
        import publication
        publication.check_file(fii_xls_c, curr["report_date"])
        publication.check_file(fii_xls_p, prev["report_date"])
    bse_part_p = Path(args.bse_part_json) if args.bse_part_json else None

    stk_blk = opt3.compute_stock_options_block(curr, prev, an)
    bhav_blk = opt3.compute_bhavcopy_indices(nse_bhav_c, nse_bhav_p, bse_bhav_c, bse_bhav_p)
    if args.auto_fetch and start_dt:
        if not all([nse_bhav_c, nse_bhav_p, fii_xls_c, fii_xls_p]):
            raise RuntimeError("Missing NSE companion report. No scored PDF.")
        for file, session in [(nse_bhav_c, curr), (nse_bhav_p, prev)]:
            rows = opt3.read_udiff_rows(file)
            for sym in ("NIFTY", "BANKNIFTY"):
                if not opt3.analyze_udiff_symbol(rows, sym):
                    raise RuntimeError("Missing live NSE expiry.")
            if {row["TradDt"].strip() for row in rows} != {session["report_date"].isoformat()}:
                raise RuntimeError("NSE bhavcopy date mismatch.")
    fii_blk = opt3.parse_fii_stats_pair(fii_xls_c, fii_xls_p)
    bse_blk = opt3.compute_bse_participant_block(bse_part_p)
    opt3_bundle = {"stk": stk_blk, "bhav": bhav_blk, "fii": fii_blk, "bse": bse_blk}

    base_msgs = build_telegram_messages(curr, prev, an, ctx, opt3_bundle=opt3_bundle)
    en_opt3_msg, ta_opt3_msg, ml_opt3_msg = opt3.build_option3_telegram_parts(curr, prev, stk_blk, bhav_blk, fii_blk, bse_blk)
    en_parts = [m.replace("Part 1/3", "Part 1/4").replace("Part 2/3", "Part 2/4").replace("Part 3/3", "Part 3/4") for m in base_msgs[:3]] + [en_opt3_msg]
    ta_parts = [m.replace("பகுதி 1/3", "பகுதி 1/4").replace("பகுதி 2/3", "பகுதி 2/4").replace("பகுதி 3/3", "பகுதி 3/4") for m in base_msgs[3:6]] + [ta_opt3_msg]
    ml_parts = base_msgs[6:9] + [ml_opt3_msg]
    messages = en_parts + ta_parts + ml_parts
    if args.bundle_dir:
        import market_context, delivery
        for offset,label in enumerate(('Next session','அடுத்த வர்த்தக நாள்','അടുത്ത വ്യാപാര ദിവസം')):
            messages[4*offset] += '\n' + market_context.line(ctx) + '\n' + label + ' ' + ctx.get('next_session','—')
            table = ctx.get('bse_table_2') or {}
            if table.get('date') == curr['report_date'].isoformat():
                rows = ['BSE Table 2     Fut        CE        PE']
                for group in ('FII','DII','Pro','Client'):
                    values = [table[group][k+'l']-table[group][k+'s'] for k in ('fut_idx_','opt_idx_c','opt_idx_p')]
                    rows.append(f'{group:7}' + ''.join(f'{v:10,d}' for v in values))
                messages[4*offset+3] += '\n<pre>' + '\n'.join(rows) + '</pre>'
        messages = delivery.prepare(messages)

    nf_main = opt3.compute_noise_filter(curr, prev, an, ctx, opt3_bundle=opt3_bundle)
    print(
        f"VERIFIED: curr={curr['report_date_str']} (clean={an['rec_curr']['clean']}) | "
        f"prev={prev['report_date_str']} (clean={an['rec_prev']['clean']}) | "
        f"IdxPCR={an['pcr_prev']:.3f}->{an['pcr_curr']:.3f} ({an['pcr_chg']:+.3f}) | "
        f"StkPCR={stk_blk['pcr_prev']:.3f}->{stk_blk['pcr_curr']:.3f} | "
        f"FII+Pro_Idx=Raw {an['fii_pro_idx_swing']:+,d}/Eff {nf_main['eff_idx_swing']:+,d} | "
        f"Regime={nf_main['regime_code']} (w={nf_main['w_opt']:.2f}x, Churn={nf_main['fii_churn_pct']:.1f}%, OptEff={nf_main['opt_eff_pct']:.1f}%) | "
        f"8Pt={nf_main['nf_score']:+d}/8 ({nf_main['pts_str']}) | "
        f"NF_Bias={nf_main['nf_bias_en']} (Raw={nf_main['raw_bias_en']})"
    )
    for i, m in enumerate(messages, 1):
        print(f"PART_{i}_LEN: {len(m)}/4096")
        if len(m) > 4096:
            raise ValueError(f"Part {i} exceeds Telegram 4096-char limit ({len(m)})")
        if args.print_draft:
            print(f"\n--- PART {i}/{len(messages)} ---\n{m}\n")

    pdf_path = None
    if not args.no_pdf:
        ddmmyyyy = curr["report_date"].strftime("%d%m%Y")
        default_dir = Path(args.out_dir) if args.out_dir else curr_path.parent
        pdf_path = Path(args.pdf_out) if args.pdf_out else (default_dir / f"NSE_Participant_OI_{ddmmyyyy}_Trilingual.pdf")
        generate_bilingual_pdf(curr, prev, an, ctx, pdf_path, opt3_bundle=opt3_bundle)
        print(f"PDF_GENERATED: path={pdf_path} bytes={pdf_path.stat().st_size}")

    if args.bundle_dir:
        from report_data import assemble
        from package_reports import generate
        files = dict(nse_bhav_curr=nse_bhav_c, nse_bhav_prev=nse_bhav_p,
                     bse_bhav_curr=bse_bhav_c, bse_bhav_prev=bse_bhav_p)
        generate(assemble(curr, prev, an, nf_main, ctx, opt3_bundle, files), Path(args.bundle_dir))
        delivery.save(Path(args.bundle_dir), curr['report_date'], messages)
    if args.parts:
        wanted = [int(x.strip()) for x in args.parts.split(",") if x.strip()]
        selected = [messages[idx - 1] for idx in wanted]
    else:
        selected = messages

    if not args.no_send:
        if not args.only_pdf:
            sent = send_messages(selected, args.chat_id)
            for part, total, mid, cid, title in sent:
                print(f"TELEGRAM_SENT: part={part}/{total} message_id={mid}")
        if pdf_path is not None:
            caption = (
                f"📄 <b>NSE/BSE F&amp;O Full OI (8-Pt Noise-Filtered) — {curr['report_date_str']}</b> "
                f"(English + தமிழ் + മലയാളം Trilingual PDF)\n"
                f"Regime: {nf_main['regime_code']} (w={nf_main['w_opt']:.2f}x | Churn {nf_main['fii_churn_pct']:.0f}% | Eff {nf_main['opt_eff_pct']:.1f}%)\n"
                f"8-Pt Score: <b>{nf_main['nf_score']:+d}/8</b> ({nf_main['pts_str']})\n"
                f"Filtered Bias: {nf_main['nf_bias_en']} (Raw 4-Pt: {nf_main['raw_bias_en']})\n"
                f"Idx PCR: {an['pcr_curr']:.3f} | Stk PCR: {stk_blk['pcr_curr']:.3f}"
            )
            mid, cid, title = send_document_to_telegram(pdf_path, caption, args.chat_id)
            print(f"TELEGRAM_PDF_SENT: message_id={mid} file={pdf_path.name}")


if __name__ == "__main__":
    main()
