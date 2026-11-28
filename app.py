from flask import Flask, request, jsonify
import os, threading, time, logging
from datetime import datetime
import pandas as pd
import requests

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
UNIVERSE = ["RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL","ITC","AXISBANK","KOTAKBANK","BAJFINANCE","HINDUNILVR","MARUTI","TATAMOTORS","TATASTEEL","JSWSTEEL","SUNPHARMA","NTPC","POWERGRID","ONGC","COALINDIA","ADANIENT","ADANIPORTS","WIPRO","TECHM","HCLTECH","ULTRACEMCO","TITAN","ASIANPAINT","M&M","BAJAJFINSV","TRENT","INDUSINDBK","GRASIM","CIPLA","DRREDDY","EICHERMOT","DIVISLAB","BPCL","IOC","HDFCLIFE","SBILIFE","HEROMOTOCO","APOLLOHOSP","NESTLEIND","BEL","CHOLAFIN","CANBK"]
TEJ_BASE = "https://api.tejhq.dev/v1"
scan_lock = threading.Lock()
scan_state = {"id":None,"state":"idle","side":"BTST","started":None,"finished":None,"results":[],"errors":[],"scanned":0,"total":0,"success_count":0,"error_count":0,"provider":"TejHQ OHLCV EOD (keyless)"}

def fetch_ohlcv(symbol):
    url = f"{TEJ_BASE}/ohlcv/nse/{symbol}"
    last_error = None
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent":"Milind-BTST-STBT-Hunter-Pro/2.0"}, timeout=22)
            if r.status_code == 429:
                wait = 6 + 4*attempt
                logging.warning("Rate limit on %s; wait %ss", symbol, wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            payload = r.json()
            rows = payload.get("data", payload.get("rows", [])) if isinstance(payload, dict) else payload
            if not isinstance(rows, list): raise ValueError("Unexpected response format")
            df = pd.DataFrame(rows).rename(columns=lambda c: str(c).lower().strip())
            if df.empty: raise ValueError("No rows returned")
            for candidate in ("trade_date","tradedate","timestamp"):
                if candidate in df.columns and "date" not in df.columns:
                    df = df.rename(columns={candidate:"date"}); break
            required = ["close","high","low","volume"]
            missing = [c for c in required if c not in df.columns]
            if missing: raise ValueError("Missing fields: " + ", ".join(missing))
            for c in ["open","high","low","close","volume"]:
                if c in df.columns: df[c] = pd.to_numeric(df[c], errors="coerce")
            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"], errors="coerce")
                df = df.sort_values("date")
            df = df.dropna(subset=required).reset_index(drop=True)
            if len(df) < 55: raise ValueError(f"Insufficient candles: {len(df)} (need 55+)")
            return df
        except Exception as exc:
            last_error = exc
            if attempt < 2: time.sleep(1.5*(attempt+1))
    raise RuntimeError(str(last_error)[:180] if last_error else "Fetch failed")

def calculate_rsi(series, period=14):
    delta=series.diff(); gains=delta.clip(lower=0).rolling(period).mean(); losses=(-delta.clip(upper=0)).rolling(period).mean()
    rs=gains/losses.replace(0,pd.NA)
    return (100-(100/(1+rs))).fillna(50)

def analyze_stock(symbol, side):
    df=fetch_ohlcv(symbol)
    close,high,low,vol=df.close,df.high,df.low,df.volume
    df["ema20"]=close.ewm(span=20,adjust=False).mean(); df["ema50"]=close.ewm(span=50,adjust=False).mean()
    df["rsi14"]=calculate_rsi(close); df["avgvol20"]=vol.rolling(20).mean(); df["relvol"]=vol/df.avgvol20.replace(0,pd.NA)
    df["atr14"]=(high-low).rolling(14).mean()
    last,prev=df.iloc[-1],df.iloc[-2]
    recent_high=high.iloc[-21:-1].max(); recent_low=low.iloc[-21:-1].min()
    price,e20,e50,rsi=float(last.close),float(last.ema20),float(last.ema50),float(last.rsi14)
    rv=float(last.relvol) if pd.notna(last.relvol) else 0.0
    atr=float(last.atr14) if pd.notna(last.atr14) and float(last.atr14)>0 else price*0.02
    pct=(price/float(prev.close)-1)*100; score=0; reasons=[]
    if side=="BTST":
        if price>e20: score+=20; reasons.append("Price above EMA20")
        if e20>e50: score+=20; reasons.append("EMA20 above EMA50")
        if 52<=rsi<=70: score+=15; reasons.append("RSI bullish zone")
        if rv>=1.2: score+=15; reasons.append("Relative volume ≥1.2")
        if price>=recent_high: score+=20; reasons.append("20-day high breakout")
        if pct>0: score+=10; reasons.append("Positive daily momentum")
        sl=price-1.5*atr; t1=price+1.5*atr; t2=price+3*atr
    else:
        if price<e20: score+=20; reasons.append("Price below EMA20")
        if e20<e50: score+=20; reasons.append("EMA20 below EMA50")
        if 30<=rsi<=48: score+=15; reasons.append("RSI bearish zone")
        if rv>=1.2: score+=15; reasons.append("Relative volume ≥1.2")
        if price<=recent_low: score+=20; reasons.append("20-day low breakdown")
        if pct<0: score+=10; reasons.append("Negative daily momentum")
        sl=price+1.5*atr; t1=price-1.5*atr; t2=price-3*atr
    setup="STRONG" if score>=80 else "GOOD" if score>=70 else "WATCH" if score>=60 else "WEAK"
    data_date=str(last.get("date",""))[:10] if "date" in df.columns else "N/A"
    return {"symbol":symbol,"price":round(price,2),"change_pct":round(pct,2),"rsi":round(rsi,1),"relvol":round(rv,2),"ema20":round(e20,2),"ema50":round(e50,2),"score":score,"setup":setup,"signal":side,"entry":round(price,2),"stop_loss":round(sl,2),"target1":round(t1,2),"target2":round(t2,2),"atr14":round(atr,2),"reasons":reasons,"data_date":data_date}

def scan_worker(scan_id, side):
    results,errors=[],[]; total=len(UNIVERSE)
    with scan_lock:
        scan_state.update({"id":scan_id,"state":"running","side":side,"started":datetime.utcnow().isoformat(),"finished":None,"results":[],"errors":[],"scanned":0,"total":total,"success_count":0,"error_count":0})
    for i,symbol in enumerate(UNIVERSE):
        try: results.append(analyze_stock(symbol,side))
        except Exception as exc:
            errors.append({"symbol":symbol,"error":str(exc)[:180]})
            logging.warning("Fetch failed %s: %s",symbol,str(exc)[:180])
        with scan_lock:
            scan_state.update({"scanned":i+1,"results":sorted(results,key=lambda x:x["score"],reverse=True)[:10],"errors":errors[-15:],"success_count":len(results),"error_count":len(errors)})
        # TejHQ keyless OHLCV endpoint: documented limit is 5 calls/10 sec/IP.
        if i < total-1: time.sleep(2.15)
    with scan_lock:
        scan_state.update({"state":"completed","finished":datetime.utcnow().isoformat(),"results":sorted(results,key=lambda x:x["score"],reverse=True)[:10],"errors":errors,"scanned":total,"total":total,"success_count":len(results),"error_count":len(errors)})
    logging.info("Scan %s completed: %d successful, %d failed",side,len(results),len(errors))

@app.route("/")
def home():
    return '''<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"><title>MILIND BTST/STBT HUNTER PRO</title><style>
body{margin:0;background:#0b1220;color:#e9f0ff;font-family:Arial}header{padding:18px;background:#121d31;border-bottom:1px solid #283852}h1{font-size:20px;margin:0;color:#67d6ff}.sub{color:#9fb2cc;font-size:12px;margin-top:5px}main{padding:14px;max-width:850px;margin:auto}.controls{display:flex;gap:10px;margin:12px 0}button{border:0;border-radius:10px;padding:14px;flex:1;font-weight:bold;color:#08121f;background:#67d6ff}button.secondary{background:#ffb86b}.status{background:#131e31;padding:12px;border-radius:12px;margin:12px 0;color:#a9bdd8}.card{background:#142139;border:1px solid #253752;border-radius:12px;padding:13px;margin:10px 0}.row{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap}.symbol{font-size:17px;font-weight:bold}.score{color:#67d6ff;font-weight:bold}small{color:#a7bad4}.pill{font-size:11px;background:#263852;padding:4px 7px;border-radius:7px}.good{color:#72e2a5}.bad{color:#ff8d94}.strong{color:#72e2a5;font-weight:bold}.watch{color:#ffd36a;font-weight:bold}.weak{color:#ff9a9a;font-weight:bold}.errors{background:#1b2435;padding:12px;border-radius:10px;margin-top:12px}summary{cursor:pointer;font-weight:bold}</style></head><body><header><h1>MILIND BTST/STBT HUNTER PRO</h1><div class="sub">Daily EOD scanner • TejHQ NSE data • Rate-limit aware</div></header><main><div class="controls"><button onclick="startScan('BTST')">SCAN BTST</button><button class="secondary" onclick="startScan('STBT')">SCAN STBT</button></div><div id="status" class="status">Ready. Tap BTST or STBT to scan.</div><div id="results"></div><div id="errors"></div>
<script>let activeId=null;let busy=false;async function startScan(side){if(busy){alert('Scan already running. Wait for it to finish.');return;}document.getElementById('results').innerHTML='';document.getElementById('errors').innerHTML='';document.getElementById('status').innerText='Starting '+side+' scan…';try{let r=await fetch('/api/scan/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});let d=await r.json();if(!r.ok){document.getElementById('status').innerText=d.error||'Cannot start';return;}activeId=d.id;busy=true;poll();}catch(e){busy=false;document.getElementById('status').innerText='Network error: '+e;}}
async function poll(){if(!activeId)return;try{let r=await fetch('/api/scan/status?id='+encodeURIComponent(activeId));let d=await r.json();document.getElementById('status').innerText=`${d.side} • ${d.state} • ${d.scanned}/${d.total} scanned • success ${d.success_count} • errors ${d.error_count} • ${d.provider}`;document.getElementById('results').innerHTML=(d.results||[]).map(x=>`<div class="card"><div class="row"><span class="symbol">${x.symbol}</span><span class="score">Score ${x.score}/100</span><span class="${x.setup==='STRONG'?'strong':x.setup==='GOOD'?'good':x.setup==='WATCH'?'watch':'weak'}">${x.setup}</span></div><div class="row"><span>₹${x.price} <span class="${x.change_pct>=0?'good':'bad'}">${x.change_pct}%</span></span><span class="pill">${x.signal}</span></div><small>RSI ${x.rsi} • RelVol ${x.relvol} • EMA20 ${x.ema20} • EMA50 ${x.ema50} • ATR ${x.atr14}</small><div class="row"><span>Entry ₹${x.entry}</span><span class="bad">SL ₹${x.stop_loss}</span></div><div class="row"><span class="good">Target 1 ₹${x.target1}</span><span class="good">Target 2 ₹${x.target2}</span></div><p>${(x.reasons||[]).join(' · ')||'No criteria matched'}</p><small>Data date: ${x.data_date}</small></div>`).join('');document.getElementById('errors').innerHTML=d.state==='completed'?`<details class="errors"><summary>Data errors (${(d.errors||[]).length}) — tap to view</summary>${(d.errors||[]).map(e=>`<p><b>${e.symbol}</b>: ${e.error}</p>`).join('')}</details>`:'';if(d.state==='running')setTimeout(poll,1800);else busy=false;}catch(e){busy=false;document.getElementById('status').innerText='Polling error: '+e;}}
</script></main></body></html>'''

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
        data=dict(scan_state); data["success_count"]=data.get("success_count",0); data["error_count"]=data.get("error_count",0)
    return jsonify(data)

@app.route("/health")
def health():
    with scan_lock: state=scan_state.get("state")
    return jsonify({"ok":True,"provider":"TejHQ OHLCV EOD (keyless)","universe_size":len(UNIVERSE),"scan_state":state})

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","5000")))
