"""Correctness checks on the factor-construction chain (read-only)."""
import glob, json, sys
import numpy as np, pandas as pd
sys.path.insert(0, ".")
from smart_beta import factors
from smart_beta.factors.compute import FUNCTIONS
from smart_beta.data.sources.edgar_fields import asof_matrix

DS = "../data_store"
m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
ev = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet")
asg = pd.read_parquet(sorted(glob.glob(f"{DS}/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet"))[-1])
tick = dict(zip(asg["security_key"], asg["ticker"]))
m["ticker"] = m["key"].map(tick)
s = m[(m.date >= "2016-01-01") & (m.date <= "2026-07-31")]
u = s[s.universe]
b = u[u["rank"] <= 1000]

print("== A. point-in-time: every event usable strictly after its filing date ==")
print("events:", len(ev), " available<=filed:", int((ev.available <= ev.filed).sum()),
      " median lag days:", (ev.available - ev.filed).dt.days.median(), " max:", (ev.available - ev.filed).dt.days.max())
print("period_end > filed (impossible):", int((ev.period_end > ev.filed).sum()))
lag = (ev.filed - ev.period_end).dt.days
print("filing lag after period end, days: p5 %d  p50 %d  p95 %d  p99 %d" % tuple(lag.quantile([.05, .5, .95, .99])))

print("\n== B. staleness of the value in force at formation (benchmark top-1000 rows) ==")
dates = np.array(sorted(b.date.unique())).astype("datetime64[ns]")
keys = sorted(b.key.unique())
di = {d: i for i, d in enumerate(dates)}; ki = {k: j for j, k in enumerate(keys)}
r, c = b.date.map(di).to_numpy(), b.key.map(ki).to_numpy()
pe = {}
for f in ("equity", "total_assets", "net_income", "operating_income", "cfo", "revenue", "cogs"):
    P = asof_matrix(ev, f, dates, keys, column="period_end")
    pe[f] = P[r, c]
    age = (b.date.to_numpy().astype("datetime64[ns]") - pe[f]).astype("timedelta64[D]").astype(float)
    have = ~np.isnat(pe[f])
    print(f"{f:<17} coverage {have.mean():6.1%}  age days p50 {np.nanmedian(age[have]):4.0f}  p95 {np.nanpercentile(age[have],95):4.0f}"
          f"  >270d {np.mean(age[have] > 270):5.1%}  >400d {np.mean(age[have] > 400):5.1%}")
for a_, b_ in (("net_income", "equity"), ("operating_income", "equity"), ("cfo", "net_income"), ("cogs", "revenue"), ("net_income", "total_assets")):
    both = ~np.isnat(pe[a_]) & ~np.isnat(pe[b_])
    gap = np.abs((pe[a_] - pe[b_]).astype("timedelta64[D]").astype(float))
    print(f"period mismatch {a_} vs {b_}: differ {np.mean(gap[both] > 5):5.1%}  differ>100d {np.mean(gap[both] > 100):5.1%}")

print("\n== C. factor coverage in the benchmark by year (share of top-1000 rows with a value) ==")
specs = factors.load("classic")
cov = pd.DataFrame({sp["name"]: FUNCTIONS[sp["fn"]](b).replace([np.inf, -np.inf], np.nan).notna().groupby(b.date.dt.year).mean() for sp in specs})
print((cov.loc[[2016, 2019, 2022, 2025]] * 100).round(0).to_string())
fin = b.is_financial
print("financials share of benchmark rows: %.1f%%" % (fin.mean() * 100))

print("\n== D. aggregate sanity (benchmark, year-end months) ==")
for d in ("2016-12-30", "2019-12-31", "2022-12-30", "2024-12-31"):
    x = b[b.date == d]
    print(d, "n", len(x), " sum mcap $%.1fT" % (x.company_mcap.sum() / 1e12),
          " E/P %.2f%%" % (x.net_income.sum() / x.company_mcap[x.net_income.notna()].sum() * 100),
          " B/M %.3f" % (x.equity.sum() / x.company_mcap[x.equity.notna()].sum()),
          " top5:", ",".join(x.nlargest(5, "company_mcap").ticker.astype(str)))

print("\n== E. spot checks against reported figures ($B) at 2024-03-28 ==")
ref = {"AAPL": (None, 353, 74), "MSFT": (None, 471, 238), "JPM": (49.6, 3875, 328), "XOM": (36.0, 376, 205), "WMT": (15.5, 252, 84),
       "NVDA": (29.8, 66, 43), "JNJ": (35.2, 168, 69), "HD": (15.1, 77, 1.0)}
x = b[b.date == "2024-03-28"].set_index("ticker")
for t, (ni, ta, eq) in ref.items():
    if t in x.index:
        row = x.loc[t]
        print(f"{t:<5} NI ttm {row.net_income/1e9:7.1f} (ref {ni})  TA {row.total_assets/1e9:7.0f} (ref {ta})  EQ {row.equity/1e9:6.1f} (ref {eq})"
              f"  mcap {row.company_mcap/1e9:6.0f}  beta {row.beta252:.2f}  mom {row.mom_12_1:+.2f}")
    else:
        print(t, "not in benchmark at that date")

print("\n== F. extreme / suspicious factor values in the universe ==")
for sp in specs:
    v = FUNCTIONS[sp["fn"]](u).replace([np.inf, -np.inf], np.nan)
    q = v.quantile([.001, .01, .5, .99, .999])
    print(f"{sp['name']:<13} p0.1 {q.iloc[0]:9.3f}  p1 {q.iloc[1]:8.3f}  p50 {q.iloc[2]:7.3f}  p99 {q.iloc[3]:8.3f}  p99.9 {q.iloc[4]:9.3f}")

print("\n== G. replication against French (from the stored cards) ==")
cards = json.load(open(f"{DS}/campaign1/cards_v1_1/cards.json"))
def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if "french" in k.lower() or "corr_" in k.lower():
                if not isinstance(v, (dict, list)):
                    print(path + "/" + k, round(v, 3) if isinstance(v, float) else v)
            walk(v, path + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o[:12]):
            walk(v, path + f"[{v.get('name', i) if isinstance(v, dict) else i}]")
walk(cards)
