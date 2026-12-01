from flask import Flask, request, jsonify
import os, threading, time, logging, json
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import requests

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
IST = ZoneInfo("Asia/Kolkata")

UNIVERSE = [
    "RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL","ITC","AXISBANK",
    "KOTAKBANK","BAJFINANCE","HINDUNILVR","MARUTI","TMPV","TMCV","TATASTEEL","JSWSTEEL","SUNPHARMA",
    "NTPC","POWERGRID","ONGC","COALINDIA","ADANIENT","ADANIPORTS","WIPRO","TECHM","HCLTECH","ULTRACEMCO",
    "TITAN","ASIANPAINT","M&M","BAJAJFINSV","TRENT","INDUSINDBK","GRASIM","CIPLA","DRREDDY","EICHERMOT",
    "DIVISLAB","BPCL","IOC","HDFCLIFE","SBILIFE","HEROMOTOCO","APOLLOHOSP","NESTLEIND","BEL","CHOLAFIN","CANBK"
]
TEJ_BASE = "https://api.tejhq.dev/v1"
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}.NS"
CANDIDATE_FILE = os.getenv("CANDIDATE_FILE", "btst_stbt_candidates.json")
SYMBOL_ALIASES = {"TMPV": ["TMPV", "TATAMOTORS"], "TMCV": ["TMCV", "TATAMOTORSCV"]}

scan_lock = threading.Lock()
scan_state = {"id": None, "state": "idle", "side": "BTST", "started": None, "finished": None, "results": [], "errors": [], "scanned": 0, "total": 0, "success_count": 0, "error_count": 0, "provider": "TejHQ EOD + Yahoo daily fallback"}
intraday_lock = threading.Lock()
intraday_state = {"id": None, "state": "idle", "started": None, "finished": None, "results": [], "errors": [], "scanned": 0, "total": 0, "success_count": 0, "error_count": 0, "provider": "Yahoo Finance 5m (unofficial)"}



def candidate_path(side):
    base, ext = os.path.splitext(CANDIDATE_FILE)
    return f"{base}_{side.lower()}{ext or '.json'}"


def save_candidates(side, results, scan_date):
    try:
        payload = {"scan_date": scan_date, "side": side, "candidates": results[:10]}
        with open(candidate_path(side), "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
    except Exception as e:
        logging.warning("Candidate save failed: %s", e)


def load_candidates(side=None):
    path = candidate_path(side) if side in ("BTST", "STBT") else CANDIDATE_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {"scan_date": None, "side": side, "candidates": []}
    except Exception:
        return {"scan_date": None, "side": side, "candidates": []}


def normalize_ohlcv(payload):
    rows = payload.get("data", payload.get("rows", [])) if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("Unexpected OHLCV response format")
    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError("No rows returned")
    df = df.rename(columns=lambda c: str(c).lower().strip().replace(" ", "_"))
    date_candidates = ["date", "trade_date", "tradedate", "timestamp", "datetime"]
    for c in date_candidates:
        if c in df.columns and "date" not in df.columns:
            df = df.rename(columns={c: "date"})
            break
    required = ["close", "high", "low", "volume"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError("Missing fields: " + ", ".join(missing))
    for c in ["open", "high", "low", "close", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.sort_values("date")
    df = df.dropna(subset=required).reset_index(drop=True)
    return df


def fetch_ohlcv(symbol):
    aliases = SYMBOL_ALIASES.get(symbol, [symbol])
    last_error = None
    for provider_symbol in aliases:
        url = f"{TEJ_BASE}/ohlcv/nse/{provider_symbol}"
        for attempt in range(3):
            try:
                r = requests.get(url, headers={"User-Agent": "Milind-BTST-STBT-Hunter-Pro/4.0"}, timeout=20)
                if r.status_code == 429:
                    time.sleep(5 + 3 * attempt)
                    continue
                r.raise_for_status()
                df = normalize_ohlcv(r.json())
                if len(df) < 55:
                    raise ValueError(f"Insufficient candles: {len(df)} (need 55+)")
                return df, f"TejHQ ({provider_symbol})"
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
    try:
        df, _ = fetch_yahoo_chart(symbol, period="1y", interval="1d")
        df = df.rename(columns={"timestamp": "date"})
        if len(df) >= 55:
            return df, "Yahoo Finance daily fallback"
    except Exception as exc:
        last_error = exc
    raise RuntimeError(str(last_error)[:180] if last_error else "OHLCV fetch failed")


def fetch_yahoo_chart(symbol, period="5d", interval="5m"):
    url = YAHOO_CHART.format(symbol)
    params = {"range": period, "interval": interval, "includePrePost": "false"}
    r = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=18)
    r.raise_for_status()
    j = r.json()
    chart = j.get("chart", {})
    results = chart.get("result")
    if not results:
        raise RuntimeError(chart.get("error", {}).get("description", "Yahoo chart data unavailable"))
    result = results[0]
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    ts = result.get("timestamp", [])
    if not ts:
        raise RuntimeError("No Yahoo candles returned")
    df = pd.DataFrame({
        "timestamp": pd.to_datetime(ts, unit="s", utc=True).tz_convert(IST),
        "open": quote.get("open", []), "high": quote.get("high", []),
        "low": quote.get("low", []), "close": quote.get("close", []),
        "volume": quote.get("volume", [])
    })
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    df["volume"] = df["volume"].fillna(0)
    if df.empty:
        raise RuntimeError("Intraday candles empty")
    prev = float(result.get("meta", {}).get("previousClose", 0) or 0)
    return df, prev


def calculate_rsi(series, period=14):
    delta = series.diff()
    gains = delta.clip(lower=0).rolling(period).mean()
    losses = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gains / losses.replace(0, pd.NA)
    return (100 - (100 / (1 + rs))).fillna(50)


def analyze_stock(symbol, side):
    df, provider = fetch_ohlcv(symbol)
    close, high, low, vol = df.close, df.high, df.low, df.volume
    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()
    df["rsi14"] = calculate_rsi(close)
    df["avgvol20"] = vol.rolling(20).mean()
    df["relvol"] = vol / df.avgvol20.replace(0, pd.NA)
    df["atr14"] = (high - low).rolling(14).mean()
    last, prev = df.iloc[-1], df.iloc[-2]
    recent_high = high.iloc[-21:-1].max()
    recent_low = low.iloc[-21:-1].min()
    price, e20, e50, rsi = float(last.close), float(last.ema20), float(last.ema50), float(last.rsi14)
    rv = float(last.relvol) if pd.notna(last.relvol) else 0.0
    atr = float(last.atr14) if pd.notna(last.atr14) and float(last.atr14) > 0 else price * 0.02
    pct = (price / float(prev.close) - 1) * 100 if float(prev.close) else 0
    score, reasons = 0, []
    if side == "BTST":
        if price > e20: score += 20; reasons.append("Price above EMA20")
        if e20 > e50: score += 20; reasons.append("EMA20 above EMA50")
        if 52 <= rsi <= 70: score += 15; reasons.append("RSI bullish zone")
        if rv >= 1.2: score += 15; reasons.append("Relative volume >=1.2")
        if price >= recent_high: score += 20; reasons.append("20-day high breakout")
        if pct > 0: score += 10; reasons.append("Positive daily momentum")
        sl, t1, t2 = price - 1.5 * atr, price + 1.5 * atr, price + 3 * atr
    else:
        if price < e20: score += 20; reasons.append("Price below EMA20")
        if e20 < e50: score += 20; reasons.append("EMA20 below EMA50")
        if 30 <= rsi <= 48: score += 15; reasons.append("RSI bearish zone")
        if rv >= 1.2: score += 15; reasons.append("Relative volume >=1.2")
        if price <= recent_low: score += 20; reasons.append("20-day low breakdown")
        if pct < 0: score += 10; reasons.append("Negative daily momentum")
        sl, t1, t2 = price + 1.5 * atr, price - 1.5 * atr, price - 3 * atr
    setup = "ELITE" if score >= 90 else "STRONG" if score >= 80 else "GOOD" if score >= 65 else "WATCH" if score >= 50 else "REJECT"
    data_date = str(last.get("date", ""))[:10] if "date" in df.columns else "N/A"
    try:
        data_age_days = (datetime.now(IST).date() - pd.Timestamp(data_date).date()).days
    except Exception:
        data_age_days = 999
    fresh = data_age_days <= 4  # weekend/holiday allowance; older data is excluded
    if not fresh:
        reasons.append(f"STALE DATA: {data_age_days} calendar days old")
    risk = abs(price - sl)
    rr1, rr2 = (abs(t1 - price) / risk if risk else 0), (abs(t2 - price) / risk if risk else 0)
    return {"symbol": symbol, "price": round(price, 2), "change_pct": round(pct, 2), "rsi": round(rsi, 1), "relvol": round(rv, 2), "ema20": round(e20, 2), "ema50": round(e50, 2), "score": score, "setup": setup, "signal": side, "entry": round(price, 2), "stop_loss": round(sl, 2), "target1": round(t1, 2), "target2": round(t2, 2), "atr14": round(atr, 2), "rr1": round(rr1, 2), "rr2": round(rr2, 2), "reasons": reasons, "data_date": data_date, "data_age_days": data_age_days, "fresh": fresh, "provider": provider}


def scan_worker(scan_id, side):
    results, errors, total = [], [], len(UNIVERSE)
    with scan_lock:
        scan_state.update({"id": scan_id, "state": "running", "side": side, "started": datetime.now(IST).isoformat(), "finished": None, "results": [], "errors": [], "scanned": 0, "total": total, "success_count": 0, "error_count": 0})
    for i, symbol in enumerate(UNIVERSE):
        try:
            item = analyze_stock(symbol, side)
            if item.get("fresh", False): results.append(item)
            else: errors.append({"symbol": symbol, "error": f"Stale data excluded: {item.get('data_date')} ({item.get('data_age_days')} days old)"})
        except Exception as exc:
            errors.append({"symbol": symbol, "error": str(exc)[:180]})
            logging.warning("EOD failed %s: %s", symbol, str(exc)[:180])
        ranked = sorted(results, key=lambda x: x["score"], reverse=True)
        scan_date = datetime.now(IST).strftime("%Y-%m-%d")
        save_candidates(side, ranked, scan_date)  # save after each symbol: partial progress survives
        with scan_lock:
            scan_state.update({"scanned": i + 1, "results": ranked[:10], "errors": errors[-20:], "success_count": len(results), "error_count": len(errors)})
        if i < total - 1: time.sleep(1.2)
    sorted_results = sorted(results, key=lambda x: x["score"], reverse=True)
    scan_date = datetime.now(IST).strftime("%Y-%m-%d")
    save_candidates(side, sorted_results, scan_date)
    with scan_lock:
        scan_state.update({"state": "completed", "finished": datetime.now(IST).isoformat(), "results": sorted_results[:10], "errors": errors, "scanned": total, "total": total, "success_count": len(results), "error_count": len(errors)})
    logging.info("EOD scan %s complete: %d success, %d errors", side, len(results), len(errors))


def intraday_analyze(symbol):
    df, _ = fetch_yahoo_chart(symbol, period="60d", interval="5m")
    now = pd.Timestamp.now(tz=IST)
    today = df[df.timestamp.dt.date == now.date()].copy()
    today = today[today.timestamp + pd.Timedelta(minutes=5) <= now]  # drop forming candle
    if len(today) < 3: raise RuntimeError("Need at least 3 completed 5-minute candles today")
    today = today.reset_index(drop=True)
    today["ema20"] = today.close.ewm(span=20, adjust=False).mean()
    today["ema50"] = today.close.ewm(span=50, adjust=False).mean()
    today["rsi14"] = calculate_rsi(today.close)
    today["typical"] = (today.high + today.low + today.close) / 3
    cumvol = today.volume.cumsum().replace(0, pd.NA)
    today["vwap"] = (today.typical * today.volume).cumsum() / cumvol
    full_five = df.set_index("timestamp")
    bars15 = full_five.resample("15min", origin="start_day").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
    bars15 = bars15[bars15.index + pd.Timedelta(minutes=15) <= now]
    sma_series = bars15.close.rolling(200, min_periods=200).mean()
    sma200_15 = float(sma_series.iloc[-1]) if len(sma_series) >= 200 and pd.notna(sma_series.iloc[-1]) else None
    last = today.iloc[-1]
    price, ema20, ema50, rsi = float(last.close), float(last.ema20), float(last.ema50), float(last.rsi14)
    vwap = float(last.vwap) if pd.notna(last.vwap) else price
    avgvol = float(today.volume.tail(20).mean()) if len(today) >= 2 else 0
    relvol = float(today.volume.iloc[-1] / avgvol) if avgvol else 0
    score, reasons = 0, []
    if price > ema20: score += 15; reasons.append("Price above EMA20")
    if ema20 > ema50: score += 15; reasons.append("EMA20 above EMA50")
    if price > vwap: score += 20; reasons.append("Above VWAP")
    if 50 <= rsi <= 70: score += 15; reasons.append("RSI bullish range")
    if relvol >= 1.3: score += 15; reasons.append("5m volume expansion")
    if len(today) >= 3 and price > float(today.high.iloc[:3].max()): score += 20; reasons.append("Break of first 15m high")
    trend = "15m SMA200 unavailable (200 bars not loaded)"
    if sma200_15 is not None:
        if price > sma200_15: score += 10; trend = "Above 15m SMA200"
        else: trend = "Below 15m SMA200"
        reasons.append(trend)
    else:
        reasons.append("15m SMA200 needs 200 completed bars; not a hard rejection")
    setup = "STRONG" if score >= 75 else "GOOD" if score >= 60 else "WATCH" if score >= 40 else "WEAK"
    atr = float((today.high - today.low).tail(14).mean()) if len(today) >= 14 else max(price * 0.005, 0.01)
    entry, sl, t1, t2 = price, price - 1.5 * atr, price + 1.5 * atr, price + 3 * atr
    return {"symbol": symbol, "price": round(price, 2), "score": score, "setup": setup, "entry": round(entry, 2), "stop_loss": round(sl, 2), "target1": round(t1, 2), "target2": round(t2, 2), "ema20": round(ema20, 2), "ema50": round(ema50, 2), "vwap": round(vwap, 2), "rsi": round(rsi, 1), "relvol": round(relvol, 2), "sma200_15m": round(sma200_15, 2) if sma200_15 is not None else None, "sma200_status": trend, "completed_5m_candles": len(today), "completed_15m_candles": len(bars15), "data_time": today.timestamp.iloc[-1].isoformat(), "provider": "Yahoo Finance 5m (unofficial)", "reasons": reasons}


def intraday_worker(scan_id):
    results, errors, total = [], [], len(UNIVERSE)
    with intraday_lock:
        intraday_state.update({"id": scan_id, "state": "running", "started": datetime.now(IST).isoformat(), "finished": None, "results": [], "errors": [], "scanned": 0, "total": total, "success_count": 0, "error_count": 0})
    for i, symbol in enumerate(UNIVERSE):
        try: results.append(intraday_analyze(symbol))
        except Exception as exc:
            errors.append({"symbol": symbol, "error": str(exc)[:180]})
            logging.warning("Intraday failed %s: %s", symbol, str(exc)[:180])
        ranked = sorted(results, key=lambda x: x["score"], reverse=True)
        with intraday_lock:
            intraday_state.update({"scanned": i + 1, "results": ranked[:10], "errors": errors[-20:], "success_count": len(results), "error_count": len(errors)})
        if i < total - 1: time.sleep(0.35)
    ranked = sorted(results, key=lambda x: x["score"], reverse=True)
    with intraday_lock:
        intraday_state.update({"state": "completed", "finished": datetime.now(IST).isoformat(), "results": ranked[:10], "errors": errors, "scanned": total, "total": total, "success_count": len(results), "error_count": len(errors)})
    logging.info("Intraday scan complete: %d success, %d errors", len(results), len(errors))


@app.route("/")
def home():
    return '''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>MILIND BTST/STBT HUNTER PRO</title><style>
    body{margin:0;background:#0b1220;color:#e9f0ff;font-family:Arial}header{padding:18px;background:#121d31;border-bottom:1px solid #283852}h1{font-size:20px;margin:0;color:#67d6ff}.sub{color:#9fb2cc;font-size:12px;margin-top:5px}main{padding:14px;max-width:900px;margin:auto}.controls{display:flex;gap:10px;margin:12px 0}button{border:0;border-radius:10px;padding:13px;flex:1;font-weight:bold;color:#08121f;background:#67d6ff;cursor:pointer}button.secondary{background:#ffb86b}button.opening{background:#8fe0a7}button.intraday{background:#bda7ff}.status{background:#131e31;padding:12px;border-radius:12px;margin:12px 0;color:#a9bdd8}.card{background:#142139;border:1px solid #253752;border-radius:12px;padding:13px;margin:10px 0}.row{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap}.symbol{font-size:17px;font-weight:bold}.score{color:#67d6ff;font-weight:bold}small{color:#a7bad4}.pill{font-size:11px;background:#263852;padding:4px 7px;border-radius:7px}.good{color:#72e2a5}.bad{color:#ff8d94}.strong{color:#72e2a5;font-weight:bold}.watch{color:#ffd36a;font-weight:bold}.weak{color:#ff9a9a;font-weight:bold}.elite{color:#c8a7ff;font-weight:bold}.errors{background:#1b2435;padding:12px;border-radius:10px;margin-top:12px}.topbox{border:1px solid #8fe0a7;background:#182b2b;padding:12px;border-radius:12px;margin:10px 0}.rank{color:#ffdc80;font-weight:bold}.muted{color:#91a6c2}
    </style></head><body><header><h1>MILIND BTST/STBT HUNTER PRO</h1><div class="sub">EOD candidates • Intraday 5m • 15m SMA200 • VWAP • EMA • RSI • Volume</div></header><main>
    <div class="controls"><button onclick="startScan('BTST')">SCAN BTST</button><button class="secondary" onclick="startScan('STBT')">SCAN STBT</button></div>
    <div class="controls"><button class="intraday" onclick="startIntraday()">SCAN INTRADAY NOW</button></div>
    <div class="controls"><button class="opening" onclick="checkOpening('BTST')">CHECK BTST OPENING</button><button class="opening" onclick="checkOpening('STBT')">CHECK STBT OPENING</button></div>
    <div id="status" class="status">Ready. Run BTST/STBT after market close; use Intraday scan during market hours.</div><div id="results"></div><div id="intraday"></div><div id="opening"></div><div id="errors"></div>
    <script>let activeId=null,busy=false,intraId=null,intraBusy=false;const setupClass=s=>s==='ELITE'?'elite':s==='STRONG'?'strong':s==='GOOD'?'good':s==='WATCH'?'watch':'weak';
    async function startScan(side){if(busy){alert('EOD scan already running. Wait for it to finish.');return;}document.getElementById('results').innerHTML='';document.getElementById('opening').innerHTML='';document.getElementById('errors').innerHTML='';document.getElementById('status').innerText='Starting '+side+' scan…';try{let r=await fetch('/api/scan/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});let d=await r.json();if(!r.ok){document.getElementById('status').innerText=d.error||'Cannot start';return;}activeId=d.id;busy=true;pollEod();}catch(e){busy=false;document.getElementById('status').innerText='Network error: '+e;}}
    async function startIntraday(){if(intraBusy){alert('Intraday scan already running. Wait.');return;}document.getElementById('intraday').innerHTML='Starting intraday scan…';try{let r=await fetch('/api/intraday/start',{method:'POST'});let d=await r.json();if(!r.ok){document.getElementById('intraday').innerHTML=d.error||'Cannot start';return;}intraId=d.id;intraBusy=true;pollIntra();}catch(e){intraBusy=false;document.getElementById('intraday').innerHTML='Network error: '+e;}}
    function renderEod(items,side){let top=(items||[]).filter(x=>x.score>=65).slice(0,5);let topCard=top.length?`<div class="topbox"><div class="rank">TOP ${side} PICKS (Score 65+)</div><p>${top.map((x,i)=>`${i+1}. <b>${x.symbol}</b> — ${x.score}/100 (${x.setup})`).join('<br>')}</p></div>`:'';return topCard+(items||[]).map(x=>`<div class="card"><div class="row"><span class="symbol">${x.symbol}</span><span class="score">Score ${x.score}/100</span><span class="${setupClass(x.setup)}">${x.setup}</span></div><div class="row"><span>₹${x.price} <span class="${x.change_pct>=0?'good':'bad'}">${x.change_pct}%</span></span><span class="pill">${x.signal}</span></div><small>RSI ${x.rsi} • RelVol ${x.relvol} • EMA20 ${x.ema20} • EMA50 ${x.ema50} • ATR ${x.atr14}</small><div class="row"><span>Entry ₹${x.entry}</span><span class="bad">SL ₹${x.stop_loss}</span></div><div class="row"><span class="good">Target 1 ₹${x.target1} (R:R ${x.rr1})</span><span class="good">Target 2 ₹${x.target2} (R:R ${x.rr2})</span></div><p>${(x.reasons||[]).join(' · ')}</p><small>Data date: ${x.data_date} • ${x.provider||''}</small></div>`).join('');}
    function renderIntra(items){let top=(items||[]).slice(0,5);let box=top.length?`<div class="topbox"><b>TOP 5 INTRADAY (Ranked)</b><br>${top.map((x,i)=>`${i+1}. <b>${x.symbol}</b> — ${x.score}/100 (${x.setup})`).join('<br>')}</div>`:'';return box+(items||[]).map(x=>`<div class="card"><div class="row"><b class="symbol">${x.symbol}</b><b class="score">${x.score}/100</b><b class="${setupClass(x.setup)}">${x.setup}</b></div><div class="row"><span>Last ₹${x.price}</span><span>VWAP ₹${x.vwap}</span></div><small>EMA20 ₹${x.ema20} • EMA50 ₹${x.ema50} • RSI ${x.rsi} • RelVol ${x.relvol}</small><div class="row"><span>15m SMA200: ${x.sma200_15m===null?'Not enough candles':('₹'+x.sma200_15m)}</span><span>${x.completed_5m_candles} completed 5m bars</span></div><div class="row"><span>Entry ₹${x.entry}</span><span class="bad">SL ₹${x.stop_loss}</span></div><div class="row"><span class="good">T1 ₹${x.target1}</span><span class="good">T2 ₹${x.target2}</span></div><p>${(x.reasons||[]).join(' · ')}</p><small>Data time: ${x.data_time} • ${x.provider}</small></div>`).join('');}
    async function pollEod(){if(!activeId)return;try{let r=await fetch('/api/scan/status?id='+encodeURIComponent(activeId));let d=await r.json();document.getElementById('status').innerText=`${d.side} • ${d.state} • ${d.scanned}/${d.total} scanned • success ${d.success_count} • errors ${d.error_count} • ${d.provider}`;document.getElementById('results').innerHTML=renderEod(d.results||[],d.side);document.getElementById('errors').innerHTML=d.state==='completed'?`<details class="errors"><summary>Data errors (${(d.errors||[]).length}) — tap to view</summary>${(d.errors||[]).map(e=>`<p><b>${e.symbol}</b>: ${e.error}</p>`).join('')}</details>`:'';if(d.state==='running')setTimeout(pollEod,1600);else busy=false;}catch(e){busy=false;document.getElementById('status').innerText='Polling error: '+e;}}
    async function pollIntra(){if(!intraId)return;try{let r=await fetch('/api/intraday/status?id='+encodeURIComponent(intraId));let d=await r.json();document.getElementById('intraday').innerHTML=`<div class="status">INTRADAY • ${d.state} • ${d.scanned}/${d.total} • success ${d.success_count} • errors ${d.error_count}</div>`+renderIntra(d.results||[])+(d.state==='completed'&&d.errors.length?`<details class="errors"><summary>Intraday errors (${d.errors.length})</summary>${d.errors.map(e=>`<p><b>${e.symbol}</b>: ${e.error}</p>`).join('')}</details>`:'');if(d.state==='running')setTimeout(pollIntra,1800);else intraBusy=false;}catch(e){intraBusy=false;document.getElementById('intraday').innerHTML='Polling error: '+e;}}
    async function checkOpening(side){document.getElementById('opening').innerHTML='Checking intraday data…';try{let r=await fetch('/api/opening/check?side='+side,{method:'POST'});let d=await r.json();if(!r.ok){document.getElementById('opening').innerHTML=`<div class="card">${d.error||'Opening check failed'}</div>`;return;}document.getElementById('opening').innerHTML=`<div class="topbox"><b>Opening Analyzer — ${d.scan_date||'Saved candidates'} (${d.side||''})</b><br><small>Yahoo 5m data may be delayed or rate-limited.</small></div>`+(d.results||[]).map(x=>`<div class="card"><div class="row"><b class="symbol">${x.symbol}</b><b class="${x.status==='READY'?'strong':x.status==='GAP RISK'?'bad':'watch'}">${x.status}</b></div><div class="row"><span>Prev close ₹${x.previous_close}</span><span>Open ₹${x.open} (Gap ${x.gap_pct}%)</span></div><div class="row"><span>Last ₹${x.last_price}</span><span>VWAP ₹${x.vwap}</span></div><div class="row"><span>15m OR High ₹${x.opening_range_high}</span><span>OR Low ₹${x.opening_range_low}</span></div><div class="row"><span>Entry ₹${x.entry}</span><span class="bad">SL ₹${x.stop_loss}</span></div><div class="row"><span class="good">T1 ₹${x.target1}</span><span class="good">T2 ₹${x.target2}</span></div><p>${(x.reasons||[]).join(' · ')}</p><small>${x.checked_at} • ${x.data_provider}</small></div>`).join('')+(d.errors&&d.errors.length?`<details class="errors"><summary>Opening errors (${d.errors.length})</summary>${d.errors.map(e=>`<p><b>${e.symbol}</b>: ${e.error}</p>`).join('')}</details>`:'');}catch(e){document.getElementById('opening').innerHTML=`<div class="card">Request error: ${e}</div>`;}}
    </script></main></body></html>'''


@app.route("/api/scan/start", methods=["POST"])
def start_scan():
    side = (request.json or {}).get("side", "BTST").upper()
    if side not in ("BTST", "STBT"): return jsonify({"error": "side must be BTST or STBT"}), 400
    with scan_lock:
        if scan_state.get("state") == "running": return jsonify({"error": "A scan is already running", "id": scan_state["id"]}), 409
        scan_id = str(int(time.time() * 1000))
        threading.Thread(target=scan_worker, args=(scan_id, side), daemon=True).start()
    return jsonify({"id": scan_id, "state": "started", "side": side})


@app.route("/api/scan/status")
def scan_status():
    scan_id = request.args.get("id")
    with scan_lock:
        if scan_id and scan_state.get("id") != scan_id: return jsonify({"error": "Scan id not found"}), 404
        data = dict(scan_state)
    return jsonify(data)


@app.route("/api/intraday/start", methods=["POST"])
def start_intraday():
    with intraday_lock:
        if intraday_state.get("state") == "running": return jsonify({"error": "Intraday scan already running", "id": intraday_state["id"]}), 409
        scan_id = str(int(time.time() * 1000))
        threading.Thread(target=intraday_worker, args=(scan_id,), daemon=True).start()
    return jsonify({"id": scan_id, "state": "started"})


@app.route("/api/intraday/status")
def intraday_status():
    scan_id = request.args.get("id")
    with intraday_lock:
        if scan_id and intraday_state.get("id") != scan_id: return jsonify({"error": "Intraday scan id not found"}), 404
        data = dict(intraday_state)
    return jsonify(data)


@app.route("/api/opening/candidates")
def opening_candidates():
    return jsonify({"BTST": load_candidates("BTST"), "STBT": load_candidates("STBT")})


@app.route("/api/opening/check", methods=["POST"])
def opening_check():
    side = request.args.get("side", "BTST").upper()
    if side not in ("BTST", "STBT"): return jsonify({"error": "side must be BTST or STBT"}), 400
    saved = load_candidates(side)
    candidates = saved.get("candidates", [])
    if not candidates: return jsonify({"error": "No saved EOD candidates. Run BTST or STBT EOD scan first."}), 400
    saved_date = saved.get("scan_date")
    results, errors = [], []
    for c in candidates[:10]:
        try: results.append(analyze_opening(c))
        except Exception as exc: errors.append({"symbol": c.get("symbol"), "error": str(exc)[:180]})
        time.sleep(0.2)
    return jsonify({"scan_date": saved_date, "side": saved.get("side"), "results": results, "errors": errors, "checked_at": datetime.now(IST).isoformat()})


def analyze_opening(candidate):
    symbol, side = candidate["symbol"], candidate["signal"]
    df, prev_close = fetch_yahoo_chart(symbol, period="1d", interval="5m")
    today_date = df.timestamp.dt.date.iloc[-1]
    today_df = df[df.timestamp.dt.date == today_date].copy()
    now_ist = pd.Timestamp.now(tz=IST)
    today_df = today_df[today_df.timestamp + pd.Timedelta(minutes=5) <= now_ist]
    if today_df.empty: raise RuntimeError("No completed 5-minute candles yet")
    open_price, last = float(today_df.open.iloc[0]), float(today_df.close.iloc[-1])
    day_high, day_low = float(today_df.high.max()), float(today_df.low.min())
    if prev_close <= 0: prev_close = float(candidate.get("price", last))
    gap_pct = (open_price / prev_close - 1) * 100 if prev_close else 0
    today_df["typical"] = (today_df.high + today_df.low + today_df.close) / 3
    total_volume = today_df.volume.sum()
    vwap = (today_df.typical * today_df.volume).sum() / total_volume if total_volume else last
    opening = today_df.iloc[:3]
    or_high, or_low = float(opening.high.max()), float(opening.low.min())
    ready = len(today_df) >= 3
    last_bar = today_df.iloc[-1]
    body = abs(float(last_bar.close) - float(last_bar.open))
    candle_range = max(float(last_bar.high) - float(last_bar.low), 0.0001)
    bull = float(last_bar.close) > float(last_bar.open) and body >= candle_range * 0.5
    bear = float(last_bar.close) < float(last_bar.open) and body >= candle_range * 0.5
    gap_risk = abs(gap_pct) >= 1.5
    reasons, status, entry = [], "WAIT", last
    if side == "BTST":
        checks = [last > vwap, last > or_high, bull and ready]
        reasons = ["Price above VWAP" if checks[0] else "VWAP not reclaimed", "15m opening-range breakout" if checks[1] and ready else "Opening-range breakout unconfirmed", "Bullish confirmation candle" if checks[2] else "Bullish candle confirmation missing"]
        if not ready: status = "WAIT"
        elif gap_risk: status = "GAP RISK"
        elif all(checks): status = "READY"
        risk = max(last - float(candidate["stop_loss"]), last * 0.005)
        sl, t1, t2 = last - risk, last + risk, last + 2 * risk
    else:
        checks = [last < vwap, last < or_low, bear and ready]
        reasons = ["Price below VWAP" if checks[0] else "VWAP breakdown missing", "15m opening-range breakdown" if checks[1] and ready else "Opening-range breakdown unconfirmed", "Bearish confirmation candle" if checks[2] else "Bearish candle confirmation missing"]
        if not ready: status = "WAIT"
        elif gap_risk: status = "GAP RISK"
        elif all(checks): status = "READY"
        risk = max(float(candidate["stop_loss"]) - last, last * 0.005)
        sl, t1, t2 = last + risk, last - risk, last - 2 * risk
    if status != "READY" and gap_risk and ready: status = "GAP RISK"
    return {"symbol": symbol, "side": side, "status": status, "previous_close": round(prev_close, 2), "open": round(open_price, 2), "gap_pct": round(gap_pct, 2), "last_price": round(last, 2), "vwap": round(vwap, 2), "opening_range_high": round(or_high, 2), "opening_range_low": round(or_low, 2), "day_high": round(day_high, 2), "day_low": round(day_low, 2), "entry": round(entry, 2), "stop_loss": round(sl, 2), "target1": round(t1, 2), "target2": round(t2, 2), "reasons": reasons, "checked_at": datetime.now(IST).isoformat(timespec="seconds"), "data_provider": "Yahoo Finance 5m (unofficial)"}


@app.route("/health")
def health():
    return jsonify({"ok": True, "provider": "TejHQ EOD with Yahoo daily fallback + Yahoo 5m intraday (unofficial)", "universe_size": len(UNIVERSE), "scan_state": scan_state.get("state"), "intraday_state": intraday_state.get("state"), "server_time": datetime.now(IST).isoformat()})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
