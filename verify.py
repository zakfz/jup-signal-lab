"""Reproduce the supplied checks and test how much costs and individual days matter."""
from lab import indicators,fit,ROOT
import numpy as np
import pandas as pd

def verify():
    bars,feat,events=indicators()
    assert len(bars)==210240 and len(events)==116
    assert feat.obi.count()==6851 and feat.obi.dropna().abs().max()<=1
    assert (events.multiple>=2).all() and (events.active_seconds>=3).all()
    sensitivity=[]
    for minutes,n,expected in [(5,19869,-1.3075902),(15,6468,-1.1007713),(60,1643,-2.2255554)]:
        d=fit(bars,feat,minutes)
        assert len(d)==n and np.isclose((d.gross-d.cost).mean(),expected)
        assert d.time.is_monotonic_increasing and d.time.is_unique
        assert d[['gap','gross','cost','volume','funding','cvd']].notna().all().all()
        depth=d[d.gap*d.obi<0]
        if minutes==15:assert len(depth)==112 and np.isclose((depth.gross-depth.cost).mean(),1.032338)
        for label,x in [('baseline',d),('book imbalance',depth),('refill',d[d.gap*d.refill<0])]:
            for fee in (0,0.5,1,1.5,2,5,10):
                ret=x.gross-fee*x.cost
                grp=ret.groupby(ret.index.date).agg(['sum','size'])
                loo=(ret.sum()-grp['sum'])/(len(ret)-grp['size'])
                sensitivity.append([minutes,label,fee,len(x),len(grp),ret.mean(),ret.median(),loo.min(),loo.max()])
    pd.DataFrame(sensitivity,columns=['minutes','filter','cost_per_side_bp','signals','days','mean_net_bp',
       'median_net_bp','worst_mean_omitting_one_day_bp','best_mean_omitting_one_day_bp']).to_csv(ROOT/'sensitivity.csv',index=False)
    print("Checks passed. Sensitivity results saved.")
if __name__=='__main__':verify()
