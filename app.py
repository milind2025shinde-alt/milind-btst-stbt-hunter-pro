from flask import Flask, request, jsonify, Response
import pandas as pd
import requests
import os, time, threading, logging
from datetime import datetime, timedelta

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

UNIVERSE = [
    "RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL","ITC","AXISBANK",
    "KOTAKBANK","HINDUNILVR","BAJFINFINANCE","BAJAJFINSV","MARUTI","M&M","TATAMOTORS","TATASTEEL",
    "JSWSTEEL","SUNPHARMA","NTPC","POWERGRID","ONGC","COALINDIA","ADANIPORTS","ADANIENT","ULTRACEMCO",
    "GRASIM","CIPLA","DRREDDY","WIPRO","HCLTECH","TECHM","TRENT","TITAN","INDUSINDBK","NESTLEIND",
    "ASIANPAINT","EICHERMOT","HEROMOTOCO","TVSMOTOR","BEL","HAL","IRCTC","DLF","VBL","ZOMATO","JIOFIN","PFC","RECLTD"
]

CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "1800"))
REQUEST_DELAY = float(os.getenv("REQUEST_DELAY_SECONDS", "0.25"))
CACHE, CACHE_LOCK = {}, threading.Lock()
SCAN_STATE, SCAN_LOCK = {}, threading.Lock()
SESSION = requests.Session()
HEADERS = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36", "Accept":"application/json, text/plain, */*"}
NSE_WARMED = False
NSE_LOCK = threading.Lock()

HTML = '''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"><title>MILIND BTST/STBT HUNTER PRO</title><style>*{box-sizing:border-box}body{margin:0;background:#071426;color:#edf3fb;font-family:Arial;padding:16px}.wrap{max-width:900px;margin:auto}.title{font-size:24px;font-weight:800}.title span{color:#f4bf58}.sub{color:#a8bad0;margin:8px 0 20px}.card{background:#142640;border:1px solid #2b4262;border-radius:20px;padding:20px;margin-bottom:16px}h2{margin:0 0 12px}.desc{color:#a8bad0;line-height:1.5}.buttons{display:flex;gap:10px;margin-top:16px}.side{flex:1;border:0;border-radius:12px;padding:15px;font-weight:bold;font-size:17px;background:#263d5d;color:white}.active,.scan{background:#1976e8}.scan{width:100%;border:0;border-radius:12px;padding:18px;margin-top:12px;color:white;font-weight:bold;font-size:18px}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.stat{background:#142640;border:1px solid #2b4262;border-radius:14px;padding:14px;color:#a8bad0}.stat b{display:block;color:white;font-size:24px;margin-top:8px}.notice{background:#203a59;padding:14px;border-radius:12px;margin:15px 0;color:#f3c66a;display:none}.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:620px}th,td{text-align:left;padding:11px;border-bottom:1px solid #2b4262}th{color:#a8bad0}small{color:#a8bad0}@media(max-width:600px){.stats{grid-template-columns:1fr}}</style></head><body><div class="wrap"><div class="title">MILIND <span>BTST / STBT HUNTER PRO</span></div><div class="sub">NSE daily momentum scanner · Yahoo Finance removed · data can be delayed</div><div class="card"><h2>Scan BTST & STBT candidates</h2><div class="desc">EMA20/EMA50 trend, RSI14, relative volume and 20-session breakout/breakdown scoring. Scan runs in background to reduce timeout/502 errors.</div><div class="buttons"><button id="b" class="side active" onclick="pick('BTST')">🟢 BTST</button><button id="s" class="side" onclick="pick('STBT')">🔴 STBT</button></div><button id="scanbtn" class="scan" onclick="scan()">⚡ SCAN NOW</button><p id="loading" style="display:none">Scanning stocks in background… keep this page open.</p></div><div class="stats"><div class="stat">Symbols<b id="u">—</b></div><div class="stat">Data received<b id="r">—</b></div><div class="stat">Top candidates<b id="t">—</b></div></div><div id="n" class="notice"></div><div class="card tablewrap"><table><thead><tr><th>Rank</th><th>Symbol</th><th>Price</th><th>Signal</th><th>Score</th><th>RSI</th><th>Rel Vol</th></tr></thead><tbody id="rows"><tr><td colspan="7">Press SCAN NOW to begin.</td></tr></tbody></table></div><small>Method: EMA20/EMA50, RSI14, relative volume and 20-session breakout/breakdown. Confirm liquidity, news and risk independently; screening signals are not recommendations.</small></div><script>let side='BTST',poller=null;function pick(x){side=x;document.getElementById('b').classList.toggle('active',x==='BTST');document.getElementById('s').classList.toggle('active',x==='STBT')}function showError(msg){let n=document.getElementById('n');n.style.display='block';n.textContent=msg}async function scan(){if(poller)clearInterval(poller);document.getElementById('loading').style.display='block';document.getElementById('scanbtn').disabled=true;document.getElementById('scanbtn').textContent='⏳ SCANNING…';let rows=document.getElementById('rows');rows.innerHTML='<tr><td colspan="7">Starting background scan…</td></tr>';document.getElementById('n').style.display='none';try{let start=await fetch('/api/scan/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});let raw=await start.text(),d;try{d=JSON.parse(raw)}catch(e){throw Error('Could not start scan (HTTP '+start.status+')')}if(!start.ok)throw Error(d.error||'Start scan failed');poller=setInterval(async()=>{try{let rr=await fetch('/api/scan/status?id='+encodeURIComponent(d.scan_id));let text=await rr.text(),st;try{st=JSON.parse(text)}catch(e){throw Error('Invalid status response')}if(st.state==='running'){rows.innerHTML='<tr><td colspan="7">Scanning '+st.completed+' / '+st.total+' symbols…</td></tr>';return}clearInterval(poller);poller=null;document.getElementById('loading').style.display='none';document.getElementById('scanbtn').disabled=false;document.getElementById('scanbtn').textContent='⚡ SCAN NOW';if(st.state==='failed'){showError(st.error||'Scan failed');rows.innerHTML='<tr><td colspan="7">Scan failed. Try later.</td></tr>';return}let result=st.result;document.getElementById('u').textContent=result.scanned;document.getElementById('r').textContent=result.received;document.getElementById('t').textContent=result.results.length;showError(result.side+' scan · '+result.timestamp+' · '+result.errors+' errors · Providers: '+(result.providers_used.join(', ')||'none')+' · '+result.cached+' cached');rows.innerHTML='';if(!result.results.length){rows.innerHTML='<tr><td colspan="7">No usable stock data. '+result.provider_status+'</td></tr>';return}result.results.forEach((x,i)=>{let tr=document.createElement('tr');tr.innerHTML='<td>'+(i+1)+'</td><td><b>'+x.symbol+'</b></td><td>₹'+x.price+'</td><td style="color:'+(side==='BTST'?'#5ce69c':'#ff697b')+'">'+x.signal+'</td><td><b>'+x.score+'/100</b></td><td>'+x.rsi+'</td><td>'+x.relvol+'x</td>';rows.appendChild(tr)})}catch(e){clearInterval(poller);poller=null;document.getElementById('loading').style.display='none';document.getElementById('scanbtn').disabled=false;document.getElementById('scanbtn').textContent='⚡ SCAN NOW';showError('Status check failed: '+e.message)}} ,2500)}catch(e){document.getElementById('loading').style.display='none';document.getElementById('scanbtn').disabled=false;document.getElementById('scanbtn').textContent='⚡ SCAN NOW';showError('Scan failed: '+e.message);rows.innerHTML='<tr><td colspan="7">Scan failed. Retry later.</td></tr>'}}</script></body></html>'''


def normalize_df(df):
    if df is None or df.empty: return None
    if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.get_level_values(0)
    cols=["Close","High","Low","Volume"]
    if not all(c in df.columns for c in cols): return None
    out=df[cols].copy()
    for c in cols: out[c]=pd.to_numeric(out[c],errors="coerce")
    out=out.dropna(subset=["Close"]).sort_index()
    return out if not out.empty else None


def nse_data(symbol):
    global NSE_WARMED
    try:
        with NSE_LOCK:
            if not NSE_WARMED:
                warm=SESSION.get("https://www.nseindia.com/",headers=HEADERS,timeout=10)
                if warm.status_code in (403,429): return None,"NSE blocked"
                NSE_WARMED=True
        today=datetime.now().date(); start=today-timedelta(days=220)
        url="https://www.nseindia.com/api/historical/cm/equity"
        headers=dict(HEADERS);headers["Referer"]="https://www.nseindia.com/"
        params={"symbol":symbol,"series":'["EQ"]',"from":start.strftime("%d-%m-%Y"),"to":today.strftime("%d-%m-%Y")}
        r=SESSION.get(url,params=params,headers=headers,timeout=12)
        if r.status_code in (403,429): return None,"NSE blocked/rate limited"
        r.raise_for_status(); j=r.json(); data=j.get("data",[]) if isinstance(j,dict) else []
        if not data:return None,None
        rows=[]
        for x in data:
            rows.append({"Date":pd.to_datetime(x.get("CH_TIMESTAMP")),"Close":x.get("CH_CLOSING_PRICE"),"High":x.get("CH_TRADE_HIGH_PRICE"),"Low":x.get("CH_TRADE_LOW_PRICE"),"Volume":x.get("CH_TOT_TRADED_QTY")})
        df=pd.DataFrame(rows).set_index("Date").sort_index(); df=normalize_df(df)
        if df is not None and len(df)>=55:return df,"NSE historical API"
    except Exception as e:
        logging.info("NSE fetch failed for %s (%s)",symbol,type(e).__name__)
    return None,None



def alphavantage_data(symbol):
    key=os.getenv("ALPHAVANTAGE_API_KEY","").strip()
    if not key:return None,"Alpha Vantage key not configured"
    try:
        url="https://www.alphavantage.co/query"
        params={"function":"TIME_SERIES_DAILY","symbol":symbol+".BSE","outputsize":"full","apikey":key}
        r=SESSION.get(url,params=params,timeout=15,headers=HEADERS);r.raise_for_status();j=r.json();series=j.get("Time Series (Daily)")
        if not series and ("Note" in j or "Information" in j):return None,"Alpha Vantage quota notice"
        if not series:return None,None
        rows=[]
        for date,vals in series.items():rows.append({"Date":pd.to_datetime(date),"Close":vals.get("4. close"),"High":vals.get("2. high"),"Low":vals.get("3. low"),"Volume":vals.get("5. volume")})
        df=pd.DataFrame(rows).set_index("Date").sort_index();df=normalize_df(df)
        if df is not None and len(df)>=55:return df.tail(180),"Alpha Vantage"
    except Exception as e:logging.info("Alpha Vantage failed for %s (%s)",symbol,type(e).__name__)
    return None,None



def get_stock_data(symbol):
    # Yahoo is intentionally not imported or requested. NSE is primary; Alpha Vantage is optional.
    for provider in (nse_data,alphavantage_data):
        try:
            df,name=provider(symbol)
            if df is not None:return df,name
        except Exception:logging.exception("Provider exception: %s for %s",provider.__name__,symbol)
    return None,"All configured providers unavailable"


def scan_stock(symbol,side):
    now=time.time()
    with CACHE_LOCK: cached=CACHE.get(symbol)
    if cached and now-cached["time"]<CACHE_TTL:
        df=cached["df"].copy();provider=cached["provider"];was_cached=True
    else:
        df,provider=get_stock_data(symbol);was_cached=False
        if df is not None:
            with CACHE_LOCK:CACHE[symbol]={"time":now,"df":df.copy(),"provider":provider}
        if REQUEST_DELAY>0:time.sleep(REQUEST_DELAY)
    if df is None or len(df)<55:return None,provider,was_cached
    c=df["Close"].dropna();h=df["High"].dropna();l=df["Low"].dropna();v=df["Volume"].dropna()
    if len(c)<55 or len(v)<22:return None,provider,was_cached
    last=float(c.iloc[-1]);ema20=float(c.ewm(span=20,adjust=False).mean().iloc[-1]);ema50=float(c.ewm(span=50,adjust=False).mean().iloc[-1])
    delta=c.diff();gain=delta.clip(lower=0).rolling(14).mean();loss=(-delta.clip(upper=0)).rolling(14).mean();rs=gain/loss.replace(0,float("nan"));rsi_s=(100-100/(1+rs)).dropna();rsi=float(rsi_s.iloc[-1]) if not rsi_s.empty else 50.0
    if pd.isna(rsi):rsi=50.0
    avgvol=float(v.iloc[-21:-1].mean());relvol=float(v.iloc[-1]/avgvol) if avgvol>0 else 0.0
    recent_high=float(h.iloc[-21:-1].max());recent_low=float(l.iloc[-21:-1].min());score=0
    if side=="BTST":
        if last>ema20:score+=20
        if ema20>ema50:score+=20
        if 50<=rsi<=70:score+=20
        elif rsi>70:score+=10
        if relvol>=1.5:score+=20
        elif relvol>=1.1:score+=10
        if last>recent_high:score+=20
        signal="BTST CANDIDATE" if score>=60 else "WATCH"
    else:
        if last<ema20:score+=20
        if ema20<ema50:score+=20
        if 30<=rsi<=50:score+=20
        elif rsi<30:score+=10
        if relvol>=1.5:score+=20
        elif relvol>=1.1:score+=10
        if last<recent_low:score+=20
        signal="STBT CANDIDATE" if score>=60 else "WATCH"
    return {"symbol":symbol,"price":round(last,2),"signal":signal,"score":score,"rsi":round(rsi,1),"relvol":round(relvol,2)},provider,was_cached


def run_scan(scan_id,side):
    found=[];errors=0;providers=set();cached_count=0;completed=0
    with SCAN_LOCK:SCAN_STATE[scan_id].update({"state":"running","total":len(UNIVERSE),"completed":0})
    for symbol in UNIVERSE:
        try:
            result,provider,cached=scan_stock(symbol,side)
            if cached:cached_count+=1
            if result:
                found.append(result)
                if provider:providers.add(provider)
            else:errors+=1
        except Exception:
            errors+=1;logging.exception("Scan failed for symbol %s",symbol)
        completed+=1
        with SCAN_LOCK:SCAN_STATE[scan_id]["completed"]=completed
    found.sort(key=lambda x:x["score"],reverse=True)
    status="; ".join(sorted(providers)) if providers else "No provider returned usable stock data"
    result={"side":side,"scanned":completed,"received":len(found),"errors":errors,"timestamp":datetime.now().strftime("%d-%b-%Y %H:%M"),"providers_used":sorted(providers),"provider_status":status,"cached":cached_count,"results":found[:10]}
    with SCAN_LOCK:SCAN_STATE[scan_id].update({"state":"done","result":result})


@app.route("/")
def home():return Response(HTML,mimetype="text/html")


@app.route("/api/scan/start",methods=["POST"])
def start_scan():
    body=request.get_json(silent=True) or {};side=str(body.get("side","BTST")).upper()
    if side not in ("BTST","STBT"):return jsonify({"error":"Invalid side; use BTST or STBT"}),400
    with SCAN_LOCK:
        # Avoid starting overlapping full scans
        for sid,state in SCAN_STATE.items():
            if state.get("state")=="running":return jsonify({"error":"A scan is already running","scan_id":sid}),409
        scan_id=str(int(time.time()*1000));SCAN_STATE[scan_id]={"state":"queued","completed":0,"total":len(UNIVERSE)}
    threading.Thread(target=run_scan,args=(scan_id,side),daemon=True).start()
    return jsonify({"scan_id":scan_id,"state":"queued"}),202


@app.route("/api/scan/status")
def scan_status():
    scan_id=request.args.get("id","")
    with SCAN_LOCK:state=SCAN_STATE.get(scan_id)
    if not state:return jsonify({"error":"Unknown scan id"}),404
    return jsonify(state)


@app.route("/health")
def health():return jsonify({"status":"ok","service":"MILIND BTST/STBT Hunter","yahoo":"removed"})


if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","10000")))
