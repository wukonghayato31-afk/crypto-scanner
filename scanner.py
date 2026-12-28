import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
COINS = ["BTC","ETH","SOL","XRP","DOGE","ADA","LINK","AVAX","NEAR","SUI"]
STATE_FILE = "state.json"
MAX_PER_DAY = 3

def get_candles(coin, bar):
    url = f"https://www.okx.com/api/v5/market/candles?instId={coin}-USDT-SWAP&bar={bar}&limit=100"
    with urllib.request.urlopen(url, timeout=15) as r:
        data = json.load(r)["data"]
    data.reverse()
    return [{"o":float(x[1]),"h":float(x[2]),"l":float(x[3]),"c":float(x[4]),"v":float(x[5])} for x in data]

def ema(values, period):
    k = 2/(period+1)
    result = values[0]
    for v in values[1:]:
        result = v*k + result*(1-k)
    return result

def rsi(closes, period=14):
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i]-closes[i-1]
        gains.append(max(d,0)); losses.append(max(-d,0))
    avg_gain = sum(gains[-period:])/period
    avg_loss = sum(losses[-period:])/period
    if avg_loss == 0:
        return 100
    return 100 - (100/(1+avg_gain/avg_loss))

def atr(candles, period=14):
    ranges = []
    for i in range(1, len(candles)):
        ranges.append(max(candles[i]["h"]-candles[i]["l"],
                          abs(candles[i]["h"]-candles[i-1]["c"]),
                          abs(candles[i]["l"]-candles[i-1]["c"])))
    return sum(ranges[-period:])/period

def fmt(p):
    if p >= 100: return f"{p:.2f}"
    if p >= 1: return f"{p:.3f}"
    return f"{p:.5f}"

def analyse(coin):
    c5 = get_candles(coin, "5m")
    c15 = get_candles(coin, "15m")
    closes5 = [x["c"] for x in c5]
    closes15 = [x["c"] for x in c15]
    price = closes5[-1]
    ema9 = ema(closes5, 9); ema21 = ema(closes5, 21)
    trend21 = ema(closes15, 21); trend50 = ema(closes15, 50)
    r = rsi(closes5); a = atr(c5)
    vol_now = c5[-2]["v"]
    vol_avg = sum(x["v"] for x in c5[-22:-2])/20
    vol_ratio = vol_now/vol_avg if vol_avg else 0
    dist = abs(price-ema21)/a if a else 99

    long_score = 0; short_score = 0
    reasons_long = []; reasons_short = []

    if trend21 > trend50: long_score += 2; reasons_long.append("15m trend up")
    else: short_score += 2; reasons_short.append("15m trend down")

    if ema9 > ema21: long_score += 2; reasons_long.append("5m EMA bullish")
    else: short_score += 2; reasons_short.append("5m EMA bearish")

    if 52 <= r <= 68: long_score += 2; reasons_long.append(f"RSI {r:.0f}")
    if 32 <= r <= 48: short_score += 2; reasons_short.append(f"RSI {r:.0f}")

    if vol_ratio >= 1.4:
        long_score += 2; short_score += 2
        reasons_long.append(f"Volume x{vol_ratio:.1f}")
        reasons_short.append(f"Volume x{vol_ratio:.1f}")

    if dist <= 0.8:
        long_score += 2; short_score += 2
        reasons_long.append("Price near EMA21")
        reasons_short.append("Price near EMA21")

    if long_score >= 9 and long_score > short_score:
        side, score, reasons = "LONG", long_score, reasons_long
    elif short_score >= 9 and short_score > long_score:
        side, score, reasons = "SHORT", short_score, reasons_short
    else:
        return None

    if side == "LONG":
        entry_low, entry_high = price-0.25*a, price+0.15*a
        sl, tp1, tp2 = price-1.2*a, price+1.2*a, price+2.0*a
    else:
        entry_low, entry_high = price-0.15*a, price+0.25*a
        sl, tp1, tp2 = price+1.2*a, price-1.2*a, price-2.0*a

    return {"coin":coin,"side":side,"score":score,"price":price,
            "entry_low":entry_low,"entry_high":entry_high,
            "sl":sl,"tp1":tp1,"tp2":tp2,"reasons":reasons}

def send(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id":CHAT_ID,"text":text}).encode()
    urllib.request.urlopen(url, data=data, timeout=15)

def load_state(today):
    try:
        with open(STATE_FILE) as f: state = json.load(f)
    except:
        state = {}
    if state.get("date") != today:
        state = {"date":today,"count":0,"sent":{}}
    return state

def main():
    now = datetime.now(timezone(timedelta(hours=5,minutes=30)))
    today = now.strftime("%Y-%m-%d")
    state = load_state(today)
    if state["count"] >= MAX_PER_DAY:
        print("Daily limit reached"); return

    results = []
    for coin in COINS:
        try:
            result = analyse(coin)
            if result: results.append(result)
        except Exception as e:
            print(coin, e)

    results.sort(key=lambda x: x["score"], reverse=True)
    for s in results:
        key = f"{s['coin']}-{s['side']}"
        last = state["sent"].get(key, 0)
        if now.timestamp() - last < 4*3600:
            continue
        icon = "🟢" if s["side"]=="LONG" else "🔴"
        msg = (f"{icon} {s['side']} {s['coin']}/USDT\n"
               f"Score: {s['score']}/10\n\n"
               f"Entry: {fmt(s['entry_low'])} - {fmt(s['entry_high'])}\n"
               f"Target 1: {fmt(s['tp1'])}\n"
               f"Target 2: {fmt(s['tp2'])}\n"
               f"Stop Loss: {fmt(s['sl'])}\n\n"
               f"Reason: {', '.join(s['reasons'])}\n\n"
               f"Price entry zone eken godak athata gihin nam trade eka ganna epa.")
        send(msg)
        state["count"] += 1
        state["sent"][key] = now.timestamp()
        break

    with open(STATE_FILE,"w") as f:
        json.dump(state,f)
    print("Done", state)

if __name__ == "__main__":
    main()
