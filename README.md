# GEX Levels for TradingView (ES from SPX, NQ from NDX)

Gamma exposure (GEX) levels from the last US close, drawn on your ES or NQ chart.

![Preview](data/preview.png)

## What you get

- The top 10 strikes by gamma exposure, each with its own on/off switch
- Gamma flip, call wall and put wall, each with its own switch
- Optional: next-expiry walls and the expected one-day move
- A gamma ladder on the right side: one bar per strike, green for positive and red for negative
- The gamma curve drawn over the ladder, so you can see where it crosses zero
- A table: strike, ES/NQ price, GEX, distance from the price now
- Background colour: above or below the gamma flip
- Alerts when price crosses the flip or a wall
- A red warning when the data is old

It works on ES, MES, SPX, SPY, NQ, MNQ, NDX and QQQ.

## First time

1. `pip install -r requirements.txt`
2. `python build.py`
3. Open `GEX_Levels.pine`, copy all of it into TradingView's Pine Editor, and press "Add to chart".
4. Use a 1 to 60 minute chart.

## Every day

Pine Script is not able to download option data. That is why there is one step a day:

1. After about 7:00 am New York time, run `python build.py`. On Windows you can double-click `run_daily.bat` instead.
2. Open `data/paste_into_tradingview.txt`. Paste the SPX line and the NDX line into the indicator's settings.

`run_daily.bat` also opens `dashboard.html`: the same levels in your browser, with switches, a ladder, a table and copy buttons.
To see ES or NQ prices there, type the future's 4:00 pm New York price once a day.

`python preview.py` draws the levels as a picture, to check them without TradingView.

## Formulas

| What | How |
|---|---|
| Gamma | Black-Scholes: `e^(-qT) * n(d1) / (S * IV * sqrt(T))` |
| GEX of one option | `gamma * open interest * 100 * S^2 * 1%`. Calls count as plus, puts as minus. In US dollars per 1% index move |
| GEX of a strike | The sum over every expiry |
| Top 10 | The 10 biggest strikes by net GEX (plus or minus), within 15% of the close |
| Call wall | The strike at or above the close with the most positive net GEX |
| Put wall | The strike at or below the close with the most negative net GEX |
| Gamma flip | The index price where total GEX crosses zero. Every gamma is recalculated at each price |
| Expected move | `close * VIX1D / sqrt(252)`. NDX uses VIX1D scaled by VXN / VIX |
| SPX to ES, NDX to NQ | `level + (future's price at the 4:00 pm New York close - index close)`. Measured by the script on your own chart |
| SPY, QQQ | `level * (ETF price at that close / index close)` |

## What is exact and what is an estimate

- **Exact:** open interest (from the OCC, the official clearing house), index closes, and the maths.
- **Estimate: volatility.** There is no free feed of every option's volatility. The script fits a curve to the VIX family
  (VIX1D to VIX1Y, and VXN for NDX). For real volatility, save the quote table from cboe.com by hand and run
  `python build.py --spx-csv spx.csv --ndx-csv ndx.csv`.
- **Estimate: who holds what.** "Dealers are long calls and short puts" is the standard assumption. Nobody publishes the truth.
- **Day of the data.** The OCC posts the new open interest the next morning. Run too early and you get the day before.
  The script prints a NOTE, and the table on the chart shows the date.
- GEX levels show where option hedging may be heavy. They do not say where price will go.

## How much does the volatility estimate matter?

Each build repeats the work with 6 wrong volatility curves (15% too high or too low, steeper or flatter).
For the close of 2 Dec 2026:

| | Flip | Flip in the 6 tests | Call wall | Put wall | Top 10 kept |
|---|---|---|---|---|---|
| SPX | 7,439.58 | 7,421 to 7,459 | 7,600 in all 6 | 7,300 in all 6 | 9 or 10 |
| NDX | 27,356.81 | 27,293 to 27,417 | 27,875 in all 6 | 27,000 in all 6 | 8 to 10 |

NDX has few open contracts (about 0.2 million, against 25.5 million for SPX). One big position can make a level, so trust
NDX levels less.

## Tests

`python -m pytest` (12 tests). They check:

- gamma against a numerical derivative, and put-call parity
- the GEX formula, the flip and the walls
- the file readers and the open-interest date
- the data lines the Pine script reads

## Sources

| Data | Source |
|---|---|
| Open interest, SPX and NDX | OCC series search: `https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPX` |
| VIX1D, VIX9D, VIX, VIX3M, VIX6M, VIX1Y, VXN | Cboe daily files: `https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv` |
| SPX and NDX close, 3-month T-bill rate | FRED: series `SP500`, `NASDAQ100`, `DTB3` |
| ES and NQ price at the close | TradingView, on your chart |

Looked at and not used: Cboe's option chain (refuses scripts), Yahoo and Nasdaq (their rules forbid automated reading).
Check each source's terms before you share or sell the data. Cboe allows personal use only.
