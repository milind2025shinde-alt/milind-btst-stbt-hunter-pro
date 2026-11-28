from flask import Flask, request, jsonify, Response
import pandas as pd
import requests
import os
import time
import threading
from datetime import datetime, timedelta

app = Flask(__name__)

UNIVERSE = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY",
    "TCS", "LT", "BHARTIARTL", "ITC", "AXISBANK",
    "KOTAKBANK", "HINDUNILVR", "BAJFINFINANCE", "BAJAJFINSV",
    "MARUTI", "M&M", "TATAMOTORS", "TATASTEEL", "JSWSTEEL",
    "SUNPHARMA", "NTPC", "POWERGRID", "ONGC", "COALINDIA",
    "ADANIPORTS", "ADANIENT", "ULTRACEMCO", "GRASIM", "CIPLA",
    "DRREDDY", "WIPRO", "HCLTECH", "TECHM", "TRENT", "TITAN",
    "INDUSINDBK", "NESTLEIND", "ASIANPAINT", "EICHERMOT",
    "HEROMOTOCO", "TVSMOTOR", "BEL", "HAL", "IRCTC", "DLF",
    "VBL", "ZOMATO", "JIOFIN", "PFC", "RECLTD"
]

# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

CACHE_SECONDS = 900
REQUEST_TIMEOUT = 8

cache = {}
cache_lock = threading.Lock()

http = requests.Session()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


# --------------------------------------------------
# FRONTEND
# --------------------------------------------------

HTML = '''<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta charset="utf-8">
<title>MILIND BTST/STBT HUNTER PRO</title>

<style>
*{box-sizing:border-box}

body{
margin:0;
background:#071426;
color:#edf3fb;
font-family:Arial;
padding:16px
}

.wrap{max-width:900px;margin:auto}

.title{font-size:24px;font-weight:800}
.title span{color:#f4bf58}

.sub{color:#a8bad0;margin:8px 0 20px}

.card{
background:#142640;
border:1px solid #2b4262;
border-radius:20px;
padding:20px;
margin-bottom:16px
}

h2{margin:0 0 12px}

.desc{color:#a8bad0;line-height:1.5}

.buttons{display:flex;gap:10px;margin-top:16px}

.side{
flex:1;
border:0;
border-radius:12px;
padding:15px;
font-weight:bold;
font-size:17px;
background:#263d5d;
color:white
}

.active,.scan{background:#1976e8}

.scan{
width:100%;
border:0;
border-radius:12px;
padding:18px;
margin-top:12px;
color:white;
font-weight:bold;
font-size:18px
}

.stats{
display:grid;
grid-template-columns:repeat(3,1fr);
gap:10px
}

.stat{
background:#142640;
border:1px solid #2b4262;
border-radius:14px;
padding:14px;
color:#a8bad0
}

.stat b{
display:block;
color:white;
font-size:24px;
margin-top:8px
}

.notice{
background:#203a59;
padding:14px;
border-radius:12px;
margin:15px 0;
color:#f3c66a;
display:none;
overflow-wrap:anywhere
}

.tablewrap{overflow-x:auto}

table{
border-collapse:collapse;
width:100%;
min-width:620px
}

th,td{
text-align:left;
padding:11px;
border-bottom:1px solid #2b4262
}

th{color:#a8bad0}

small{color:#a8bad0}

@media(max-width:600px){
.stats{grid-template-columns:1fr}
}
</style>
</head>

<body>
<div class="wrap">

<div class="title">
MILIND <span>BTST / STBT HUNTER PRO</span>
</div>

<div class="sub">
NSE Daily Momentum Scanner · Multi-source data fallback
</div>

<div class="card">

<h2>Scan BTST & STBT Candidates</h2>

<div class="desc">
EMA20/EMA50 trend, RSI14, relative volume,
20-session breakout/breakdown ranking.
</div>

<div class="buttons">

<button id="b" class="side active"
onclick="pick('BTST')">🟢 BTST</button>

<button id="s" class="side"
onclick="pick('STBT')">🔴 STBT</button>

</div>

<button class="scan" onclick="scan()">⚡ SCAN NOW</button>

<p id="loading" style="display:none">
Scanning stocks. Please wait...
</p>

</div>

<div class="stats">

<div class="stat">
Symbols
<b id="u">—</b>
</div>

<div class="stat">
Data received
<b id="r">—</b>
</div>

<div class="stat">
Top candidates
<b id="t">—</b>
</div>

</div>

<div id="n" class="notice"></div>

<div class="card tablewrap">

<table>
<thead>
<tr>
<th>Rank</th>
<th>Symbol</th>
<th>Price</th>
<th>Signal</th>
<th>Score</th>
<th>RSI</th>
<th>Rel Vol</th>
</tr>
</thead>

<tbody id="rows">
<tr>
<td colspan="7">Press SCAN NOW to begin.</td>
</tr>
</tbody>

</table>

</div>

<small>
Method: EMA20/EMA50, RSI14, relative volume and 20-session
breakout/breakdown. Confirm liquidity, news and risk independently.
Screening signals are not recommendations.
</small>

</div>

<script>

let side='BTST';

function pick(x){
side=x;

document.getElementById('b')
.classList.toggle('active',x==='BTST');

document.getElementById('s')
.classList.toggle('active',x==='STBT');
}

async function scan(){

document.getElementById('loading').style.display='block';

let n=document.getElementById('n');
let rows=document.getElementById('rows');

n.style.display='none';

rows.innerHTML='<tr><td colspan="7">Scanning…</td></tr>';

try{

let res=await fetch('/api/scan',{
method:'POST',
headers:{'Content-Type':'application/json'},
body:JSON.stringify({side})
});

let d=await res.json();

if(!res.ok){
throw Error(d.error||('HTTP '+res.status));
}

document.getElementById('u').textContent=d.scanned;
document.getElementById('r').textContent=d.received;
document.getElementById('t').textContent=d.results.length;

n.style.display='block';

n.textContent=
`${d.side} Scan | ${d.timestamp} | Errors: ${d.errors} | Providers: ${d.providers_used.join(', ')}`;

rows.innerHTML='';

if(!d.results.length){

rows.innerHTML=
'<tr><td colspan="7">No candidates found.</td></tr>';

return;
}

d.results.forEach((x,i)=>{

let tr=document.createElement('tr');

tr.innerHTML=`
<td>${i+1}</td>
<td><b>${x.symbol}</b></td>
<td>₹${x.price}</td>
<td style="color:${side==='BTST'?'#5ce69c':'#ff697b'}">
${x.signal}
</td>
<td><b>${x.score}/100</b></td>
<td>${x.rsi}</td>
<td>${x.relvol}x</td>
`;

rows.appendChild(tr);

});

}catch(e){

n.style.display='block';
n.textContent='Scan failed: '+e.message;

rows.innerHTML=
'<tr><td colspan="7">Scan failed. Please try again.</td></tr>';

}finally{

document.getElementById('loading').style.display='none';

}

}

</script>
</body>
</html>'''


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.route('/')
def home():
    return Response(HTML, mimetype='text/html')


# --------------------------------------------------
# DATA NORMALIZATION
# --------------------------------------------------

def normalize_df(df):

    if df is None or df.empty:
        return None

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    needed = ['Close', 'High', 'Low', 'Volume']

    if not all(c in df.columns for c in needed):
        return None

    df = df[needed].copy()

    for col in needed:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    df = df.dropna(subset=['Close'])

    if len(df) < 55:
        return None

    return df


# --------------------------------------------------
# CACHE
# --------------------------------------------------

def get_cache(symbol):

    with cache_lock:

        item = cache.get(symbol)

        if item:

            timestamp, df, provider = item

            if time.time() - timestamp < CACHE_SECONDS:

                return df.copy(), provider

    return None, None


def save_cache(symbol, df, provider):

    with cache_lock:

        cache[symbol] = (
            time.time(),
            df.copy(),
            provider
        )


# --------------------------------------------------
# YAHOO DIRECT API
# --------------------------------------------------

def yahoo_data(symbol):

    cached, provider = get_cache(symbol)

    if cached is not None:

        return cached, provider

    try:

        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            + symbol + ".NS"
        )

        params = {
            'range': '6mo',
            'interval': '1d'
        }

        r = http.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        r.raise_for_status()

        j = r.json()

        result = j.get('chart', {}).get('result')

        if not result:

            return None, None

        payload = result[0]

        timestamps = payload.get('timestamp', [])

        quote = payload.get('indicators', {}).get('quote', [{}])[0]

        if not timestamps:

            return None, None

        df = pd.DataFrame(
            quote,
            index=pd.to_datetime(timestamps, unit='s')
        )

        df = df.rename(columns={
            'close': 'Close',
            'high': 'High',
            'low': 'Low',
            'volume': 'Volume'
        })

        df = normalize_df(df)

        if df is not None:

            save_cache(symbol, df, 'Yahoo Direct API')

            return df, 'Yahoo Direct API'

    except Exception:

        pass

    return None, None


# --------------------------------------------------
# NSE HISTORICAL API
# --------------------------------------------------

def nse_data(symbol):

    try:

        sess = requests.Session()

        headers = {
            'User-Agent': HEADERS['User-Agent'],
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://www.nseindia.com/'
        }

        # Obtain NSE cookies

        sess.get(
            'https://www.nseindia.com/',
            headers=headers,
            timeout=REQUEST_TIMEOUT
        )

        to_dt = datetime.now().date()

        from_dt = to_dt - timedelta(days=190)

        url = 'https://www.nseindia.com/api/historical/cm/equity'

        params = {
            'symbol': symbol,
            'series': '["EQ"]',
            'from': from_dt.strftime('%d-%m-%Y'),
            'to': to_dt.strftime('%d-%m-%Y')
        }

        r = sess.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT
        )

        r.raise_for_status()

        j = r.json()

        data = j.get('data', [])

        if not data:

            return None, None

        rows = []

        for x in data:

            rows.append({

                'Date': pd.to_datetime(
                    x.get('CH_TIMESTAMP'),
                    errors='coerce'
                ),

                'Close': x.get('CH_CLOSING_PRICE'),

                'High': x.get('CH_TRADE_HIGH_PRICE'),

                'Low': x.get('CH_TRADE_LOW_PRICE'),

                'Volume': x.get('CH_TOT_TRADED_QTY')

            })

        df = pd.DataFrame(rows)

        if df.empty:

            return None, None

        df = df.set_index('Date').sort_index()

        df = normalize_df(df)

        if df is not None:

            save_cache(symbol, df, 'NSE Historical API')

            return df, 'NSE Historical API'

    except Exception:

        pass

    return None, None


# --------------------------------------------------
# ALPHA VANTAGE
# --------------------------------------------------

def alphavantage_data(symbol):

    key = os.getenv('ALPHAVANTAGE_API_KEY', '').strip()

    if not key:

        return None, None

    try:

        url = 'https://www.alphavantage.co/query'

        params = {
            'function': 'TIME_SERIES_DAILY',
            'symbol': symbol,
            'outputsize': 'full',
            'apikey': key
        }

        r = requests.get(
            url,
            params=params,
            timeout=REQUEST_TIMEOUT
        )

        r.raise_for_status()

        j = r.json()

        series = j.get('Time Series (Daily)', {})

        if not series:

            return None, None

        rows = []

        for date, vals in series.items():

            rows.append({

                'Date': pd.to_datetime(date),

                'Close': vals.get('4. close'),

                'High': vals.get('2. high'),

                'Low': vals.get('3. low'),

                'Volume': vals.get('5. volume')

            })

        df = pd.DataFrame(rows)

        if df.empty:

            return None, None

        df = df.set_index('Date').sort_index()

        df = normalize_df(df)

        if df is not None:

            save_cache(symbol, df, 'Alpha Vantage')

            return df.tail(150), 'Alpha Vantage'

    except Exception:

        pass

    return None, None


# --------------------------------------------------
# DATA SOURCE FALLBACK
# --------------------------------------------------

def get_stock_data(symbol):

    providers = [
        yahoo_data,
        nse_data,
        alphavantage_data
    ]

    for provider_func in providers:

        try:

            df, name = provider_func(symbol)

            if df is not None and len(df) >= 55:

                return df, name

        except Exception:

            continue

    return None, 'All providers failed'


# --------------------------------------------------
# STOCK ANALYSIS
# --------------------------------------------------

def scan_stock(sym, side):

    df, provider = get_stock_data(sym)

    if df is None or len(df) < 55:

        return None, provider

    c = df['Close'].dropna()
    h = df['High'].dropna()
    l = df['Low'].dropna()
    v = df['Volume'].dropna()

    if len(c) < 55:

        return None, provider

    last = float(c.iloc[-1])

    ema20 = float(
        c.ewm(span=20, adjust=False).mean().iloc[-1]
    )

    ema50 = float(
        c.ewm(span=50, adjust=False).mean().iloc[-1]
    )

    # RSI

    delta = c.diff()

    gain = delta.clip(lower=0)

    loss = -delta.clip(upper=0)

    avg_gain = gain.rolling(14).mean()

    avg_loss = loss.rolling(14).mean()

    rs = avg_gain / avg_loss.replace(0, float('nan'))

    rsi_series = 100 - (100 / (1 + rs))

    rsi = rsi_series.iloc[-1]

    if pd.isna(rsi):

        rsi = 50.0

    rsi = float(rsi)

    # Relative volume

    avgvol = float(v.iloc[-21:-1].mean())

    current_volume = float(v.iloc[-1])

    relvol = (
        current_volume / avgvol
        if avgvol > 0
        else 0
    )

    # Breakout levels

    recent_high = float(h.iloc[-21:-1].max())

    recent_low = float(l.iloc[-21:-1].min())

    score = 0

    # ------------------------------------------
    # BTST
    # ------------------------------------------

    if side == 'BTST':

        if last > ema20:
            score += 20

        if ema20 > ema50:
            score += 20

        if 50 <= rsi <= 70:
            score += 20

        elif rsi > 70:
            score += 10

        if relvol >= 1.5:
            score += 20

        elif relvol >= 1.1:
            score += 10

        if last > recent_high:
            score += 20

        signal = (
            'BTST CANDIDATE'
            if score >= 60
            else 'WATCH'
        )

    # ------------------------------------------
    # STBT
    # ------------------------------------------

    else:

        if last < ema20:
            score += 20

        if ema20 < ema50:
            score += 20

        if 30 <= rsi <= 50:
            score += 20

        elif rsi < 30:
            score += 10

        if relvol >= 1.5:
            score += 20

        elif relvol >= 1.1:
            score += 10

        if last < recent_low:
            score += 20

        signal = (
            'STBT CANDIDATE'
            if score >= 60
            else 'WATCH'
        )

    return {

        'symbol': sym,

        'price': round(last, 2),

        'signal': signal,

        'score': score,

        'rsi': round(rsi, 1),

        'relvol': round(relvol, 2)

    }, provider


# --------------------------------------------------
# SCAN API
# --------------------------------------------------

@app.route('/api/scan', methods=['POST'])
def api_scan():

    side = (
        (request.json or {})
        .get('side', 'BTST')
        .upper()
    )

    if side not in ('BTST', 'STBT'):

        return jsonify({
            'error': 'Invalid scan side'
        }), 400

    found = []

    errors = 0

    providers_used = set()

    total = len(UNIVERSE)

    for index, symbol in enumerate(UNIVERSE):

        try:

            result, provider = scan_stock(
                symbol,
                side
            )

            if result:

                found.append(result)

                providers_used.add(provider)

            else:

                errors += 1

        except Exception:

            errors += 1

        # Controlled pause to reduce provider pressure

        time.sleep(0.15)

    found.sort(
        key=lambda x: x['score'],
        reverse=True
    )

    candidates = [
        x for x in found
        if x['score'] >= 60
    ]

    return jsonify({

        'side': side,

        'scanned': total,

        'received': len(found),

        'errors': errors,

        'timestamp': datetime.now().strftime(
            '%d-%b-%Y %H:%M'
        ),

        'providers_used': sorted(
            providers_used
        ),

        'provider_status': (
            ', '.join(sorted(providers_used))
            if providers_used
            else 'All data providers unavailable'
        ),

        'results': (
            candidates[:10]
            if candidates
            else found[:10]
        )

    })


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route('/health')
def health():

    return jsonify({
        'status': 'ok',
        'message': 'MILIND BTST/STBT Hunter backend running'
    })


# --------------------------------------------------
# START
# --------------------------------------------------

if __name__ == '__main__':

    app.run(
        host='0.0.0.0',
        port=int(os.environ.get('PORT', 10000))
    )
