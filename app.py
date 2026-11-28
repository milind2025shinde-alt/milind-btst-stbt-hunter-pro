from flask import Flask, request, jsonify
import os, threading, time, logging
from datetime import datetime
import pandas as pd
import requests

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

UNIVERSE = [
    "RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL",
    "ITC","AXISBANK","KOTAKBANK","BAJFINANCE","HINDUNILVR","MARUTI","TATAMOTORS",
    "TATASTEEL","JSWSTEEL","SUNPHARMA","NTPC","POWERGRID","ONGC","COALINDIA",
    "ADANIENT","ADANIPORTS","WIPRO","TECHM","HCLTECH","ULTRACEMCO","TITAN",
    "ASIANPAINT","M&M","BAJAJFINSV","TRENT","INDUSINDBK","GRASIM","CIPLA",
    "DRREDDY","EICHERMOT","DIVISLAB","BPCL","IOC","HDFCLIFE","SBILIFE",
    "HEROMOTOCO","APOLLOHOSP","NESTLEIND","BEL","CHOLAFIN","CANBK"
]
TEJ_BASE = "https://api.tejhq.dev/v1"
TEJ_API_KEY = os.getenv("TEJHQ_API_KEY", "").strip()  # optional; do not log key
scan_lock = threading.Lock()
scan_state = {"id":None,"state":"idle","side":"BTST","started":None,"finished":None,
              "results":[],"errors":[],"scanned":0,"total":0,"provider":"TejHQ OHLCV (EOD)"}

def fetch_ohlcv(symbol):
    url = f"{TEJ_BASE}/ohlcv/nse/{symbol}"
    headers = {"User-Agent":"Milind-BTST-STBT-Hunter-Pro/1.0"}
    if TEJ_API_KEY:
        headers["Authorization"] = f"Bearer {TEJ_API_KEY}"
    response = requests.get(url, headers=headers, timeout=20)
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data", payload.get("rows", [])) if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or len(rows) < 55:
        raise ValueError(f"Insufficient daily candles ({len(rows) if isinstance(rows,list) else 0})")
    df = pd.DataFrame(rows).rename(columns=lambda c: str(c).lower())
    needed = ["close","high","low","volume"]
    if any(c not in df.columns for c in needed): raise ValueError("Missing OHLCV fields")
    for c in ["open","high","low","close","volume"]:
        if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.sort_values("date")
    return df.dropna(subset=needed).reset_index(drop=True)

def calculate_rsi(series, period=14):
    delta=series.diff(); gains=delta.clip(lower=0).rolling(period).mean(); losses=(-delta.clip(upper=0)).rolling(period).mean()
    rs=gains/losses.replace(0,pd.NA)
    return (100-(100/(1+rs))).fillna(50)

def analyze_stock(symbol, side):
    df=fetch_ohlcv(symbol)
    close,high,low,vol=df.close,df.high,df.low,df.volume
    df["ema20"]=close.ewm(span=20,adjust=False).mean(); df["ema50"]=close.ewm(span=50,adjust=False).mean()
    df["rsi14"]=calculate_rsi(close); df["avgvol20"]=vol.rolling(20).mean(); df["relvol"]=vol/df.avgvol20.replace(0,pd.NA)
    last,prev=df.iloc[-1],df.iloc[-2]
    recent_high=high.iloc[-21:-1].max(); recent_low=low.iloc[-21:-1].min()
    price=float(last.close); e20=float(last.ema20); e50=float(last.ema50); rsi=float(last.rsi14)
    rv=float(last.relvol) if pd.notna(last.relvol) else 0.0; pct=(price/float(prev.close)-1)*100
    score=0; reasons=[]
    if side=="BTST":
        if price>e20: score+=20; reasons.append("Price above EMA20")
        if e20>e50: score+=20; reasons.append("EMA20 above EMA50")
        if 52<=rsi<=70: score+=15; reasons.append("RSI bullish zone")
        if rv>=1.2: score+=15; reasons.append("Relative volume ≥1.2")
        if price>=recent_high: score+=20; reasons.append("20-day high breakout")
        if pct>0: score+=10; reasons.append("Positive daily momentum")
    else:
        if price<e20: score+=20; reasons.append("Price below EMA20")
        if e20<e50: score+=20; reasons.append("EMA20 below EMA50")
        if 30<=rsi<=48: score+=15; reasons.append("RSI bearish zone")
        if rv>=1.2: score+=15; reasons.append("Relative volume ≥1.2")
        if price<=recent_low: score+=20; reasons.append("20-day low breakdown")
        if pct<0: score+=10; reasons.append("Negative daily momentum")
    return {"symbol":symbol,"price":round(price,2),"change_pct":round(pct,2),"rsi":round(rsi,1),
            "relvol":round(rv,2),"ema20":round(e20,2),"ema50":round(e50,2),"score":score,
            "signal":side,"reasons":reasons,"data_date":str(last.get("date",""))[:10]}

def scan_worker(scan_id,side):
    global scan_state
    results=[]; errors=[]; total=len(UNIVERSE)
    with scan_lock:
        scan_state.update({"id":scan_id,"state":"running","side":side,"started":datetime.utcnow().isoformat(),
                         "finished":None,"results":[],"errors":[],"scanned":0,"total":total})
    for symbol in UNIVERSE:
        try: results.append(analyze_stock(symbol,side))
        except Exception as exc: errors.append({"symbol":symbol,"error":str(exc)[:160]})
        with scan_lock:
            scan_state["scanned"]=len(results)+len(errors)
            scan_state["results"]=sorted(results,key=lambda x:x["score"],reverse=True)[:10]
            scan_state["errors"]=errors[-10:]
        time.sleep(0.12)
    with scan_lock:
        scan_state.update({"state":"completed","finished":datetime.utcnow().isoformat(),
                         "results":sorted(results,key=lambda x:x["score"],reverse=True)[:10],
                         "errors":errors,"scanned":total,"total":total})
    logging.info("Scan finished: %d successful / %d failed",len(results),len(errors))

@app.route("/")
def home():
    return '''<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MILIND BTST/STBT HUNTER PRO</title><style>
body{margin:0;background:#0b1220;color:#e9f0ff;font-family:Arial}header{padding:18px;background:#121d31;border-bottom:1px solid #283852}
h1{font-size:20px;margin:0;color:#67d6ff}.sub{color:#9fb2cc;font-size:12px;margin-top:5px}main{padding:14px;max-width:850px;margin:auto}
.controls{display:flex;gap:10px;margin:12px 0}button{border:0;border-radius:10px;padding:14px;flex:1;font-weight:bold;color:#08121f;background:#67d6ff}
button.secondary{background:#ffb86b}.status{background:#131e31;padding:12px;border-radius:12px;margin:12px 0;color:#a9bdd8}
.card{background:#142139;border:1px solid #253752;border-radius:12px;padding:13px;margin:10px 0}.row{display:flex;justify-content:space-between;gap:8px;align-items:center}
.symbol{font-size:17px;font-weight:bold}.score{color:#67d6ff;font-weight:bold}small{color:#a7bad4}.pill{font-size:11px;background:#263852;padding:4px 7px;border-radius:7px}
.good{color:#72e2a5}.bad{color:#ff8d94}</style></head><body><header><h1>MILIND BTST/STBT HUNTER PRO</h1><div class="sub">Daily EOD scanner • TejHQ NSE data</div></header>
<main><div class="controls"><button onclick="startScan('BTST')">SCAN BTST</button><button class="secondary" onclick="startScan('STBT')">SCAN STBT</button></div>
<div id="status" class="status">Ready. Tap BTST or STBT to scan.</div><div id="results"></div></main>
<script>let activeId=null;async function startScan(side){document.getElementById('results').innerHTML='';document.getElementById('status').innerText='Starting '+side+' scan…';
try{let r=await fetch('/api/scan/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});let d=await r.json();if(!r.ok){document.getElementById('status').innerText=d.error||'Cannot start';return;}activeId=d.id;poll();}catch(e){document.getElementById('status').innerText='Network error: '+e;}}
async function poll(){if(!activeId)return;try{let r=await fetch('/api/scan/status?id='+encodeURIComponent(activeId));let d=await r.json();
document.getElementById('status').innerText=`${d.side} • ${d.state} • ${d.scanned}/${d.total} scanned • success ${d.success_count} • errors ${d.error_count} • ${d.provider}`;
document.getElementById('results').innerHTML=(d.results||[]).map(x=>`<div class="card"><div class="row"><span class="symbol">${x.symbol}</span><span class="score">Score ${x.score}/100</span></div>
<div class="row"><span>₹${x.price} <span class="${x.change_pct>=0?'good':'bad'}">${x.change_pct}%</span></span><span class="pill">${x.signal}</span></div>
<small>RSI ${x.rsi} • RelVol ${x.relvol} • EMA20 ${x.ema20} • EMA50 ${x.ema50}</small><p>${(x.reasons||[]).join(' · ')||'No criteria matched'}</p><small>Data date: ${x.data_date}</small></div>`).join('');
if(d.state==='running')setTimeout(poll,1800);}catch(e){document.getElementById('status').innerText='Polling error: '+e;}}</script></body></html>'''

@app.route("/api/scan/start",methods=["POST"])
def start_scan():
    side=(request.json or {}).get("side","BTST").upper()
    if side not in ("BTST","STBT"): return jsonify({"error":"side must be BTST or STBT"}),400
    with scan_lock:
        if scan_state.get("state")=="running": return jsonify({"error":"A scan is already running","id":scan_state["id"]}),409
    scan_id=str(int(time.time()*1000)); threading.Thread(target=scan_worker,args=(scan_id,side),daemon=True).start()
    return jsonify({"id":scan_id,"state":"started","side":side})


@app.route("/api/scan/status")
def scan_status():
    scan_id=request.args.get("id")
    with scan_lock:
        if scan_id and scan_state.get("id")!=scan_id: return jsonify({"error":"Scan id not found"}),404
        data=dict(scan_state); data["success_count"]=len(data.get("results",[])); data["error_count"]=len(data.get("errors",[]))
    return jsonify(data)


@app.route("/health")
def health():
    return jsonify({"ok":True,"provider":"TejHQ OHLCV EOD","key_configured":bool(TEJ_API_KEY),
                   "universe_size":len(UNIVERSE),"scan_state":scan_state.get("state")})

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","5000")))
