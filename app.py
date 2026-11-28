from flask import Flask, request, jsonify, Response
import yfinance as yf
import pandas as pd
from datetime import datetime
app=Flask(__name__)
UNIVERSE=["RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL","ITC","AXISBANK","KOTAKBANK","HINDUNILVR","BAJFINFINANCE","BAJAJFINSV","MARUTI","M&M","TATAMOTORS","TATASTEEL","JSWSTEEL","SUNPHARMA","NTPC","POWERGRID","ONGC","COALINDIA","ADANIPORTS","ADANIENT","ULTRACEMCO","GRASIM","CIPLA","DRREDDY","WIPRO","HCLTECH","TECHM","TRENT","TITAN","INDUSINDBK","NESTLEIND","ASIANPAINT","EICHERMOT","HEROMOTOCO","TVSMOTOR","BEL","HAL","IRCTC","DLF","VBL","ZOMATO","JIOFIN","PFC","RECLTD"]
HTML='''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"><title>MILIND BTST/STBT HUNTER PRO</title><style>*{box-sizing:border-box}body{margin:0;background:#071426;color:#edf3fb;font-family:Arial;padding:16px}.wrap{max-width:900px;margin:auto}.title{font-size:24px;font-weight:800}.title span{color:#f4bf58}.sub{color:#a8bad0;margin:8px 0 20px}.card{background:#142640;border:1px solid #2b4262;border-radius:20px;padding:20px;margin-bottom:16px}h2{margin:0 0 12px}.desc{color:#a8bad0;line-height:1.5}.buttons{display:flex;gap:10px;margin-top:16px}.side{flex:1;border:0;border-radius:12px;padding:15px;font-weight:bold;font-size:17px;background:#263d5d;color:white}.active,.scan{background:#1976e8}.scan{width:100%;border:0;border-radius:12px;padding:18px;margin-top:12px;color:white;font-weight:bold;font-size:18px}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.stat{background:#142640;border:1px solid #2b4262;border-radius:14px;padding:14px;color:#a8bad0}.stat b{display:block;color:white;font-size:24px;margin-top:8px}.notice{background:#203a59;padding:14px;border-radius:12px;margin:15px 0;color:#f3c66a;display:none}.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:620px}th,td{text-align:left;padding:11px;border-bottom:1px solid #2b4262}th{color:#a8bad0}small{color:#a8bad0}@media(max-width:600px){.stats{grid-template-columns:1fr}}</style></head><body><div class="wrap"><div class="title">MILIND <span>BTST / STBT HUNTER PRO</span></div><div class="sub">NSE daily momentum shortlist · market data can be delayed</div><div class="card"><h2>Scan BTST & STBT candidates</h2><div class="desc">Daily trend, RSI, relative volume and 20-session breakout/breakdown ranking. Results are screening signals only.</div><div class="buttons"><button id="b" class="side active" onclick="pick('BTST')">🟢 BTST</button><button id="s" class="side" onclick="pick('STBT')">🔴 STBT</button></div><button class="scan" onclick="scan()">⚡ SCAN NOW</button><p id="loading" style="display:none">Scanning… it may take a few minutes.</p></div><div class="stats"><div class="stat">Symbols<b id="u">—</b></div><div class="stat">Data received<b id="r">—</b></div><div class="stat">Top candidates<b id="t">—</b></div></div><div id="n" class="notice"></div><div class="card tablewrap"><table><thead><tr><th>Rank</th><th>Symbol</th><th>Price</th><th>Signal</th><th>Score</th><th>RSI</th><th>Rel Vol</th></tr></thead><tbody id="rows"><tr><td colspan="7">Press SCAN NOW to begin.</td></tr></tbody></table></div><small>Method: EMA20/EMA50, RSI14, relative volume and 20-session breakout/breakdown. Confirm market liquidity, news, and risk independently; not financial advice.</small></div><script>let side='BTST';function pick(x){side=x;document.getElementById('b').classList.toggle('active',x==='BTST');document.getElementById('s').classList.toggle('active',x==='STBT')}async function scan(){document.getElementById('loading').style.display='block';let n=document.getElementById('n'),rows=document.getElementById('rows');n.style.display='none';rows.innerHTML='<tr><td colspan="7">Scanning…</td></tr>';try{let res=await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});if(!res.ok)throw Error('HTTP '+res.status);let d=await res.json();document.getElementById('u').textContent=d.scanned;document.getElementById('r').textContent=d.received;document.getElementById('t').textContent=d.results.length;n.style.display='block';n.textContent=`${d.side} scan completed · ${d.timestamp} · ${d.errors} symbol data errors`;rows.innerHTML='';if(!d.results.length){rows.innerHTML='<tr><td colspan="7">No candidates returned. Try again later.</td></tr>';return}d.results.forEach((x,i)=>{let tr=document.createElement('tr');tr.innerHTML=`<td>${i+1}</td><td><b>${x.symbol}</b></td><td>₹${x.price}</td><td style="color:${side==='BTST'?'#5ce69c':'#ff697b'}">${x.signal}</td><td><b>${x.score}/100</b></td><td>${x.rsi}</td><td>${x.relvol}x</td>`;rows.appendChild(tr)})}catch(e){n.style.display='block';n.textContent='Scan failed: '+e.message+' — backend or data provider unavailable';rows.innerHTML='<tr><td colspan="7">Could not scan.</td></tr>'}finally{document.getElementById('loading').style.display='none'}}</script></body></html>'''
@app.route('/')
def home(): return Response(HTML,mimetype='text/html')
def scan_stock(sym,side):
    df=yf.download(sym+'.NS',period='6mo',interval='1d',auto_adjust=True,progress=False,threads=False)
    if df is None or df.empty or len(df)<55:return None
    if isinstance(df.columns,pd.MultiIndex):df.columns=df.columns.get_level_values(0)
    c=df['Close'].dropna();h=df['High'].dropna();l=df['Low'].dropna();v=df['Volume'].dropna()
    if len(c)<55:return None
    last=float(c.iloc[-1]);ema20=float(c.ewm(span=20,adjust=False).mean().iloc[-1]);ema50=float(c.ewm(span=50,adjust=False).mean().iloc[-1])
    delta=c.diff();gain=delta.clip(lower=0).rolling(14).mean();loss=(-delta.clip(upper=0)).rolling(14).mean();rs=gain/loss.replace(0,float('nan'));rsi=float((100-100/(1+rs)).iloc[-1]);
    avgvol=float(v.iloc[-21:-1].mean());relvol=float(v.iloc[-1]/avgvol) if avgvol else 0;recent_high=float(h.iloc[-21:-1].max());recent_low=float(l.iloc[-21:-1].min());
    score=0;reasons=[]
    if side=='BTST':
      if last>ema20:score+=20
      if ema20>ema50:score+=20
      if 50<=rsi<=70:score+=20
      elif rsi>70:score+=10
      if relvol>=1.5:score+=20
      elif relvol>=1.1:score+=10
      if last>recent_high:score+=20
      signal='BTST CANDIDATE' if score>=60 else 'WATCH'
    else:
      if last<ema20:score+=20
      if ema20<ema50:score+=20
      if 30<=rsi<=50:score+=20
      elif rsi<30:score+=10
      if relvol>=1.5:score+=20
      elif relvol>=1.1:score+=10
      if last<recent_low:score+=20
      signal='STBT CANDIDATE' if score>=60 else 'WATCH'
    return {'symbol':sym,'price':round(last,2),'signal':signal,'score':score,'rsi':round(rsi,1),'relvol':round(relvol,2)}
@app.route('/api/scan',methods=['POST'])
def api_scan():
    side=(request.json or {}).get('side','BTST').upper()
    if side not in ('BTST','STBT'):return jsonify({'error':'Invalid side'}),400
    found=[];errors=0
    for s in UNIVERSE:
      try:
        z=scan_stock(s,side)
        if z:found.append(z)
        else:errors+=1
      except Exception:errors+=1
    found.sort(key=lambda x:x['score'],reverse=True)
    return jsonify({'side':side,'scanned':len(UNIVERSE),'received':len(found),'errors':errors,'timestamp':datetime.now().strftime('%d-%b-%Y %H:%M'),'results':found[:10]})
@app.route('/health')
def health():return {'status':'ok'}
if __name__=='__main__':app.run(host='0.0.0.0',port=10000)
