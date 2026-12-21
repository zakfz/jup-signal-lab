"""Optional rebuild of ecosystem and derivatives files. Uses public downloads only."""
from pathlib import Path
import pandas as pd
import json
from urllib.request import urlopen
import zipfile,io
import sys
ROOT=Path(__file__).resolve().parent/'data'
def build(cache):
    cache.mkdir(exist_ok=True,parents=True)
    def get(name,url):
        file=cache/name
        if not file.exists():
            data=urlopen(url,timeout=60).read()
            if name.endswith('.zip'):
                if zipfile.ZipFile(io.BytesIO(data)).testzip(): raise ValueError(name)
            else:json.loads(data)
            file.write_bytes(data)
        return file
    daily={}
    for name,key,path in [('Solana','sol','overview/dexs/Solana?excludeTotalDataChart=false&excludeTotalDataChartBreakdown=true&dataType=dailyVolume'),('Jupiter','agg','summary/aggregators/jupiter?dataType=dailyVolume')]:
        chart=json.loads(get(key,'https://api.llama.fi/'+path).read_bytes())['totalDataChart']
        daily[name]=pd.Series({pd.Timestamp(t,unit='s',tz='UTC'):v for t,v in chart})
    d=pd.DataFrame(daily).sort_index().loc['2024-11-01':'2026-11-30']
    d.to_csv(ROOT/'activity.csv',index_label='day')
    for kind in ['fundingRate','metrics']:
        chunks=[]
        for m in pd.period_range('2024-12','2026-11',freq='M'):
            dailyfile=kind=='metrics'
            file=f"JUPUSDT-{kind}-{m}"+('-01' if dailyfile else '')+'.zip'
            base='daily' if dailyfile else 'monthly'
            chunks.append(pd.read_csv(get(file,f'https://data.binance.vision/data/futures/um/{base}/{kind}/JUPUSDT/{file}')))
        tab=pd.concat(chunks).sort_values(chunks[0].columns[0])
        if dailyfile:
            assert tab.symbol.eq('JUPUSDT').all()
            tab=tab[['create_time','sum_open_interest']].copy()
            tab['create_time']=pd.to_datetime(tab.create_time,utc=True)
        tab.to_csv(ROOT/(kind+'.csv'),index=False)
if __name__=='__main__':build(Path(sys.argv[1] if len(sys.argv)>1 else 'cache'))
