"""Build the interactive JUP research report with local inputs. No orders or credentials."""
import argparse,webbrowser,json
from pathlib import Path
import pandas as pd
import numpy as np
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'
def read_index(name):
    x=pd.read_csv(DATA/name,index_col=0)
    x.index=pd.to_datetime(x.index,utc=True)
    if not x.index.is_unique or not x.index.is_monotonic_increasing:raise ValueError(name)
    return x

def indicators():
    # A fresh download takes precedence over the included six-month files.
    if (DATA / 'prices.csv.gz').exists():
        bars = read_index('prices.csv.gz')
    else:
        files = sorted((DATA / 'prices').glob('*.csv.gz'))
        if not files:
            raise FileNotFoundError("Missing price history. Run python3 download.py")
        bars = pd.concat([read_index(p) for p in files])
    assert bars.index.equals(pd.date_range('2024-12-01','2026-12-01',freq='5min',inclusive='left',tz='UTC'))
    depth=read_index('book.csv')
    imbalance=depth.imbalance.reindex(bars.index)
    # Positive CVD indicates net buyer-initiated activity in USDT over the last hour.
    delta=2*bars.JUPUSDT_taker_buy_usdt-bars.JUPUSDT_volume_usdt
    cvd=delta.rolling(12).sum()
    refills=pd.read_csv(DATA/'refills.csv',parse_dates=['window_end'])
    bucket=refills.window_end.dt.ceil('5min')-pd.Timedelta(minutes=5)
    notion=(refills.direction*refills.usdt).groupby(bucket).sum()
    refill=notion.reindex(bars.index,fill_value=0).where(imbalance.notna())
    # Use the day two days before the bar opens. Published data may be revised.
    daily=read_index('activity.csv').asfreq('D')
    ratios=daily/daily.shift().rolling(7).mean()
    activity=(ratios.Solana+ratios.Jupiter)/2
    activity=activity.shift(2).reindex(bars.index.normalize()).set_axis(bars.index)
    f=pd.read_csv(DATA/'fundingRate.csv')
    f.index=pd.to_datetime(f.calc_time,unit='ms',utc=True)
    rate=(f.last_funding_rate*10000).reindex(bars.index,method='ffill',tolerance=pd.Timedelta('9h'))
    oi=read_index('metrics.csv').sum_open_interest.reindex(bars.index)
    change=100*(oi/oi.shift(12)-1)
    return bars,pd.DataFrame(dict(obi=imbalance,cvd=cvd,refill=refill,volume=activity,funding=rate,oi=change)),refills

def fit(bars,features,minutes):
    width=minutes//5
    prices=bars[['JUPUSDT_close_usdt','SOLUSDT_close_usdt','BTCUSDT_close_usdt']].iloc[width-1::width]
    idx=prices.index
    months=idx.tz_localize(None).to_period('M')
    r=np.log(prices).diff().to_numpy()*10000
    X=np.column_stack([np.ones(len(r)),r[:,1:]])
    rows=[]
    for month in months.unique()[3:]:
        tr=(months>=month-3)&(months<month)&np.isfinite(r).all(axis=1)
        b=np.linalg.lstsq(X[tr],r[tr,0],rcond=None)[0]
        e=r[:,0]-X@b
        q=np.quantile(abs(e[tr]),[.90,.95,.99])
        k=np.flatnonzero((months[:-1]==month)&(months[1:]==month)&(abs(e[:-1])>=q[0]))
        weights=np.array([1,-b[1],-b[2]])
        weights/=np.abs(weights).sum()
        move=np.expm1(r[k+1]/10000)
        side=-np.sign(e[k])
        gross=(move@weights)*side*10000
        cost=2+move@abs(weights)
        d=pd.DataFrame(dict(time=(idx[k]+pd.Timedelta(minutes=5)).asi8//1000000000,
              gap=e[k],tier=np.select([abs(e[k])>=q[2],abs(e[k])>=q[1]],[99,95],90),
              gross=gross,cost=cost,reversed=(e[k]*e[k+1]<0).astype(int)),index=idx[k])
        d['time']=[int(t.timestamp()) for t in (idx[k]+pd.Timedelta(minutes=5))]
        d=d.join(features)
        # Refill sums cover the full signal interval only if all contributing bars have coverage.
        if width>1:
            d['refill']=features.refill.rolling(width).sum().reindex(d.index)
        rows.append(d)
    return pd.concat(rows)

RULES=['Depth','Flow','Refill','Activity','Funding']
def evaluate(df,fee=1):
    side=-np.sign(df.gap)
    base=df.gross-df.cost*fee
    rules=[df.obi*side>0,df.cvd*side>0,df.refill*side>0,df.volume>1,df.funding*side<0]
    for name,col,mask in zip(['Baseline']+RULES,['gap','obi','cvd','refill','volume','funding'],[df.gap.notna()]+rules):
        valid=df[col].notna()
        yield dict(rule=name,eligible=int(valid.sum()),signals=int(mask.sum()),reversal_pct=100*df.reversed[mask].mean(),
                   eligible_net_bp=base[valid].mean(),gross_bp=df.gross[mask].mean(),net_bp=base[mask].mean())

def build(fee):
    bars,features,refills=indicators()
    payload={}
    stats=[]
    for minutes in (5,15,60):
        d=fit(bars,features,minutes)
        stats.extend(dict(minutes=minutes,**row) for row in evaluate(d,fee))
        payload[str(minutes)]=json.loads(d.round({'gap':5,'gross':7,'cost':8,'cvd':2,'volume':5,'funding':6,'oi':4,'refill':2}).to_json(orient='values'))
    depth=read_index('book.csv')
    windows=[]
    for w in refills.itertuples(index=False):
        stamp=w.window_end.ceil('5min')-pd.Timedelta(minutes=5)
        snap=depth.loc[stamp].to_list() if stamp in depth.index else None
        windows.append([int(w.window_end.timestamp()),*list(w)[1:],snap])
    payload['refills']=windows
    payload['fee']=fee
    summary=pd.DataFrame(stats)
    print(summary.round(4).to_string(index=False))
    summary.to_csv(ROOT/'comparison.csv',index=False)
    report=ROOT/'JUP_Dashboard.html'
    report.write_text((ROOT/'dashboard.template').read_text(encoding='utf8').replace('__DATA__',json.dumps(payload,separators=(',',':'),allow_nan=False)),encoding='utf8')
    return report
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cost',default=1.,type=float,help='Basis points per side, 0 to 20')
    parser.add_argument('--no-open',action='store_true')
    a=parser.parse_args()
    if not 0<=a.cost<=20:parser.error('Use 0 to 20 bp per side')
    path=build(a.cost)
    if not a.no_open:webbrowser.open(path.as_uri())
