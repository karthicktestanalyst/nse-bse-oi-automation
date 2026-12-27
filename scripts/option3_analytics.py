#!/usr/bin/env python3
"""Option 3 Extended Analytics Module:
- Stock Options Full 4-Participant Calculation Block (from NSE Participant OI)
- Nifty 50, Bank Nifty & Sensex Derivatives Block (from NSE & BSE UDiFF Bhavcopies)
- FII Instrument-Wise Rs Cr & EOD OI Block (from NSE fii_stats_DD-MMM-YYYY.xls)
- BSE 4-Participant Sensex/Index OI Block (from BSE Market Disclosures JSON)
- Telegram HTML builders (English + Tamil) & Bilingual PDF HTML builders
"""

from collections import defaultdict
import csv
import datetime
import html
import json
from pathlib import Path
import struct
import urllib.request
import zipfile

PARTICIPANTS = ["FII", "DII", "Pro", "Client"]
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

NSE_BHAV_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"
BSE_BHAV_URL = "https://www.bseindia.com/download/BhavCopy/Derivative/BhavCopy_BSE_FO_0_0_0_{yyyymmdd}_F_0000.CSV"
NSE_FII_STATS_URL = "https://nsearchives.nseindia.com/content/fo/fii_stats_{ddmmmyyyy}.xls"


# ---------------------------------------------------------------------------
# Strict Published-Only Date Guard & Auto-Fetchers
# ---------------------------------------------------------------------------
def latest_allowed_date(allow_today: bool = False) -> datetime.date:
    now_ist = datetime.datetime.now(IST)
    today = now_ist.date()
    # Before 18:00 IST on a weekday, EOD exchange files are NOT fully published -> never pull today
    if not allow_today and today.weekday() < 5 and now_ist.hour < 18:
        return today - datetime.timedelta(days=1)
    return today


def download_url(url: str, dest: Path, referer: str) -> Path | None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Referer": referer,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
        if len(raw) < 512:
            return None
        head = raw[:200].lower()
        if b"<html" in head or b"access denied" in head:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return dest
    except Exception:
        return None


def auto_fetch_companion_files(curr_dt: datetime.date, prev_dt: datetime.date, out_dir: Path, verified_curr=None):
    import publication
    res = {}
    for tag, dt in [("curr", curr_dt), ("prev", prev_dt)]:
        ymd = dt.strftime("%Y%m%d")
        xls = verified_curr if tag == "curr" and verified_curr else publication.fetch(dt, out_dir)
        if not xls:
            raise RuntimeError(f"Waiting for validated {publication.filename(dt)}.")
        publication.check_file(xls, dt)
        res[f"fii_stats_{tag}"] = xls
        res[f"nse_bhav_{tag}"] = download_url(
            NSE_BHAV_URL.format(yyyymmdd=ymd),
            out_dir / f"BhavCopy_NSE_FO_{ymd}.csv.zip",
            "https://www.nseindia.com/all-reports-derivatives",
        )
        res[f"bse_bhav_{tag}"] = download_url(
            BSE_BHAV_URL.format(yyyymmdd=ymd),
            out_dir / f"BhavCopy_BSE_FO_{ymd}.CSV",
            "https://www.bseindia.com/markets/Derivatives/DeriReports/DeriMarketDisclosures_pg.aspx",
        )
    return res


# ---------------------------------------------------------------------------
# 1. Stock Options Full 4-Participant Block (from NSE Participant OI)
# ---------------------------------------------------------------------------
def compute_stock_options_block(curr, prev, an):
    cd, pd = curr["data"], prev["data"]
    sc = an["scorecard"]
    stk_c = an["segments"]["Stock Calls"]
    stk_p = an["segments"]["Stock Puts"]
    stk_f = an["segments"]["Stock Futures"]

    pcr_c = cd["TOTAL"]["Option Stock Put Long"] / cd["TOTAL"]["Option Stock Call Long"] if cd["TOTAL"]["Option Stock Call Long"] else 0.0
    pcr_p = pd["TOTAL"]["Option Stock Put Long"] / pd["TOTAL"]["Option Stock Call Long"] if pd["TOTAL"]["Option Stock Call Long"] else 0.0
    pcr_d = pcr_c - pcr_p

    fii_pro_opt_swing = sc["FII"]["d_dir_stk_opt"] + sc["Pro"]["d_dir_stk_opt"]
    cl_opt_swing = sc["Client"]["d_dir_stk_opt"]

    fii_pro_call_short_d = stk_c["rows"]["FII"]["d_short"] + stk_c["rows"]["Pro"]["d_short"]
    fii_pro_put_short_d = stk_p["rows"]["FII"]["d_short"] + stk_p["rows"]["Pro"]["d_short"]

    comb_stk = {}
    for p in PARTICIPANTS:
        comb_curr = stk_f["rows"][p]["net"] + sc[p]["dir_stk_opt"]
        comb_d = sc[p]["d_stk_fut"] + sc[p]["d_dir_stk_opt"]
        comb_stk[p] = {"curr": comb_curr, "d_comb": comb_d}

    fii_pro_comb_stk = comb_stk["FII"]["d_comb"] + comb_stk["Pro"]["d_comb"]
    cl_comb_stk = comb_stk["Client"]["d_comb"]

    score = 0
    if fii_pro_comb_stk > 40000:
        score += 2
    elif fii_pro_comb_stk < -40000:
        score -= 2
    if fii_pro_call_short_d < -25000:
        score += 1
    elif fii_pro_call_short_d > 25000:
        score -= 1
    if pcr_d > 0.008:
        score += 1
    elif pcr_d < -0.008:
        score -= 1

    if score >= 2:
        bias_en = "🟢 Bullish Stock Accumulation"
        bias_ta = "🟢 நேர்மறை பங்கு F&amp;O ஆதரவு"
        bias_ml = "🟢 പോസിറ്റീവ് സ്റ്റോക്ക് F&amp;O പിന്തുണ"
    elif score <= -2:
        bias_en = "🔴 Bearish / Heavy Stock Call Writing"
        bias_ta = "🔴 எதிர்மறை / தீவிர பங்கு Call விற்பனை"
        bias_ml = "🔴 ബെയറിഷ് / ശക്തമായ സ്റ്റോക്ക് Call വിൽപ്പന"
    else:
        bias_en = "🟡 Neutral / Stock-Specific"
        bias_ta = "🟡 நடுநிலை / பங்கு சார்ந்த வர்த்தகம்"
        bias_ml = "🟡 ന്യൂട്രൽ / സ്റ്റോക്ക് അധിഷ്ഠിതം"

    return {
        "pcr_curr": pcr_c,
        "pcr_prev": pcr_p,
        "pcr_chg": pcr_d,
        "call_oi": stk_c["tot_oi"],
        "call_oi_pct": stk_c["tot_pct"],
        "put_oi": stk_p["tot_oi"],
        "put_oi_pct": stk_p["tot_pct"],
        "fii_pro_opt_swing": fii_pro_opt_swing,
        "cl_opt_swing": cl_opt_swing,
        "fii_pro_call_short_d": fii_pro_call_short_d,
        "fii_pro_put_short_d": fii_pro_put_short_d,
        "comb_stk": comb_stk,
        "fii_pro_comb_stk": fii_pro_comb_stk,
        "cl_comb_stk": cl_comb_stk,
        "bias_en": bias_en,
        "bias_ta": bias_ta,
        "bias_ml": bias_ml,
    }


# ---------------------------------------------------------------------------
# 1B. Expiry & Non-Expiry Noise Filter Control Engine
# ---------------------------------------------------------------------------
def _last_tuesday(year: int, month: int) -> datetime.date:
    import calendar as _cal
    d = datetime.date(year, month, _cal.monthrange(year, month)[1])
    while d.weekday() != 1:
        d -= datetime.timedelta(days=1)
    return d


def compute_noise_filter(curr, prev, an, ctx, opt3_bundle=None):
    """Apply quantitative Expiry / Post-Expiry / Rollover / Non-Expiry noise controls
    and compute the 8-Point Noise-Filtered Institutional Conviction Score (-8 to +8):
    1. Regime classification (Expiry & Non-Expiry):
       - MONTHLY_EXPIRY_T0 (Last Tue): w_opt=0.35, swing_thr=75k, pcr_thr=0.060, w_stk=0.50
       - NIFTY_EXPIRY_T0 (Tue Nifty weekly): w_opt=0.35, swing_thr=75k, pcr_thr=0.060, w_stk=1.00
       - POST_EXPIRY_T1 (Prior session was Tue NSE expiry): w_opt=0.50, swing_thr=75k, pcr_thr=0.060, w_stk=1.00
       - SENSEX_EXPIRY_THU (Thu BSE expiry; NSE non-expiry): w_opt=0.85, swing_thr=55k, pcr_thr=0.045, w_stk=1.00
       - CLEAN_NON_EXPIRY (Mon/Fri): w_opt=1.00, swing_thr=50k, pcr_thr=0.040, w_stk=1.00
    2. Cross-session Non-Expiry & Expiry Noise Guards:
       - Futures Rollover Churn% = (1 - |ΔNet| / (|ΔLong| + |ΔShort|)) * 100 (>=70% with gross >=5k -> 0.35x FII Fut)
       - Options Directional Efficiency% = |FII+Pro ΔDirIdxOpt| / (|ΔCallOI| + |ΔPutOI|) * 100
         (<15% with gross >200k -> caps w_opt <= 0.60 even on Clean Non-Expiry days)
       - Monthly Rollover Window (<=7d to last Tuesday)
       - Thin Cash Liquidity Guard (|FII+DII Cash| < ₹500 Cr -> Cash point zeroed)
    3. 8-Point Conviction Breakdown (-8 to +8):
       P1-P2 (±2): Noise-Adjusted FII+Pro Effective Index Swing
       P3    (±1): Churn-Filtered FII Index Futures 1D ΔNet
       P4    (±1): Regime-Adjusted Index OI PCR Shift
       P5    (±1): Institutional Cash Flow (with Thin Cash Guard)
       P6    (±1): FII+Pro Stock F&O Combined Swing (monthly-expiry anchored)
       P7    (±1): Noise-Adjusted Client Contrarian Divergence
       P8    (±1): Nifty & Bank Nifty Bhavcopy Alignment (Fut Build-up + Live Near PCR)
    """
    c_dt = curr["report_date"]
    p_dt = prev["report_date"]
    c_last_tue = _last_tuesday(c_dt.year, c_dt.month)
    p_last_tue = _last_tuesday(p_dt.year, p_dt.month)

    is_c_monthly = c_dt == c_last_tue
    is_c_nifty_wk = c_dt.weekday() == 1
    is_p_nse_exp = (p_dt == p_last_tue) or (p_dt.weekday() == 1)
    is_c_sensex_wk = c_dt.weekday() == 3

    # Days until monthly expiry
    next_m = c_last_tue
    if next_m < c_dt:
        ny = c_dt.year + (1 if c_dt.month == 12 else 0)
        nm = 1 if c_dt.month == 12 else c_dt.month + 1
        next_m = _last_tuesday(ny, nm)
    days_to_monthly = (next_m - c_dt).days
    in_rollover_window = 0 < days_to_monthly <= 7

    w_stk = 1.00
    if is_c_monthly:
        regime_code = "MONTHLY_EXPIRY_T0"
        regime_en = "Monthly Expiry (T=0) — Heavy Rollover/Drop-off Filter"
        regime_ta = "மாதாந்திர காலாவதி (T=0) — அதிக Rollover வடிகட்டி"
        regime_ml = "പ്രതിമാസ എക്സ്പയറി (T=0) — ഉയർന്ന Rollover ഫിൽട്ടർ"
        w_opt, swing_thr, pcr_thr, w_stk = 0.35, 75000, 0.060, 0.50
    elif is_c_nifty_wk:
        regime_code = "NIFTY_EXPIRY_T0"
        regime_en = "Nifty Weekly Expiry (T=0) — Options Decay Filter"
        regime_ta = "Nifty வாராந்திர காலாவதி (T=0) — Options வடிகட்டி"
        regime_ml = "Nifty പ്രതിവാര എക്സ്പയറി (T=0) — Options ഫിൽട്ടർ"
        w_opt, swing_thr, pcr_thr = 0.35, 75000, 0.060
    elif is_p_nse_exp:
        regime_code = "POST_EXPIRY_T1"
        regime_en = "Post-Expiry Rebuild (T+1) — Options Rebuild Dampener"
        regime_ta = "காலாவதிக்குப் பிந்தைய நாள் (T+1) — Rebuild வடிகட்டி"
        regime_ml = "എക്സ്പയറിക്ക് ശേഷമുള്ള ദിനം (T+1) — Rebuild ഫിൽട്ടർ"
        w_opt, swing_thr, pcr_thr = 0.50, 75000, 0.060
    elif is_c_sensex_wk:
        regime_code = "SENSEX_EXPIRY_THU"
        regime_en = "Sensex Weekly Expiry (Thu; NSE Non-Expiry) — Cross-Hedge Filter"
        regime_ta = "Sensex வாராந்திர காலாவதி (வியாழன்) — குறுக்கு-ஹெட்ஜ் வடிகட்டி"
        regime_ml = "Sensex പ്രതിവാര എക്സ്പയറി (വ്യാഴം) — ക്രോസ്-ഹെഡ്ജ് ഫിൽട്ടർ"
        w_opt, swing_thr, pcr_thr = 0.85, 55000, 0.045
    else:
        regime_code = "CLEAN_NON_EXPIRY"
        regime_en = "Clean Non-Expiry Session — Full Signal Weight (1.0x)"
        regime_ta = "சாதாரண காலாவதி அல்லாத நாள் — முழு சிக்னல் எடை (1.0x)"
        regime_ml = "സാധാരണ എക്സ്പയറി ഇല്ലാത്ത ദിനം — പൂർണ്ണ സിഗ്നൽ (1.0x)"
        w_opt, swing_thr, pcr_thr = 1.00, 50000, 0.040

    # Futures Rollover Churn% (FII Index Futures)
    fii_if = an["segments"]["Index Futures"]["rows"]["FII"]
    pro_if = an["segments"]["Index Futures"]["rows"]["Pro"]
    cl_if = an["segments"]["Index Futures"]["rows"]["Client"]
    fii_if_gross = abs(fii_if["d_long"]) + abs(fii_if["d_short"])
    fii_churn_pct = (1.0 - abs(fii_if["d_net"]) / fii_if_gross) * 100.0 if fii_if_gross > 0 else 0.0
    high_rollover_churn = (fii_if_gross >= 5000) and (fii_churn_pct >= 70.0)

    # Options Directional Efficiency%
    sc = an["scorecard"]
    fii_pro_dir_opt = sc["FII"]["d_dir_idx_opt"] + sc["Pro"]["d_dir_idx_opt"]
    fii_pro_fut = fii_if["d_net"] + pro_if["d_net"]
    gross_opt_oi_chg = abs(an["segments"]["Index Calls"]["tot_chg"]) + abs(an["segments"]["Index Puts"]["tot_chg"])
    opt_eff_pct = (abs(fii_pro_dir_opt) / gross_opt_oi_chg * 100.0) if gross_opt_oi_chg > 0 else 0.0
    low_opt_efficiency = (gross_opt_oi_chg > 200000) and (opt_eff_pct < 15.0)

    # Effective Noise-Adjusted Index Swing & Client Swing
    eff_w_opt = w_opt
    if low_opt_efficiency and eff_w_opt > 0.60:
        eff_w_opt = 0.60  # Even on non-expiry days, dampen low-efficiency strangle/hedge churn
    eff_dir_opt = int(round(fii_pro_dir_opt * eff_w_opt))
    eff_fii_fut = int(round(fii_if["d_net"] * (0.35 if high_rollover_churn else 1.0)))
    eff_idx_swing = fii_pro_fut + eff_dir_opt
    eff_cl_swing = cl_if["d_net"] + int(round(sc["Client"]["d_dir_idx_opt"] * eff_w_opt))

    # Stock F&O Combined Institutional Swing (Monthly-Expiry Anchored)
    stk_fii_pro_comb = (
        sc["FII"]["d_stk_fut"] + sc["Pro"]["d_stk_fut"]
        + sc["FII"]["d_dir_stk_opt"] + sc["Pro"]["d_dir_stk_opt"]
    )
    eff_stk_comb = int(round(stk_fii_pro_comb * w_stk))

    # Cash Liquidity Check
    comb_cash = None
    thin_cash = False
    if ctx.get("fii_cash_net") is not None:
        comb_cash = ctx["fii_cash_net"] + (ctx.get("dii_cash_net") or 0.0)
        thin_cash = abs(comb_cash) < 500.0

    # --- 8-Point Noise-Filtered Conviction Score (-8 to +8) ---
    # P1-P2 (±2): Effective FII+Pro Index Swing
    pt_idx = 0
    if eff_idx_swing > swing_thr:
        pt_idx = 2
    elif eff_idx_swing < -swing_thr:
        pt_idx = -2
    elif eff_idx_swing > swing_thr * 0.40:
        pt_idx = 1
    elif eff_idx_swing < -swing_thr * 0.40:
        pt_idx = -1

    # P3 (±1): Churn-Adjusted FII Index Futures
    pt_fut = 1 if eff_fii_fut > 1000 else (-1 if eff_fii_fut < -1000 else 0)

    # P4 (±1): Regime-Adjusted Index OI PCR Shift
    pt_pcr = 1 if an["pcr_chg"] > pcr_thr else (-1 if an["pcr_chg"] < -pcr_thr else 0)

    # P5 (±1): Cash Market Institutional Flow (with Thin Cash Guard)
    pt_cash = 0
    if comb_cash is not None and not thin_cash:
        if comb_cash > 1500:
            pt_cash = 1
        elif comb_cash < -1500:
            pt_cash = -1

    # P6 (±1): FII+Pro Stock F&O Combined Swing (monthly-expiry anchored)
    pt_stk = 1 if eff_stk_comb > 30000 else (-1 if eff_stk_comb < -30000 else 0)

    # P7 (±1): Noise-Adjusted Client Contrarian Divergence
    pt_clnt = 0
    if eff_cl_swing < -swing_thr:
        pt_clnt = 1   # Heavy retail bearishness = contrarian bullish fuel
    elif eff_cl_swing > swing_thr:
        pt_clnt = -1  # Heavy retail bullishness = contrarian trap / long-liquidation risk

    # P8 (±1): Nifty & Bank Nifty Bhavcopy Alignment (Futures Build-up + Live Near PCR)
    pt_bhav = 0
    bhav = opt3_bundle.get("bhav") if isinstance(opt3_bundle, dict) else None
    if bhav:
        b_sub = 0
        for sym in ("NIFTY", "BANKNIFTY"):
            if sym in bhav:
                fl = bhav[sym].get("flow_en", "")
                if fl in ("Long Build-up", "Short Covering"):
                    b_sub += 1
                elif fl in ("Short Build-up", "Long Unwinding"):
                    b_sub -= 1
        if "NIFTY" in bhav:
            npcr = bhav["NIFTY"].get("near_pcr", 0.85)
            if npcr >= 1.00:
                b_sub += 1
            elif npcr <= 0.75:
                b_sub -= 1
        if b_sub >= 2:
            pt_bhav = 1
        elif b_sub <= -2:
            pt_bhav = -1

    nf_score = pt_idx + pt_fut + pt_pcr + pt_cash + pt_stk + pt_clnt + pt_bhav
    nf_max = 8
    pts_str = (
        f"Idx {pt_idx:+d} | Fut {pt_fut:+d} | PCR {pt_pcr:+d} | "
        f"Cash {pt_cash:+d} | Stk {pt_stk:+d} | Clnt {pt_clnt:+d} | Bhav {pt_bhav:+d}"
    )

    if nf_score >= 5:
        nf_bias_en = "🟢 High-Conviction Bullish / Buy-on-Dips"
        nf_bias_ta = "🟢 வலுவான நேர்மறை / சரிவில் வாங்கல்"
        nf_bias_ml = "🟢 ശക്തമായ പോസിറ്റീവ് / താഴ്ചയിൽ വാങ്ങൽ"
    elif nf_score >= 3:
        nf_bias_en = "🟢 Mildly Bullish / Buy-on-Dips"
        nf_bias_ta = "🟢 மிதமான நேர்மறை / சரிவில் வாங்கல்"
        nf_bias_ml = "🟢 നേരിയ പോസിറ്റീവ് / താഴ്ചയിൽ വാങ്ങൽ"
    elif nf_score >= 1:
        nf_bias_en = "🟡 Neutral / Range-Bound (Mild Positive Tilt)"
        nf_bias_ta = "🟡 நடுநிலை / வரம்புக்குட்பட்டது (சற்று நேர்மறை)"
        nf_bias_ml = "🟡 ന്യൂട്രൽ / പരിധിയിലുള്ളത് (നേരിയ പോസിറ്റീവ്)"
    elif nf_score <= -5:
        nf_bias_en = "🔴 High-Conviction Bearish / Sell-on-Rallies"
        nf_bias_ta = "🔴 வலுவான எதிர்மறை / உயர்வில் விற்பனை"
        nf_bias_ml = "🔴 ശക്തമായ ബെയറിഷ് / ഉയർച്ചയിൽ വിൽപ്പന"
    elif nf_score <= -3:
        nf_bias_en = "🔴 Cautious / Sell-on-Rallies"
        nf_bias_ta = "🔴 எச்சரிக்கை / உயர்வில் விற்பனை"
        nf_bias_ml = "🔴 ജാഗ്രത / ഉയർച്ചയിൽ വിൽപ്പന"
    elif nf_score <= -1:
        nf_bias_en = "🟡 Neutral / Range-Bound (Mild Cautious Tilt)"
        nf_bias_ta = "🟡 நடுநிலை / வரம்புக்குட்பட்டது (சற்று எச்சரிக்கை)"
        nf_bias_ml = "🟡 ന്യൂട്രൽ / പരിധിയിലുള്ളത് (നേരിയ ജാഗ്രത)"
    else:
        nf_bias_en = "🟡 Neutral / Range-Bound"
        nf_bias_ta = "🟡 நடுநிலை / வரம்புக்குட்பட்ட வர்த்தகம்"
        nf_bias_ml = "🟡 ന്യൂട്രൽ / പരിധിയിലുള്ള വ്യാപാരം"

    flags_en, flags_ta, flags_ml = [], [], []
    if regime_code != "CLEAN_NON_EXPIRY":
        flags_en.append(f"Opt Weight {eff_w_opt:.2f}x ({regime_code})")
        flags_ta.append(f"Opt எடை {eff_w_opt:.2f}x ({regime_code})")
        flags_ml.append(f"Opt ഭാരം {eff_w_opt:.2f}x ({regime_code})")
    if high_rollover_churn:
        flags_en.append(f"FII Fut Rollover Churn {fii_churn_pct:.1f}% (>70% dampened)")
        flags_ta.append(f"FII Fut Rollover சுழற்சி {fii_churn_pct:.1f}% (>70% வடிகட்டப்பட்டது)")
        flags_ml.append(f"FII Fut Rollover ചലനം {fii_churn_pct:.1f}% (>70% ഫിൽട്ടർ ചെയ്തു)")
    if low_opt_efficiency:
        flags_en.append(f"Low Opt Dir-Efficiency {opt_eff_pct:.1f}% (<15% rebuild/hedge noise)")
        flags_ta.append(f"குறைந்த Opt திறன் {opt_eff_pct:.1f}% (<15% rebuild சத்தம்)")
        flags_ml.append(f"കുറഞ്ഞ Opt കാര്യക്ഷമത {opt_eff_pct:.1f}% (<15% rebuild നോയ്സ്)")
    if in_rollover_window:
        flags_en.append(f"Monthly Rollover Window ({days_to_monthly}d to {next_m.strftime('%b %d')})")
        flags_ta.append(f"மாதாந்திர Rollover காலம் ({next_m.strftime('%b %d')} வரை {days_to_monthly}நாள்)")
        flags_ml.append(f"പ്രതിമാസ Rollover കാലയളവ് ({next_m.strftime('%b %d')} വരെ {days_to_monthly}ദിവസം)")
    if thin_cash:
        flags_en.append(f"Thin Cash Flow ({comb_cash:+,.1f} Cr < ₹500 Cr)")
        flags_ta.append(f"குறைந்த ரொக்க வரவு ({comb_cash:+,.1f} கோடி < ₹500 கோடி)")
        flags_ml.append(f"കുറഞ്ഞ ക്യാഷ് ഒഴുക്ക് ({comb_cash:+,.1f} കോടി < ₹500 കോടി)")
    if not flags_en:
        flags_en.append("No noise flags — full clean signal")
        flags_ta.append("சத்த எச்சரிக்கை இல்லை — தூய சிக்னல்")
        flags_ml.append("നോയ്സ് മുന്നറിയിപ്പില്ല — ശുദ്ധമായ സിഗ്നൽ")

    return {
        "regime_code": regime_code,
        "regime_en": regime_en,
        "regime_ta": regime_ta,
        "regime_ml": regime_ml,
        "w_opt": eff_w_opt,
        "swing_thr": swing_thr,
        "pcr_thr": pcr_thr,
        "fii_churn_pct": fii_churn_pct,
        "high_rollover_churn": high_rollover_churn,
        "opt_eff_pct": opt_eff_pct,
        "low_opt_efficiency": low_opt_efficiency,
        "in_rollover_window": in_rollover_window,
        "thin_cash": thin_cash,
        "raw_idx_swing": an["fii_pro_idx_swing"],
        "eff_idx_swing": eff_idx_swing,
        "eff_fii_fut": eff_fii_fut,
        "eff_stk_comb": eff_stk_comb,
        "eff_cl_swing": eff_cl_swing,
        "nf_score": nf_score,
        "nf_max": nf_max,
        "pts_str": pts_str,
        "pts_detail": {
            "idx": pt_idx,
            "fut": pt_fut,
            "pcr": pt_pcr,
            "cash": pt_cash,
            "stk": pt_stk,
            "clnt": pt_clnt,
            "bhav": pt_bhav,
        },
        "raw_bias_en": an["bias_en"],
        "raw_bias_ta": an["bias_ta"],
        "raw_bias_ml": an["bias_ml"],
        "nf_bias_en": nf_bias_en,
        "nf_bias_ta": nf_bias_ta,
        "nf_bias_ml": nf_bias_ml,
        "flags_en": " | ".join(flags_en),
        "flags_ta": " | ".join(flags_ta),
        "flags_ml": " | ".join(flags_ml),
    }


# ---------------------------------------------------------------------------
# 2. NSE & BSE UDiFF Bhavcopy Parser (Nifty 50, Bank Nifty, Sensex)
# ---------------------------------------------------------------------------
def read_udiff_rows(path: Path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as zf:
            with zf.open(zf.namelist()[0]) as f:
                return list(csv.DictReader(line.decode("utf-8-sig") for line in f))
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _row_contracts(val_str, lot_str):
    oi = float(val_str or 0.0)
    lot = max(1.0, float(lot_str or 1.0))
    return int(round(oi / lot))


def _fut_buildup_label(price_chg: float, oi_chg: int):
    if price_chg > 0 and oi_chg > 0:
        return "Long Build-up", "Long உருவாக்கம்", "Long ബിൽഡ്-അപ്പ്"
    if price_chg < 0 and oi_chg > 0:
        return "Short Build-up", "Short உருவாக்கம்", "Short ബിൽഡ്-അപ്പ്"
    if price_chg > 0 and oi_chg < 0:
        return "Short Covering", "Short மூடல்", "Short കവറിംഗ്"
    if price_chg < 0 and oi_chg < 0:
        return "Long Unwinding", "Long வெளியேற்றம்", "Long അൺവൈൻഡിംഗ്"
    return "Flat", "மாற்றமில்லை", "മാറ്റമില്ല"


def analyze_udiff_symbol(rows, sym: str):
    futs = [r for r in rows if r.get("TckrSymb", "").strip() == sym and r.get("FinInstrmTp", "").strip() == "IDF"]
    opts = [r for r in rows if r.get("TckrSymb", "").strip() == sym and r.get("FinInstrmTp", "").strip() == "IDO"]
    if not futs and not opts:
        return None

    spot = float((futs[0] if futs else opts[0]).get("UndrlygPric") or 0.0)
    futs_sorted = sorted(futs, key=lambda x: x.get("XpryDt", ""))
    near_f = futs_sorted[0] if futs_sorted else None

    fut_oi = sum(_row_contracts(r.get("OpnIntrst"), r.get("NewBrdLotQty")) for r in futs)
    fut_doi = sum(_row_contracts(r.get("ChngInOpnIntrst"), r.get("NewBrdLotQty")) for r in futs)
    fut_cls = float(near_f.get("ClsPric") or 0.0) if near_f else 0.0
    fut_prv = float(near_f.get("PrvsClsgPric") or 0.0) if near_f else 0.0
    fut_pchg = fut_cls - fut_prv
    flow_en, flow_ta, flow_ml = _fut_buildup_label(fut_pchg, fut_doi)

    ce_oi = sum(_row_contracts(r.get("OpnIntrst"), r.get("NewBrdLotQty")) for r in opts if r.get("OptnTp", "").strip() == "CE")
    ce_doi = sum(_row_contracts(r.get("ChngInOpnIntrst"), r.get("NewBrdLotQty")) for r in opts if r.get("OptnTp", "").strip() == "CE")
    pe_oi = sum(_row_contracts(r.get("OpnIntrst"), r.get("NewBrdLotQty")) for r in opts if r.get("OptnTp", "").strip() == "PE")
    pe_doi = sum(_row_contracts(r.get("ChngInOpnIntrst"), r.get("NewBrdLotQty")) for r in opts if r.get("OptnTp", "").strip() == "PE")
    all_pcr = pe_oi / ce_oi if ce_oi else 0.0

    # Nearest LIVE active expiry for Max Pain & Top Strikes (skip today's expired contracts on expiry day)
    trad_dt = max((r.get("TradDt", "").strip() for r in opts if r.get("TradDt", "").strip()), default="")
    expiries = sorted({r.get("XpryDt", "").strip() for r in opts if r.get("XpryDt", "").strip()})
    live_expiries = [e for e in expiries if trad_dt and e > trad_dt]
    if not live_expiries:
        return None
    near_exp = live_expiries[0] if live_expiries else ""
    near_opts = [r for r in opts if r.get("XpryDt", "").strip() == near_exp]

    ce_by_k = defaultdict(int)
    pe_by_k = defaultdict(int)
    for r in near_opts:
        k = float(r.get("StrkPric") or 0.0)
        cts = _row_contracts(r.get("OpnIntrst"), r.get("NewBrdLotQty"))
        tp = r.get("OptnTp", "").strip()
        if tp == "CE":
            ce_by_k[k] += cts
        elif tp == "PE":
            pe_by_k[k] += cts

    strikes = sorted(set(ce_by_k) | set(pe_by_k))
    top_ce = max(ce_by_k.items(), key=lambda x: x[1]) if ce_by_k else (0.0, 0)
    top_pe = max(pe_by_k.items(), key=lambda x: x[1]) if pe_by_k else (0.0, 0)

    mp_k, mp_val = 0.0, float("inf")
    for s_k in strikes:
        pain = (
            sum(max(0.0, s_k - k) * oi for k, oi in ce_by_k.items())
            + sum(max(0.0, k - s_k) * oi for k, oi in pe_by_k.items())
        )
        if pain < mp_val:
            mp_val, mp_k = pain, s_k

    near_ce = sum(ce_by_k.values())
    near_pe = sum(pe_by_k.values())
    near_pcr = near_pe / near_ce if near_ce else 0.0

    return {
        "symbol": sym,
        "spot": spot,
        "fut_oi": fut_oi,
        "fut_doi": fut_doi,
        "fut_cls": fut_cls,
        "fut_pchg": fut_pchg,
        "flow_en": flow_en,
        "flow_ta": flow_ta,
        "flow_ml": flow_ml,
        "ce_oi": ce_oi,
        "ce_doi": ce_doi,
        "pe_oi": pe_oi,
        "pe_doi": pe_doi,
        "all_pcr": all_pcr,
        "near_exp": near_exp,
        "near_pcr": near_pcr,
        "max_pain": mp_k,
        "top_ce_k": top_ce[0],
        "top_ce_oi": top_ce[1],
        "top_pe_k": top_pe[0],
        "top_pe_oi": top_pe[1],
    }


def compute_bhavcopy_indices(nse_curr: Path | None, nse_prev: Path | None, bse_curr: Path | None, bse_prev: Path | None):
    out = {}
    pairs = []
    if nse_curr and nse_curr.is_file():
        nc = read_udiff_rows(nse_curr)
        np = read_udiff_rows(nse_prev) if (nse_prev and nse_prev.is_file()) else None
        for sym in ("NIFTY", "BANKNIFTY"):
            pairs.append((sym, analyze_udiff_symbol(nc, sym), analyze_udiff_symbol(np, sym) if np else None))
    if bse_curr and bse_curr.is_file():
        bc = read_udiff_rows(bse_curr)
        bp = read_udiff_rows(bse_prev) if (bse_prev and bse_prev.is_file()) else None
        pairs.append(("SENSEX", analyze_udiff_symbol(bc, "SENSEX"), analyze_udiff_symbol(bp, "SENSEX") if bp else None))

    for sym, c, p in pairs:
        if not c:
            continue
        spot_chg = (c["spot"] - p["spot"]) if p else 0.0
        spot_pct = (spot_chg / p["spot"] * 100.0) if (p and p["spot"]) else 0.0
        c["spot_chg"] = spot_chg
        c["spot_pct"] = spot_pct
        c["prev_all_pcr"] = p["all_pcr"] if p else c["all_pcr"]
        c["all_pcr_chg"] = c["all_pcr"] - c["prev_all_pcr"]
        c["prev_near_pcr"] = p["near_pcr"] if p else c["near_pcr"]
        c["near_pcr_chg"] = c["near_pcr"] - c["prev_near_pcr"]
        c["prev_max_pain"] = p["max_pain"] if p else c["max_pain"]
        out[sym] = c
    return out


# ---------------------------------------------------------------------------
# 3. Pure-Python OLE2/BIFF8 Reader for NSE fii_stats_DD-MMM-YYYY.xls
# ---------------------------------------------------------------------------
def _read_xls_rows(path: Path):
    data = path.read_bytes()
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError(f"Not a valid .xls file: {path}")
    sector_size = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    mini_sector_size = 1 << struct.unpack_from("<H", data, 0x20)[0]
    first_dir = struct.unpack_from("<I", data, 0x30)[0]
    mini_cutoff = struct.unpack_from("<I", data, 0x38)[0]
    first_minifat = struct.unpack_from("<I", data, 0x3C)[0]
    difat = [s for s in struct.unpack_from("<109I", data, 0x4C) if s not in (0xFFFFFFFF, 0xFFFFFFFE)]
    fat = []
    for s in difat:
        off = (s + 1) * sector_size
        fat.extend(struct.unpack_from(f"<{sector_size // 4}I", data, off))

    def read_chain(start, size=None):
        out = bytearray()
        s = start
        seen = set()
        while s < 0xFFFFFFFA:
            if s in seen or (s + 2) * sector_size > len(data):
                raise ValueError("Invalid Excel sector chain")
            seen.add(s)
            off = (s + 1) * sector_size
            out.extend(data[off : off + sector_size])
            s = fat[s]
        return bytes(out[:size]) if size is not None else bytes(out)

    dir_data = read_chain(first_dir)
    entries = []
    for i in range(0, len(dir_data), 128):
        e = dir_data[i : i + 128]
        nlen = struct.unpack_from("<H", e, 64)[0]
        if nlen == 0:
            continue
        name = e[: nlen - 2].decode("utf-16-le", errors="replace")
        entries.append((name, e[66], struct.unpack_from("<I", e, 116)[0], struct.unpack_from("<Q", e, 120)[0] & 0xFFFFFFFF))

    root = next(e for e in entries if e[1] == 5)
    mini_stream = read_chain(root[2], root[3]) if root[3] > 0 else b""
    minifat = []
    if first_minifat < 0xFFFFFFFA:
        mf = read_chain(first_minifat)
        minifat = list(struct.unpack(f"<{len(mf) // 4}I", mf))

    def read_mini(start, size):
        out = bytearray()
        s = start
        seen = set()
        while s < 0xFFFFFFFA:
            if s in seen or (s + 1) * mini_sector_size > len(mini_stream):
                raise ValueError("Invalid Excel mini sector chain")
            seen.add(s)
            off = s * mini_sector_size
            out.extend(mini_stream[off : off + mini_sector_size])
            s = minifat[s]
        return bytes(out[:size])

    wb = None
    for name, _t, sec, sz in entries:
        if name.lower() in ("workbook", "book"):
            wb = read_mini(sec, sz) if sz < mini_cutoff else read_chain(sec, sz)
            break
    if wb is None:
        raise RuntimeError("Workbook stream missing in XLS")

    pos, recs = 0, []
    while pos + 4 <= len(wb):
        rt, rl = struct.unpack_from("<HH", wb, pos)
        recs.append((rt, wb[pos + 4 : pos + 4 + rl]))
        pos += 4 + rl

    def decode_rk(rk):
        val = float(struct.unpack("<i", struct.pack("<I", rk))[0] >> 2) if (rk & 2) else struct.unpack("<d", struct.pack("<II", 0, rk & 0xFFFFFFFC))[0]
        return val / 100.0 if (rk & 1) else val

    sst = []
    for i, (rt, pl) in enumerate(recs):
        if rt == 0x00FC:
            chunks = [pl]
            j = i + 1
            while j < len(recs) and recs[j][0] == 0x003C:
                chunks.append(recs[j][1])
                j += 1
            bi, p2 = 0, 8
            _tot, uniq = struct.unpack_from("<II", chunks[0], 0)

            def rb(n):
                nonlocal bi, p2
                out = bytearray()
                while len(out) < n:
                    av = len(chunks[bi]) - p2
                    if av == 0:
                        bi += 1
                        p2 = 0
                        av = len(chunks[bi])
                    tk = min(n - len(out), av)
                    out.extend(chunks[bi][p2 : p2 + tk])
                    p2 += tk
                return bytes(out)

            for _ in range(uniq):
                cch = struct.unpack("<H", rb(2))[0]
                fl = rb(1)[0]
                ih = bool(fl & 1)
                rt_runs = struct.unpack("<H", rb(2))[0] if (fl & 8) else 0
                ext_sz = struct.unpack("<I", rb(4))[0] if (fl & 4) else 0
                chars, rem = [], cch
                while rem > 0:
                    av = len(chunks[bi]) - p2
                    if av == 0:
                        bi += 1
                        ih = bool(chunks[bi][0] & 1)
                        p2 = 1
                        av = len(chunks[bi]) - p2
                    bpc = 2 if ih else 1
                    tc = min(rem, av // bpc)
                    raw = chunks[bi][p2 : p2 + tc * bpc]
                    p2 += tc * bpc
                    chars.append(raw.decode("utf-16-le" if ih else "latin1"))
                    rem -= tc
                if rt_runs:
                    rb(rt_runs * 4)
                if ext_sz:
                    rb(ext_sz)
                sst.append("".join(chars))
            break

    cells, in_sheet, bofs = {}, False, 0
    for idx, (rt, pl) in enumerate(recs):
        if rt == 0x0809:
            bofs += 1
            in_sheet = bofs == 2
            if bofs > 2:
                break
        elif in_sheet:
            if rt == 0x00FD:
                r, c, _xf, isst = struct.unpack_from("<HHHI", pl, 0)
                cells[(r, c)] = sst[isst]
            elif rt == 0x0204:
                r, c, _xf, cch = struct.unpack_from("<HHHH", pl, 0)
                cells[(r, c)] = pl[8 : 8 + cch].decode("latin1")
            elif rt == 0x0203:
                r, c, _xf, val = struct.unpack_from("<HHHd", pl, 0)
                cells[(r, c)] = val
            elif rt == 0x027E:
                r, c, _xf, rk = struct.unpack_from("<HHHI", pl, 0)
                cells[(r, c)] = decode_rk(rk)
            elif rt == 0x00BD:
                r, cf = struct.unpack_from("<HH", pl, 0)
                cl = struct.unpack_from("<H", pl, len(pl) - 2)[0]
                off = 4
                for c in range(cf, cl + 1):
                    _xf, rk = struct.unpack_from("<HI", pl, off)
                    cells[(r, c)] = decode_rk(rk)
                    off += 6
            elif rt == 0x0006:
                r, c, _xf = struct.unpack_from("<HHH", pl, 0)
                res = pl[6:14]
                if not (res[6] == 0xFF and res[7] == 0xFF):
                    cells[(r, c)] = struct.unpack("<d", res)[0]
            elif rt == 0x000A:
                break

    if not cells:
        return []
    mr = max(r for r, _ in cells)
    mc = max(c for _, c in cells)
    return [[cells.get((r, c), "") for c in range(mc + 1)] for r in range(mr + 1)]


def parse_fii_stats_pair(curr_xls: Path | None, prev_xls: Path | None):
    if not curr_xls or not curr_xls.is_file():
        return None
    wanted = [
        "NIFTY FUTURES",
        "BANKNIFTY FUTURES",
        "NIFTY OPTIONS",
        "BANKNIFTY OPTIONS",
        "STOCK FUTURES",
        "STOCK OPTIONS",
    ]

    def extract(path: Path):
        rows = _read_xls_rows(path)
        m = {}
        for r in rows:
            if not r or not str(r[0]).strip():
                continue
            k = " ".join(str(r[0]).strip().upper().split())
            if k in wanted:
                b_cts = int(round(float(r[1] or 0)))
                b_cr = float(r[2] or 0.0)
                s_cts = int(round(float(r[3] or 0)))
                s_cr = float(r[4] or 0.0)
                oi_cts = int(round(float(r[5] or 0)))
                oi_cr = float(r[6] or 0.0)
                m[k] = {
                    "buy_cts": b_cts,
                    "buy_cr": b_cr,
                    "sell_cts": s_cts,
                    "sell_cr": s_cr,
                    "net_cts": b_cts - s_cts,
                    "net_cr": b_cr - s_cr,
                    "oi_cts": oi_cts,
                    "oi_cr": oi_cr,
                }
        return m

    cm = extract(curr_xls)
    pm = extract(prev_xls) if (prev_xls and prev_xls.is_file()) else {}
    for k, rec in cm.items():
        rec["d_oi_cts"] = rec["oi_cts"] - pm[k]["oi_cts"] if k in pm else 0
        rec["d_oi_cr"] = rec["oi_cr"] - pm[k]["oi_cr"] if k in pm else 0.0
    return cm


# ---------------------------------------------------------------------------
# 4. BSE 4-Participant OI Analytics (Sensex-Dominated BSE Derivatives)
# ---------------------------------------------------------------------------
def compute_bse_participant_block(bse_json_path: Path | None):
    if not bse_json_path or not bse_json_path.is_file():
        return None
    raw = json.loads(bse_json_path.read_text(encoding="utf-8"))
    cd, pd = raw["curr"], raw["prev"]

    # Reconcile BSE 4 participants
    c_cl = sum(cd[p]["opt_idx_cl"] for p in PARTICIPANTS)
    c_cs = sum(cd[p]["opt_idx_cs"] for p in PARTICIPANTS)
    c_pl = sum(cd[p]["opt_idx_pl"] for p in PARTICIPANTS)
    c_ps = sum(cd[p]["opt_idx_ps"] for p in PARTICIPANTS)
    clean = (
        c_cl == cd["TOTAL"]["opt_idx_cl"]
        and c_cs == cd["TOTAL"]["opt_idx_cs"]
        and c_pl == cd["TOTAL"]["opt_idx_pl"]
        and c_ps == cd["TOTAL"]["opt_idx_ps"]
    )

    pcr_c = cd["TOTAL"]["opt_idx_pl"] / cd["TOTAL"]["opt_idx_cl"] if cd["TOTAL"]["opt_idx_cl"] else 0.0
    pcr_p = pd["TOTAL"]["opt_idx_pl"] / pd["TOTAL"]["opt_idx_cl"] if pd["TOTAL"]["opt_idx_cl"] else 0.0

    rows = {}
    for p in PARTICIPANTS:
        c, pr = cd[p], pd[p]
        if_n = c["fut_idx_l"] - c["fut_idx_s"]
        if_p = pr["fut_idx_l"] - pr["fut_idx_s"]
        ic_n = c["opt_idx_cl"] - c["opt_idx_cs"]
        ic_p = pr["opt_idx_cl"] - pr["opt_idx_cs"]
        ip_n = c["opt_idx_pl"] - c["opt_idx_ps"]
        ip_p = pr["opt_idx_pl"] - pr["opt_idx_ps"]
        dir_opt = ic_n - ip_n
        p_dir_opt = ic_p - ip_p
        comb = if_n + dir_opt
        d_comb = (if_n - if_p) + (dir_opt - p_dir_opt)
        rows[p] = {
            "if_net": if_n,
            "d_if": if_n - if_p,
            "ic_net": ic_n,
            "d_ic": ic_n - ic_p,
            "ip_net": ip_n,
            "d_ip": ip_n - ip_p,
            "dir_opt": dir_opt,
            "d_dir_opt": dir_opt - p_dir_opt,
            "comb": comb,
            "d_comb": d_comb,
            "d_cs": c["opt_idx_cs"] - pr["opt_idx_cs"],
            "d_ps": c["opt_idx_ps"] - pr["opt_idx_ps"],
        }

    fii_pro_swing = rows["FII"]["d_comb"] + rows["Pro"]["d_comb"]
    cl_swing = rows["Client"]["d_comb"]
    fii_pro_cs = rows["FII"]["d_cs"] + rows["Pro"]["d_cs"]
    fii_pro_ps = rows["FII"]["d_ps"] + rows["Pro"]["d_ps"]

    if fii_pro_swing > 25000:
        bias_en = "🟢 Bullish BSE/Sensex Institutional Flow"
        bias_ta = "🟢 நேர்மறை BSE/Sensex நிறுவன ஓட்டம்"
        bias_ml = "🟢 പോസിറ്റീവ് BSE/Sensex ഇൻസ്റ്റിറ്റ്യൂഷണൽ ഒഴുക്ക്"
    elif fii_pro_swing < -25000:
        bias_en = "🔴 Bearish / Heavy BSE Call Writing"
        bias_ta = "🔴 எதிர்மறை / தீவிர BSE Call விற்பனை"
        bias_ml = "🔴 ബെയറിഷ് / ശക്തമായ BSE Call വിൽപ്പന"
    else:
        bias_en = "🟡 Neutral BSE/Sensex Flow"
        bias_ta = "🟡 நடுநிலை BSE/Sensex ஓட்டம்"
        bias_ml = "🟡 ന്യൂട്രൽ BSE/Sensex ഒഴുക്ക്"

    return {
        "curr_date": raw.get("curr_date", ""),
        "prev_date": raw.get("prev_date", ""),
        "clean": clean,
        "ce_oi": cd["TOTAL"]["opt_idx_cl"],
        "ce_pct": (cd["TOTAL"]["opt_idx_cl"] - pd["TOTAL"]["opt_idx_cl"]) / pd["TOTAL"]["opt_idx_cl"] * 100.0 if pd["TOTAL"]["opt_idx_cl"] else 0.0,
        "pe_oi": cd["TOTAL"]["opt_idx_pl"],
        "pe_pct": (cd["TOTAL"]["opt_idx_pl"] - pd["TOTAL"]["opt_idx_pl"]) / pd["TOTAL"]["opt_idx_pl"] * 100.0 if pd["TOTAL"]["opt_idx_pl"] else 0.0,
        "pcr_curr": pcr_c,
        "pcr_prev": pcr_p,
        "pcr_chg": pcr_c - pcr_p,
        "rows": rows,
        "fii_pro_swing": fii_pro_swing,
        "cl_swing": cl_swing,
        "fii_pro_cs": fii_pro_cs,
        "fii_pro_ps": fii_pro_ps,
        "bias_en": bias_en,
        "bias_ta": bias_ta,
        "bias_ml": bias_ml,
    }


# ---------------------------------------------------------------------------
# 5. Telegram HTML Builders (Part 4/4 EN & Part 8/8 TA)
# ---------------------------------------------------------------------------
def build_option3_telegram_parts(curr, prev, stk_blk, bhav_blk, fii_blk, bse_blk):
    c_date = curr["report_date_str"]
    p_date = prev["report_date_str"]

    # Stock Options section
    stk_lines_en = [
        "<b>1. Stock Options &amp; Stock F&amp;O Calculation Block (NSE 4-Part)</b>",
        f"• <b>Stock Opt OI PCR:</b> <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f}</b> ({stk_blk['pcr_chg']:+.3f}) | Call OI {stk_blk['call_oi_pct']:+.2f}% | Put OI {stk_blk['put_oi_pct']:+.2f}%",
        f"• <b>FII+Pro Stock Opt Swing:</b> <b>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | Comb Stock F&amp;O: FII+Pro <b>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b>",
        f"• <b>FII+Pro Writing (ΔShort):</b> Stock Call Shorts <b>{stk_blk['fii_pro_call_short_d']:+,d}</b> | Stock Put Shorts <b>{stk_blk['fii_pro_put_short_d']:+,d}</b>",
        f"• <b>Stock F&amp;O Bias:</b> <b>{stk_blk['bias_en']}</b>",
    ]
    stk_lines_ta = [
        "<b>1. Stock Options &amp; பங்கு F&amp;O கணக்கீடு (NSE 4-பங்கேற்பாளர்)</b>",
        f"• <b>Stock Opt OI PCR:</b> <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f}</b> ({stk_blk['pcr_chg']:+.3f}) | Call OI {stk_blk['call_oi_pct']:+.2f}% | Put OI {stk_blk['put_oi_pct']:+.2f}%",
        f"• <b>FII+Pro Stock Opt மாற்றம்:</b> <b>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | மொத்த பங்கு F&amp;O: FII+Pro <b>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b>",
        f"• <b>FII+Pro விற்பனை (ΔShort):</b> Stock Call Shorts <b>{stk_blk['fii_pro_call_short_d']:+,d}</b> | Stock Put Shorts <b>{stk_blk['fii_pro_put_short_d']:+,d}</b>",
        f"• <b>பங்கு F&amp;O போக்கு:</b> <b>{stk_blk['bias_ta']}</b>",
    ]

    stk_lines_ml = [
        "<b>1. Stock Options &amp; സ്റ്റോക്ക് F&amp;O കണക്കുകൂട്ടൽ (NSE 4-പങ്കാളികൾ)</b>",
        f"• <b>Stock Opt OI PCR:</b> <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f}</b> ({stk_blk['pcr_chg']:+.3f}) | Call OI {stk_blk['call_oi_pct']:+.2f}% | Put OI {stk_blk['put_oi_pct']:+.2f}%",
        f"• <b>FII+Pro Stock Opt മാറ്റം:</b> <b>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | ആകെ സ്റ്റോക്ക് F&amp;O: FII+Pro <b>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b>",
        f"• <b>FII+Pro വിൽപ്പന (ΔShort):</b> Stock Call Shorts <b>{stk_blk['fii_pro_call_short_d']:+,d}</b> | Stock Put Shorts <b>{stk_blk['fii_pro_put_short_d']:+,d}</b>",
        f"• <b>സ്റ്റോക്ക് F&amp;O പ്രവണത:</b> <b>{stk_blk['bias_ml']}</b>",
    ]

    # Bhavcopy Index Block (Nifty 50, Bank Nifty, Sensex)
    bhav_en, bhav_ta, bhav_ml = [], [], []
    if bhav_blk:
        tbl = [
            "Index     |    Spot   | Fut ΔOI | Build/Unw | AllPCR(Δ)    | NearPCR | MaxPn | TopPE/TopCE",
            "----------+-----------+---------+-----------+--------------+---------+-------+-------------",
        ]
        for sym in ("NIFTY", "BANKNIFTY", "SENSEX"):
            b = bhav_blk.get(sym)
            if not b:
                continue
            fl = b["flow_en"].replace(" Build-up", "Bld").replace("Short Covering", "ShrtCov").replace("Long Unwinding", "LongUnw")
            tbl.append(
                f"{sym:9s} | {b['spot']:>9,.1f} | {b['fut_doi']:>+7,d} | {fl:9s} | {b['all_pcr']:.2f}({b['all_pcr_chg']:+.2f}) | {b['near_pcr']:>7.2f} | {b['max_pain']:>5,.0f} | {b['top_pe_k']:,.0f}/{b['top_ce_k']:,.0f}"
            )
        bhav_en = [
            "\n<b>2. Nifty 50, Bank Nifty &amp; Sensex Derivatives (UDiFF Bhavcopy)</b>",
            "<pre>" + "\n".join(tbl) + "</pre>",
        ]
        bhav_ta = [
            "\n<b>2. Nifty 50, Bank Nifty &amp; Sensex டெரிவேட்டிவ்ஸ் (UDiFF Bhavcopy)</b>",
            "<pre>" + "\n".join(tbl) + "</pre>",
        ]
        bhav_ml = [
            "\n<b>2. Nifty 50, Bank Nifty &amp; Sensex ഡെറിവേറ്റീവ്സ് (UDiFF Bhavcopy)</b>",
            "<pre>" + "\n".join(tbl) + "</pre>",
        ]

    # FII-only Instrument Rs Cr Block (fii_stats)
    fii_en, fii_ta, fii_ml = [], [], []
    if fii_blk:
        ftbl = [
            "FII Segment     |   Net ₹Cr  |  Net Cts | EOD OI Cts (1D Δ)",
            "----------------+------------+----------+-------------------",
        ]
        labels = [
            ("NIFTY FUTURES", "NIFTY Fut"),
            ("BANKNIFTY FUTURES", "BANKNIFTY Fut"),
            ("NIFTY OPTIONS", "NIFTY Opt"),
            ("BANKNIFTY OPTIONS", "BANKNIFTY Opt"),
            ("STOCK FUTURES", "STOCK Fut"),
            ("STOCK OPTIONS", "STOCK Opt"),
        ]
        for k, disp in labels:
            if k in fii_blk:
                r = fii_blk[k]
                ftbl.append(
                    f"{disp:15s} | {r['net_cr']:>+10,.2f} | {r['net_cts']:>+8,d} | {r['oi_cts']:>9,d} ({r['d_oi_cts']:+,d})"
                )
        fii_en = [
            "\n<b>3. FII Instrument-Wise Net ₹Cr &amp; OI (NSE fii_stats)</b>",
            "<pre>" + "\n".join(ftbl) + "</pre>",
        ]
        fii_ta = [
            "\n<b>3. FII பிரிவு வாரியான நிகர ₹கோடி &amp; OI (NSE fii_stats)</b>",
            "<pre>" + "\n".join(ftbl) + "</pre>",
        ]
        fii_ml = [
            "\n<b>3. FII വിഭാഗം തിരിച്ചുള്ള നെറ്റ് ₹കോടി &amp; OI (NSE fii_stats)</b>",
            "<pre>" + "\n".join(ftbl) + "</pre>",
        ]

    # BSE 4-Participant Sensex OI Block
    bse_en, bse_ta, bse_ml = [], [], []
    if bse_blk:
        btbl = [
            "Part   | 1D IdxFut | 1D Calls | 1D Puts  | 1D CombIdx",
            "-------+-----------+----------+----------+-----------",
        ]
        for p in PARTICIPANTS:
            r = bse_blk["rows"][p]
            btbl.append(
                f"{p:6s} | {r['d_if']:>+9,d} | {r['d_ic']:>+8,d} | {r['d_ip']:>+8,d} | {r['d_comb']:>+10,d}"
            )
        bse_en = [
            f"\n<b>4. BSE 4-Participant Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f}, {bse_blk['pcr_chg']:+.3f})</b>",
            "<pre>" + "\n".join(btbl) + "</pre>",
            f"• <b>FII+Pro BSE Swing:</b> <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_en']}</b>",
        ]
        bse_ta = [
            f"\n<b>4. BSE 4-பங்கேற்பாளர் Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f}, {bse_blk['pcr_chg']:+.3f})</b>",
            "<pre>" + "\n".join(btbl) + "</pre>",
            f"• <b>FII+Pro BSE மாற்றம்:</b> <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_ta']}</b>",
        ]
        bse_ml = [
            f"\n<b>4. BSE 4-പങ്കാളി Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f}, {bse_blk['pcr_chg']:+.3f})</b>",
            "<pre>" + "\n".join(btbl) + "</pre>",
            f"• <b>FII+Pro BSE മാറ്റം:</b> <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_ml']}</b>",
        ]

    en_msg = (
        f"🏦 <b>Bank Nifty, Sensex &amp; Stock Options Deep Dive — {c_date} (vs. {p_date})</b>\n"
        f"<i>[ENGLISH — Part 4/4: Stock Opts, Bhavcopy Indices, FII ₹Cr &amp; BSE 4-Part OI]</i>\n\n"
        + "\n".join(stk_lines_en + bhav_en + fii_en + bse_en)
    )
    ta_msg = (
        f"🏦 <b>Bank Nifty, Sensex &amp; Stock Options விரிவான கணக்கீடு — {c_date} (vs {p_date})</b>\n"
        f"<i>[தமிழ் — பகுதி 4/4: பங்கு Options, Bhavcopy, FII ₹கோடி &amp; BSE 4-பங்கேற்பாளர் OI]</i>\n\n"
        + "\n".join(stk_lines_ta + bhav_ta + fii_ta + bse_ta)
    )
    ml_msg = (
        f"🏦 <b>Bank Nifty, Sensex &amp; Stock Options വിശദമായ കണക്കുകൂട്ടൽ — {c_date} (vs {p_date})</b>\n"
        f"<i>[മലയാളം — ഭാഗം 4/4: സ്റ്റോക്ക് Options, Bhavcopy, FII ₹കോടി &amp; BSE 4-പങ്കാളി OI]</i>\n\n"
        + "\n".join(stk_lines_ml + bhav_ml + fii_ml + bse_ml)
    )
    return en_msg, ta_msg, ml_msg


# ---------------------------------------------------------------------------
# 6. Trilingual PDF HTML Extension Blocks (EN / TA / ML)
# ---------------------------------------------------------------------------
def _cls(v):
    return "pos" if v > 0 else ("neg" if v < 0 else "neu")


def build_option3_pdf_html(lang: str, stk_blk, bhav_blk, fii_blk, bse_blk) -> str:
    if lang == "en":
        sec_title = "6. Stock Options, Bank Nifty, Sensex &amp; BSE 4-Participant Deep Dive"
    elif lang == "ta":
        sec_title = "6. Stock Options, Bank Nifty, Sensex &amp; BSE 4-பங்கேற்பாளர் விரிவான கணக்கீடு"
    else:
        sec_title = "6. Stock Options, Bank Nifty, Sensex &amp; BSE 4-പങ്കാളി വിശദമായ കണക്കുകൂട്ടൽ"
    parts = ["<div class='page-break'></div>", f"<h2>{sec_title}</h2>"]

    # Stock Options summary box
    if lang == "en":
        parts.append(
            f"<div class='box'><b>Stock Options &amp; Stock F&amp;O (NSE 4-Participant):</b> "
            f"Stock Opt OI PCR <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f} ({stk_blk['pcr_chg']:+.3f})</b> | "
            f"FII+Pro Stock Opt Swing <b class='{_cls(stk_blk['fii_pro_opt_swing'])}'>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | "
            f"FII+Pro Stock Call Writing <b>{stk_blk['fii_pro_call_short_d']:+,d}</b>, Put Writing <b>{stk_blk['fii_pro_put_short_d']:+,d}</b> | "
            f"Combined Stock F&amp;O Swing: FII+Pro <b class='{_cls(stk_blk['fii_pro_comb_stk'])}'>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b> | "
            f"<b>{stk_blk['bias_en']}</b></div>"
        )
    elif lang == "ta":
        parts.append(
            f"<div class='box'><b>Stock Options &amp; பங்கு F&amp;O (NSE 4-பங்கேற்பாளர்):</b> "
            f"Stock Opt OI PCR <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f} ({stk_blk['pcr_chg']:+.3f})</b> | "
            f"FII+Pro Stock Opt மாற்றம் <b class='{_cls(stk_blk['fii_pro_opt_swing'])}'>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | "
            f"FII+Pro Call விற்பனை <b>{stk_blk['fii_pro_call_short_d']:+,d}</b>, Put விற்பனை <b>{stk_blk['fii_pro_put_short_d']:+,d}</b> | "
            f"மொத்த பங்கு F&amp;O: FII+Pro <b class='{_cls(stk_blk['fii_pro_comb_stk'])}'>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b> | "
            f"<b>{stk_blk['bias_ta']}</b></div>"
        )
    else:
        parts.append(
            f"<div class='box'><b>Stock Options &amp; സ്റ്റോക്ക് F&amp;O (NSE 4-പങ്കാളികൾ):</b> "
            f"Stock Opt OI PCR <b>{stk_blk['pcr_prev']:.3f} → {stk_blk['pcr_curr']:.3f} ({stk_blk['pcr_chg']:+.3f})</b> | "
            f"FII+Pro Stock Opt മാറ്റം <b class='{_cls(stk_blk['fii_pro_opt_swing'])}'>{stk_blk['fii_pro_opt_swing']:+,d}</b> vs Client <b>{stk_blk['cl_opt_swing']:+,d}</b> | "
            f"FII+Pro Call വിൽപ്പന <b>{stk_blk['fii_pro_call_short_d']:+,d}</b>, Put വിൽപ്പന <b>{stk_blk['fii_pro_put_short_d']:+,d}</b> | "
            f"ആകെ സ്റ്റോക്ക് F&amp;O: FII+Pro <b class='{_cls(stk_blk['fii_pro_comb_stk'])}'>{stk_blk['fii_pro_comb_stk']:+,d}</b> vs Client <b>{stk_blk['cl_comb_stk']:+,d}</b> | "
            f"<b>{stk_blk['bias_ml']}</b></div>"
        )

    # Bhavcopy Index Table
    if bhav_blk:
        rows_h = []
        for sym in ("NIFTY", "BANKNIFTY", "SENSEX"):
            b = bhav_blk.get(sym)
            if not b:
                continue
            fl = b["flow_en"] if lang == "en" else (b["flow_ta"] if lang == "ta" else b["flow_ml"])
            rows_h.append(
                f"<tr><td><b>{sym}</b></td>"
                f"<td class='num'>{b['spot']:,.2f} <span class='{_cls(b['spot_chg'])}'>({b['spot_pct']:+.2f}%)</span></td>"
                f"<td class='num'>{b['fut_oi']:,} <span class='{_cls(b['fut_doi'])}'>({b['fut_doi']:+,})</span></td>"
                f"<td>{html.escape(fl)}</td>"
                f"<td class='num'>{b['prev_all_pcr']:.3f} → <b>{b['all_pcr']:.3f}</b> ({b['all_pcr_chg']:+.3f})</td>"
                f"<td class='num'>{b['near_pcr']:.3f} ({b['near_exp'][5:]})</td>"
                f"<td class='num'><b>{b['max_pain']:,.0f}</b></td>"
                f"<td class='num'>{b['top_pe_k']:,.0f} / {b['top_ce_k']:,.0f}</td></tr>"
            )
        if lang == "en":
            hdr = "<tr><th>Index</th><th class='num'>Spot (1D%)</th><th class='num'>Fut OI (1D Δ)</th><th>Build/Unwind</th><th class='num'>All-Exp PCR</th><th class='num'>Near PCR</th><th class='num'>Max Pain</th><th class='num'>Top PE / CE</th></tr>"
        elif lang == "ta":
            hdr = "<tr><th>குறியீடு</th><th class='num'>Spot (1D%)</th><th class='num'>Fut OI (1D Δ)</th><th>நிலை</th><th class='num'>மொத்த PCR</th><th class='num'>அடுத்த PCR</th><th class='num'>Max Pain</th><th class='num'>Top PE / CE</th></tr>"
        else:
            hdr = "<tr><th>സൂചിക</th><th class='num'>Spot (1D%)</th><th class='num'>Fut OI (1D Δ)</th><th>നില</th><th class='num'>ആകെ PCR</th><th class='num'>അടുത്ത PCR</th><th class='num'>Max Pain</th><th class='num'>Top PE / CE</th></tr>"
        parts.append(f"<table><thead>{hdr}</thead><tbody>{''.join(rows_h)}</tbody></table>")

    # FII Instrument-Wise Rs Cr Table
    if fii_blk:
        frows = []
        for k in ("NIFTY FUTURES", "BANKNIFTY FUTURES", "NIFTY OPTIONS", "BANKNIFTY OPTIONS", "STOCK FUTURES", "STOCK OPTIONS"):
            if k not in fii_blk:
                continue
            r = fii_blk[k]
            frows.append(
                f"<tr><td><b>{k}</b></td>"
                f"<td class='num'>{r['buy_cr']:,.2f}</td>"
                f"<td class='num'>{r['sell_cr']:,.2f}</td>"
                f"<td class='num {_cls(r['net_cr'])}'><b>{r['net_cr']:+,.2f}</b></td>"
                f"<td class='num {_cls(r['net_cts'])}'>{r['net_cts']:+,}</td>"
                f"<td class='num'>{r['oi_cts']:,} <span class='{_cls(r['d_oi_cts'])}'>({r['d_oi_cts']:+,})</span></td></tr>"
            )
        if lang == "en":
            fhdr = "<tr><th>FII Instrument (NSE fii_stats)</th><th class='num'>Buy (₹ Cr)</th><th class='num'>Sell (₹ Cr)</th><th class='num'>Net (₹ Cr)</th><th class='num'>Net Cts</th><th class='num'>EOD OI Cts (1D Δ)</th></tr>"
        elif lang == "ta":
            fhdr = "<tr><th>FII பிரிவு (NSE fii_stats)</th><th class='num'>வாங்கல் (₹கோடி)</th><th class='num'>விற்பனை (₹கோடி)</th><th class='num'>நிகரம் (₹கோடி)</th><th class='num'>நிகர ஒப்பந்தம்</th><th class='num'>EOD OI (1D Δ)</th></tr>"
        else:
            fhdr = "<tr><th>FII വിഭാഗം (NSE fii_stats)</th><th class='num'>വാങ്ങൽ (₹കോടി)</th><th class='num'>വിൽപ്പന (₹കോടി)</th><th class='num'>നെറ്റ് (₹കോടി)</th><th class='num'>നെറ്റ് കരാർ</th><th class='num'>EOD OI (1D Δ)</th></tr>"
        parts.append(f"<table><thead>{fhdr}</thead><tbody>{''.join(frows)}</tbody></table>")

    # BSE 4-Participant Sensex OI Table
    if bse_blk:
        brows = []
        for p in PARTICIPANTS:
            r = bse_blk["rows"][p]
            brows.append(
                f"<tr><td><b>{p}</b></td>"
                f"<td class='num {_cls(r['if_net'])}'>{r['if_net']:+,} ({r['d_if']:+,})</td>"
                f"<td class='num {_cls(r['ic_net'])}'>{r['ic_net']:+,} ({r['d_ic']:+,})</td>"
                f"<td class='num {_cls(r['ip_net'])}'>{r['ip_net']:+,} ({r['d_ip']:+,})</td>"
                f"<td class='num {_cls(r['d_comb'])}'><b>{r['d_comb']:+,}</b></td></tr>"
            )
        if lang == "en":
            bhdr = f"<tr><th>BSE 4-Part Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f})</th><th class='num'>Idx Fut (1D Δ)</th><th class='num'>Idx Calls (1D Δ)</th><th class='num'>Idx Puts (1D Δ)</th><th class='num'>1D CombIdx</th></tr>"
            note = f"FII+Pro BSE Swing: <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_en']}</b>"
        elif lang == "ta":
            bhdr = f"<tr><th>BSE 4-பங்கேற்பாளர் Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f})</th><th class='num'>Idx Fut (1D Δ)</th><th class='num'>Idx Calls (1D Δ)</th><th class='num'>Idx Puts (1D Δ)</th><th class='num'>1D CombIdx</th></tr>"
            note = f"FII+Pro BSE மாற்றம்: <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_ta']}</b>"
        else:
            bhdr = f"<tr><th>BSE 4-പങ്കാളി Sensex/Index OI (PCR {bse_blk['pcr_prev']:.3f} → {bse_blk['pcr_curr']:.3f})</th><th class='num'>Idx Fut (1D Δ)</th><th class='num'>Idx Calls (1D Δ)</th><th class='num'>Idx Puts (1D Δ)</th><th class='num'>1D CombIdx</th></tr>"
            note = f"FII+Pro BSE മാറ്റം: <b>{bse_blk['fii_pro_swing']:+,d}</b> vs Client <b>{bse_blk['cl_swing']:+,d}</b> | Call Shorts {bse_blk['fii_pro_cs']:+,d} | Put Shorts {bse_blk['fii_pro_ps']:+,d} | <b>{bse_blk['bias_ml']}</b>"
        parts.append(f"<table><thead>{bhdr}</thead><tbody>{''.join(brows)}</tbody></table><div class='muted' style='margin-bottom:6px;'>{note}</div>")

    return "\n".join(parts)
