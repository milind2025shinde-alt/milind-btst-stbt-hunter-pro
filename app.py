from flask import Flask, request, jsonify, Response
import yfinance as yf
import pandas as pd
import requests
import os
import time
from datetime import datetime, timedelta

app = Flask(__name__)
UNIVERSE = ["RELIANCE","HDFCBANK","ICICIBANK","SBIN","INFY","TCS","LT","BHARTIARTL","ITC","AXISBANK","KOTAKBANK","HINDUNILVR","BAJFINFINANCE","BAJAJFINSV","MARUTI","M&M","TATAMOTORS","TATASTEEL","JSWSTEEL","SUNPHARMA","NTPC","POWERGRID","ONGC","COALINDIA","ADANIPORTS","ADANIENT","ULTRACEMCO","GRASIM","CIPLA","DRREDDY","WIPRO","HCLTECH","TECHM","TRENT","TITAN","INDUSINDBK","NESTLEIND","ASIANPAINT","EICHERMOT","HEROMOTOCO","TVSMOTOR","BEL","HAL","IRCTC","DLF","VBL","ZOMATO","JIOFIN","PFC","RECLTD"]

HTML = '''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="utf-8"><title>MILIND BTST/STBT HUNTER PRO</title><style>*{box-sizing:border-box}body{margin:0;background:#071426;color:#edf3fb;font-family:Arial;padding:16px}.wrap{max-width:900px;margin:auto}.title{font-size:24px;font-weight:800}.title span{color:#f4bf58}.sub{color:#a8bad0;margin:8px 0 20px}.card{background:#142640;border:1px solid #2b4262;border-radius:20px;padding:20px;margin-bottom:16px}h2{margin:0 0 12px}.desc{color:#a8bad0;line-height:1.5}.buttons{display:flex;gap:10px;margin-top:16px}.side{flex:1;border:0;border-radius:12px;padding:15px;font-weight:bold;font-size:17px;background:#263d5d;color:white}.active,.scan{background:#1976e8}.scan{width:100%;border:0;border-radius:12px;padding:18px;margin-top:12px;color:white;font-weight:bold;font-size:18px}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.stat{background:#142640;border:1px solid #2b4262;border-radius:14px;padding:14px;color:#a8bad0}.stat b{display:block;color:white;font-size:24px;margin-top:8px}.notice{background:#203a59;padding:14px;border-radius:12px;margin:15px 0;color:#f3c66a;display:none}.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:620px}th,td{text-align:left;padding:11px;border-bottom:1px solid #2b4262}th{color:#a8bad0}small{color:#a8bad0}@media(max-width:600px){.stats{grid-template-columns:1fr}}</style></head><body><div class="wrap"><div class="title">MILIND <span>BTST / STBT HUNTER PRO</span></div><div class="sub">NSE daily momentum shortlist · automatic data-source fallback · market data may be delayed</div><div class="card"><h2>Scan BTST & STBT candidates</h2><div class="desc">EMA20/EMA50 trend, RSI14, relative volume and 20-session breakout/breakdown ranking. The scanner tries Yahoo first, then NSE, then Alpha Vantage if an API key is configured.</div><div class="buttons"><button id="b" class="side active" onclick="pick('BTST')">🟢 BTST</button><button id="s" class="side" onclick="pick('STBT')">🔴 STBT</button></div><button class="scan" onclick="scan()">⚡ SCAN NOW</button><p id="loading" style="display:none">Scanning… this may take a few minutes.</p></div><div class="stats"><div class="stat">Symbols<b id="u">—</b></div><div class="stat">Data received<b id="r">—</b></div><div class="stat">Top candidates<b id="t">—</b></div></div><div id="n" class="notice"></div><div class="card tablewrap"><table><thead><tr><th>Rank</th><th>Symbol</th><th>Price</th><th>Signal</th><th>Score</th><th>RSI</th><th>Rel Vol</th></tr></thead><tbody id="rows"><tr><td colspan="7">Press SCAN NOW to begin.</td></tr></tbody></table></div><small>Method: EMA20/EMA50, RSI14, relative volume and 20-session breakout/breakdown. Confirm liquidity, news and risk independently; screening signals are not recommendations.</small></div><script>let side='BTST';function pick(x){side=x;document.getElementById('b').classList.toggle('active',x==='BTST');document.getElementById('s').classList.toggle('active',x==='STBT')}async function scan(){document.getElementById('loading').style.display='block';let n=document.getElementById('n'),rows=document.getElementById('rows');n.style.display='none';rows.innerHTML='<tr><td colspan="7">Scanning…</td></tr>';try{let res=await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({side})});let d=await res.json().catch(()=>({error:'Backend returned an empty or invalid response'}));if(!res.ok)throw Error(d.error||('HTTP '+res.status));document.getElementById('u').textContent=d.scanned;document.getElementById('r').textContent=d.received;document.getElementById('t').textContent=d.results.length;n.style.display='block';n.textContent=`${d.side} scan · ${d.timestamp} · ${d.errors} symbol errors · Data source(s): ${d.providers_used.join(', ')||'none'}`;rows.innerHTML='';if(!d.results.length){rows.innerHTML='<tr><td colspan="7">No candidates/data received. Provider status: '+(d.provider_status||'unavailable')+'</td></tr>';return}d.results.forEach((x,i)=>{let tr=document.createElement('tr');tr.innerHTML=`<td>${i+1}</td><td><b>${x.symbol}</b></td><td>₹${x.price}</td><td style="color:${side==='BTST'?'#5ce69c':'#ff697b'}">${x.signal}</td><td><b>${x.score}/100</b></td><td>${x.rsi}</td><td>${x.relvol}x</td>`;rows.appendChild(tr)})}catch(e){n.style.display='block';n.textContent='Scan failed: '+e.message;rows.innerHTML='<tr><td colspan="7">Scan failed. Check internet connection or backend logs.</td></tr>'}finally{document.getElementById('loading').style.display='none'}}</script></body></html>'''

@app.route('/')
def home():
    return Response(HTML, mimetype='text/html')


def normalize_df(df):
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    # Ensure the expected OHLCV columns exist
    needed = ['Close','High','Low','Volume']
    if not all(c in df.columns for c in needed):
        return None
    return df[needed].dropna(subset=['Close'])


def yahoo_data(symbol):
    # yfinance wrapper first; alternate Yahoo chart endpoint next
    try:
        d = yf.download(symbol+'.NS', period='6mo', interval='1d', auto_adjust=True, progress=False, threads=False, timeout=12)
        d = normalize_df(d)
        if d is not None and len(d) >= 55:
            return d, 'Yahoo/yfinance'
    except Exception:
        pass
    try:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.NS'
        params = {'range':'6mo','interval':'1d','events':'history'}
        headers = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36'}
        r = requests.get(url, params=params, headers=headers, timeout=12)
        r.raise_for_status()
        payload = r.json()['chart']['result'][0]
        q = payload['indicators']['quote'][0]
        df = pd.DataFrame(q, index=pd.to_datetime(payload['timestamp'], unit='s'))
        df = df.rename(columns={'close':'Close','high':'High','low':'Low','volume':'Volume'})
        df = normalize_df(df)
        if df is not None and len(df) >= 55:
            return df, 'Yahoo chart endpoint'
    except Exception:
        pass
    return None, None



def nse_data(symbol):
    # NSE public historical endpoint. May intermittently block automated requests.
    try:
        sess = requests.Session()
        headers = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36',
                  'Accept':'application/json, text/plain, */*','Referer':'https://www.nseindia.com/'}
        sess.get('https://www.nseindia.com/', headers=headers, timeout=10)
        to_dt = datetime.now().date()
        from_dt = to_dt - timedelta(days=190)
        url = 'https://www.nseindia.com/api/historical/cm/equity'
        params = {'symbol':symbol,'series':'["EQ"]','from':from_dt.strftime('%d-%m-%Y'),'to':to_dt.strftime('%d-%m-%Y')}
        r = sess.get(url, params=params, headers=headers, timeout=12)
        r.raise_for_status()
        j = r.json()
        data = j.get('data', []) if isinstance(j,dict) else []
        if not data:
            return None, None
        rows=[]
        for x in data:
            rows.append({'Date':pd.to_datetime(x.get('CH_TIMESTAMP')),
                        'Close':x.get('CH_CLOSING_PRICE'),
                        'High':x.get('CH_TRADE_HIGH_PRICE'),
                        'Low':x.get('CH_TRADE_LOW_PRICE'),
                        'Volume':x.get('CH_TOT_TRADED_QTY')})
        df=pd.DataFrame(rows).set_index('Date').sort_index()
        for c in ['Close','High','Low','Volume']:
            df[c]=pd.to_numeric(df[c],errors='coerce')
        df=normalize_df(df)
        if df is not None and len(df)>=55:
            return df, 'NSE historical API'
    except Exception:
        pass
    return None, None



def alphavantage_data(symbol):
    key=os.getenv('ALPHAVANTAGE_API_KEY','').strip()
    if not key:
        return None, None
    try:
        url='https://www.alphavantage.co/query'
        params={'function':'TIME_SERIES_DAILY','symbol':symbol+'.BSE','outputsize':'full','apikey':key}
        r=requests.get(url,params=params,timeout=15,headers={'User-Agent':'Mozilla/5.0'})
        r.raise_for_status()
        j=r.json(); series=j.get('Time Series (Daily)',{})
        if not series:
            # Alpha Vantage India listing symbol suffix may differ; attempt NSE ticker suffix
            params['symbol']=symbol+'.NSE'
            r=requests.get(url,params=params,timeout=15,headers={'User-Agent':'Mozilla/5.0'})
            j=r.json();series=j.get('Time Series (Daily)',{})
        if not series:
            return None,None
        rows=[]
        for date,vals in series.items():
            rows.append({'Date':pd.to_datetime(date),'Close':vals.get('4. close'),'High':vals.get('2. high'),'Low':vals.get('3. low'),'Volume':vals.get('5. volume')})
        df=pd.DataFrame(rows).set_index('Date').sort_index()
        for c in ['Close','High','Low','Volume']:df[c]=pd.to_numeric(df[c],errors='coerce')
        df=normalize_df(df)
        if df is not None and len(df)>=55:return df.tail(150),'Alpha Vantage (API key)'
    except Exception:
        pass
    return None,None



def get_stock_data(symbol):
    for provider in (yahoo_data, nse_data, alphavantage_data):
        df, name = provider(symbol)
        if df is not None:
            return df, name
    return None, 'All configured providers failed'



def scan_stock(sym, side):
    df, provider = get_stock_data(sym)
    if df is None or len(df) < 55:
        return None, provider
    c=df['Close'].dropna();h=df['High'].dropna();l=df['Low'].dropna();v=df['Volume'].dropna()
    if len(c)<55:return None, provider
    last=float(c.iloc[-1]);ema20=float(c.ewm(span=20,adjust=False).mean().iloc[-1]);ema50=float(c.ewm(span=50,adjust=False).mean().iloc[-1])
    delta=c.diff();gain=delta.clip(lower=0).rolling(14).mean();loss=(-delta.clip(upper=0)).rolling(14).mean();rs=gain/loss.replace(0,float('nan'));rsi=float((100-100/(1+rs)).iloc[-1])
    avgvol=float(v.iloc[-21:-1].mean());relvol=float(v.iloc[-1]/avgvol) if avgvol else 0;recent_high=float(h.iloc[-21:-1].max());recent_low=float(l.iloc[-21:-1].min())
    score=0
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
    return {'symbol':sym,'price':round(last,2),'signal':signal,'score':score,'rsi':round(rsi,1),'relvol':round(relvol,2)}, provider


@app.route('/api/scan',methods=['POST'])
def api_scan():
    side=(request.json or {}).get('side','BTST').upper()
    if side not in ('BTST','STBT'):return jsonify({'error':'Invalid side'}),400
    found=[];errors=0;providers=set()
    provider_failures=[]
    for s in UNIVERSE:
        try:
            z, provider = scan_stock(s,side)
            if z:
                found.append(z);providers.add(provider)
            else:
                errors+=1
        except Exception as e:
            errors+=1
            provider_failures.append(f'{s}: {type(e).__name__}')
    found.sort(key=lambda x:x['score'],reverse=True)
    return jsonify({'side':side,'scanned':len(UNIVERSE),'received':len(found),'errors':errors,
                   'timestamp':datetime.now().strftime('%d-%b-%Y %H:%M'),'providers_used':sorted(providers),
                   'provider_status':'; '.join(sorted(providers)) if providers else 'Yahoo, NSE and optional Alpha Vantage unavailable',
                   'results':found[:10]})

@app.route('/health')
def health():return {'status':'ok'}
if __name__=='__main__':app.run(host='0.0.0.0',port=10000)
