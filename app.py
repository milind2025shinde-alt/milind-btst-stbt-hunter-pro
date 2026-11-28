from flask import Flask, request, jsonify, Response
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

app = Flask(__name__)

UNIVERSE = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS", "LT",
    "BHARTIARTL", "ITC", "AXISBANK", "KOTAKBANK", "HINDUNILVR",
    "BAJFINFINANCE", "BAJAJFINSV", "MARUTI", "M&M", "TATAMOTORS",
    "TATASTEEL", "JSWSTEEL", "SUNPHARMA", "NTPC", "POWERGRID", "ONGC",
    "COALINDIA", "ADANIPORTS", "ADANIENT", "ULTRACEMCO", "GRASIM", "CIPLA",
    "DRREDDY", "WIPRO", "HCLTECH", "TECHM", "TRENT", "TITAN",
    "INDUSINDBK", "NESTLEIND", "ASIANPAINT", "EICHERMOT", "HEROMOTOCO",
    "TVSMOTOR", "BEL", "HAL", "IRCTC", "DLF", "VBL", "ZOMATO", "JIOFIN",
    "PFC", "RECLTD"
]
MAX_WORKERS = 6
SCAN_LOCK = threading.Lock()



HTML = r'''<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MILIND BTST / STBT HUNTER PRO</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#071426;color:#edf3fb;font-family:Arial,sans-serif;padding:16px}
.wrap{max-width:1100px;margin:auto}.title{font-size:24px;font-weight:800}.title span{color:#f4bf58}
.sub{color:#a8bad0;margin:8px 0 20px}.card{background:#142640;border:1px solid #2b4262;border-radius:18px;padding:18px;margin-bottom:16px}
h2{margin:0 0 12px}.desc{color:#a8bad0;line-height:1.5}.buttons{display:flex;gap:10px;margin-top:16px}
.side{flex:1;border:0;border-radius:12px;padding:14px;font-weight:bold;font-size:17px;background:#263d5d;color:white;cursor:pointer}
.active,.scan{background:#1976e8}.scan{width:100%;border:0;border-radius:12px;padding:17px;margin-top:12px;color:white;font-weight:bold;font-size:18px;cursor:pointer}
.scan:disabled{opacity:.6;cursor:wait}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.stat{background:#142640;border:1px solid #2b4262;border-radius:14px;padding:14px;color:#a8bad0}.stat b{display:block;color:white;font-size:24px;margin-top:8px}
.notice{background:#203a59;padding:14px;border-radius:12px;margin:15px 0;color:#f3c66a;display:none}.tablewrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:900px}th,td{text-align:left;padding:10px;border-bottom:1px solid #2b4262;white-space:nowrap}th{color:#a8bad0}
small{color:#a8bad0;line-height:1.6}@media(max-width:600px){.stats{grid-template-columns:1fr}.title{font-size:20px}}
</style></head><body><div class="wrap">
<div class="title">MILIND <span>BTST / STBT HUNTER PRO</span></div><div class="sub">NSE daily momentum shortlist · Data may be delayed or unavailable</div>
<div class="card"><h2>Scan BTST & STBT candidates</h2><div class="desc">Trend (EMA20/EMA50), RSI, relative volume, ATR risk levels, and 20-session breakout/breakdown. Screening signals only—not trade recommendations.</div>
<div class="buttons"><button id="b" class="side active" onclick="pick('BTST')">🟢 BTST</button><button id="s" class="side" onclick="pick('STBT')">🔴 STBT</button></div>
<button id="scanBtn" class="scan" onclick="scan()">⚡ SCAN NOW</button><p id="loading" style="display:none">Scanning symbols… this may take a little time.</p></div>
<div class="stats"><div class="stat">Symbols<b id="u">—</b></div><div class="stat">Data received<b id="r">—</b></div><div class="stat">Candidates<b id="t">—</b></div></div>
<div id="n" class="notice"></div><div class="card tablewrap"><table><thead><tr>
<th>Rank</th><th>Symbol</th><th>Price</th><th>Signal</th><th>Score</th><th>RSI</th><th>Rel Vol</th><th>Entry</th><th>SL</th><th>Target 1</th><th>Target 2</th>
</tr></thead><tbody id="rows"><tr><td colspan="11">Press SCAN NOW to begin.</td></tr></tbody></table></div>
<small>Method: EMA20/EMA50 trend, RSI14, volume vs 20-session average, prior 20-session high/low breakout, and ATR14-based risk levels. Confirm liquidity, corporate news, and overnight gap risk independently. For STBT, verify short-selling/derivatives eligibility and broker rules. Market data delays/availability may vary.</small></div>
<script>
let side='BTST';
function pick(x){side=x;document.getElementById('b').classList.toggle('active',x==='BTST');document.getElementById('s').classList.toggle('active',x==='STBT')}
async function scan(){const btn=document.getElementById('scanBtn'),loading=document.getElementById('loading'),notice=document.getElementById('n'),rows=document.getElementById('rows');btn.disabled=true;loading.style.display='block';notice.style.display='none';rows.innerHTML='<tr><td colspan="11">Scanning…</td></tr>';
try{const res=await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});const data=await res.json();if(!res.ok)throw new Error(data.error||('HTTP '+res.status));
document.getElementById('u').textContent=data.scanned;document.getElementById('r').textContent=data.received;document.getElementById('t').textContent=data.candidates;
notice.style.display='block';notice.textContent=`${data.side} scan · ${data.timestamp} · ${data.errors} data errors · ${data.note}`;rows.innerHTML='';if(!data.results.length){rows.innerHTML='<tr><td colspan="11">No results available. Try again later.</td></tr>';return}
data.results.forEach((x,i)=>{const tr=document.createElement('tr'),signalColor=side==='BTST'?'#5ce69c':'#ff697b';tr.innerHTML=`<td>${i+1}</td><td><b>${x.symbol}</b></td><td>₹${x.price}</td><td style="color:${signalColor}">${x.signal}</td><td><b>${x.score}/100</b></td><td>${x.rsi}</td><td>${x.relvol}x</td><td>₹${x.entry}</td><td>₹${x.sl}</td><td>₹${x.target1}</td><td>₹${x.target2}</td>`;rows.appendChild(tr)})
}catch(err){notice.style.display='block';notice.textContent='Scan failed: '+err.message+' — check backend, internet, and data provider.';rows.innerHTML='<tr><td colspan="11">Could not scan. Check backend logs.</td></tr>'}finally{btn.disabled=false;loading.style.display='none'}}
</script></body></html>'''


def _clean_download_frame(df):
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df



def _rsi(series, period=14):
    delta = series.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    result = 100 - (100 / (1 + rs))
    result = result.where(avg_loss != 0, 100)
    result = result.where(avg_gain != 0, 0)
    result = result.where(~((avg_gain == 0) & (avg_loss == 0)), 50)
    return result


def scan_stock(sym, side):
    df = yf.download(sym + ".NS", period="6mo", interval="1d", auto_adjust=True,
                   progress=False, threads=False, timeout=12)
    df = _clean_download_frame(df)
    if df is None or len(df) < 60:
        return None

    close = df["Close"].dropna()
    high = df["High"].dropna()
    low = df["Low"].dropna()
    volume = df["Volume"].dropna()
    if min(len(close), len(high), len(low), len(volume)) < 55:
        return None

    last = float(close.iloc[-1])
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    rsi = float(_rsi(close, 14).iloc[-1])
    prev_close = close.shift(1)
    true_range = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = float(true_range.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean().iloc[-1])
    avg_vol = float(volume.iloc[-21:-1].mean())
    relvol = float(volume.iloc[-1] / avg_vol) if avg_vol > 0 else 0.0
    prior_high = float(high.iloc[-21:-1].max())
    prior_low = float(low.iloc[-21:-1].min())

    score = 0
    if side == "BTST":
        if last > ema20: score += 20
        if ema20 > ema50: score += 20
        if 52 <= rsi <= 68: score += 20
        elif 48 <= rsi < 52 or 68 < rsi <= 72: score += 10
        if relvol >= 1.5: score += 20
        elif relvol >= 1.15: score += 10
        if last > prior_high: score += 20
        candidate = score >= 60 and last > ema20 and ema20 > ema50
        signal = "BTST CANDIDATE" if candidate else "WATCH"
        risk = max(atr * 1.2, last * 0.008)
        entry, sl, target1, target2 = last, last - risk, last + risk * 1.5, last + risk * 2
    else:
        if last < ema20: score += 20
        if ema20 < ema50: score += 20
        if 32 <= rsi <= 48: score += 20
        elif 28 <= rsi < 32 or 48 < rsi <= 52: score += 10
        if relvol >= 1.5: score += 20
        elif relvol >= 1.15: score += 10
        if last < prior_low: score += 20
        candidate = score >= 60 and last < ema20 and ema20 < ema50
        signal = "STBT CANDIDATE" if candidate else "WATCH"
        risk = max(atr * 1.2, last * 0.008)
        entry, sl, target1, target2 = last, last + risk, last - risk * 1.5, last - risk * 2

    return {
        "symbol": sym, "price": round(last, 2), "signal": signal, "score": int(score),
        "rsi": round(rsi, 1), "relvol": round(relvol, 2), "entry": round(entry, 2),
        "sl": round(sl, 2), "target1": round(target1, 2), "target2": round(target2, 2),
        "atr": round(atr, 2)
    }



@app.route("/")
def home():
    return Response(HTML, mimetype="text/html")



@app.route("/api/scan", methods=["POST"])
def api_scan():
    payload = request.get_json(silent=True) or {}
    side = str(payload.get("side", "BTST")).upper()
    if side not in ("BTST", "STBT"):
        return jsonify({"error": "Invalid side. Use BTST or STBT."}), 400
    if not SCAN_LOCK.acquire(blocking=False):
        return jsonify({"error": "A scan is already running. Please wait."}), 429

    found, errors = [], 0
    try:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {pool.submit(scan_stock, symbol, side): symbol for symbol in UNIVERSE}
            for future in as_completed(futures):
                try:
                    result = future.result()
                    if result is not None:
                        found.append(result)
                    else:
                        errors += 1
                except Exception:
                    errors += 1

        found.sort(key=lambda item: (item["signal"].endswith("CANDIDATE"), item["score"], item["relvol"]), reverse=True)
        candidates = [item for item in found if item["signal"].endswith("CANDIDATE")]
        results = candidates[:10]
        if len(results) < 10:
            results.extend([item for item in found if item["signal"] == "WATCH"][:10 - len(results)])

        return jsonify({
            "side": side, "scanned": len(UNIVERSE), "received": len(found), "errors": errors,
            "candidates": len(candidates), "timestamp": datetime.now().strftime("%d-%b-%Y %H:%M"),
            "results": results[:10],
            "note": "Candidates first; WATCH rows fill remaining slots if fewer than 10 candidates."
        })
    finally:
        SCAN_LOCK.release()



@app.route("/health")
def health():
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})



if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000, threaded=True)
