"""Reconstruct first-day L2 samples from Tardis Binance files, using receipt times.
Run python3 detect.py /path/to/jup_public_data. No future order book events are used.
"""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
import csv,gzip,sys
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parent/'data'
def time_str(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat()
def read_day(p):
    day=p.name.split('_')[1]
    start=int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    trades=defaultdict(lambda:defaultdict(float))
    with gzip.open(p.with_name(p.name.replace('incremental_book_L2','trades')),'rb') as f:
        next(f)
        for row in f:
            _,_,_,ts,_,side,px,size=row.split(b',')
            sec=int(ts)//1000000
            trades[sec][(b'bid' if side==b'sell' else b'ask',float(px))]+=float(size)
    book={b'ask':{},b'bid':{}}
    levels={}
    windows=[]
    rows=[]
    second=start
    latest=0
    before={}
    snap=False
    def openings():
        return {key:book[key[0]].get(key[1],0) for key in trades.get(second,{})}
    def finish():
        end=second+1
        age=end*1000000-latest
        if age<0 or age>10000000:
            levels.clear()
        else:
            for key,volume in trades.get(second,{}).items():
                prior=before.get(key,0)
                final=book[key[0]].get(key[1],0)
                if prior<=0 or final<=0:
                    continue
                # Implied additions net of cancellations over each active second.
                # Require that at least half the traded size seems to be replaced.
                restored=max(0,final-prior+volume)
                s=levels.setdefault(key,[0,0,0,0,0])
                s[0]+=1
                s[1]+=int(restored>=volume*.5)
                s[2]+=volume
                s[3]=max(prior,final,s[3])
                s[4]+=min(volume,restored)
        if end%30==0:
            for (side,price),(hits,refills,qty,peak,added) in levels.items():
                direction=1 if side==b'bid' else -1
                # Still quoted at the end of the fixed 30 s observation window.
                if (hits>=3 and refills>=2 and qty>=2*peak and qty*price>=500
                    and book[side].get(price,0)>0 and added>=.5*qty):
                    windows.append([time_str(end),direction,price,hits,refills,
                                    round(qty,4),round(peak,4),round(qty/peak,3),round(qty*price,2)])
            levels.clear()
        if end%300 or not (0<=age<=10000000):
            return
        a,b=book[b'ask'],book[b'bid']
        if min(len(a),len(b))<5:return
        asks=sorted(a)[:5]
        bids=sorted(b,reverse=True)[:5]
        if asks[0]<=bids[0]:return
        av=sum(a[q] for q in asks)
        bv=sum(b[q] for q in bids)
        rows.append([time_str(end-300),bids[0],asks[0],round(20000*(asks[0]-bids[0])/(asks[0]+bids[0]),6),
                     round((bv-av)/(bv+av),7),age/1000,*[round(b[q],3) for q in bids],*[round(a[q],3) for q in asks]])
    with gzip.open(p,'rb') as f:
        next(f)
        for line in f:
            _,_,_,ts,flag,side,px,size=line.split(b',')
            ts=int(ts)
            if ts>=(start+86400)*1000000:break
            while ts>=(second+1)*1000000:
                finish()
                second+=1
                before=openings() if second*1000000-latest<=10000000 else {}
            if flag==b'true':
                if not snap:
                    book[b'ask'].clear()
                    book[b'bid'].clear()
                    before.clear()
                    levels.clear()
                snap=True
            else:
                snap=False
            latest=ts
            size=float(size)
            if size>0: book[side][float(px)]=size
            else: book[side].pop(float(px),None)
    while second<start+86400:
        finish()
        second+=1
        before=openings()
    print(day,len(rows),len(windows),flush=True)
    return rows,windows

if __name__=='__main__':
    paths=sorted(Path(sys.argv[1]).glob('JUPUSDT_????-??-01_incremental_book_L2.csv.gz'))
    if len(paths)!=24:raise SystemExit('Expected all 24 sample days.')
    with ProcessPoolExecutor(4) as pool:
        results=list(pool.map(read_day,paths))
    with (ROOT/'book.csv').open('w',newline='') as f,(ROOT/'refills.csv').open('w',newline='') as g:
        b,w=csv.writer(f),csv.writer(g)
        b.writerow(['bar','bid','ask','spread','imbalance','age_ms',*[f'{s}{k}' for s in ('bid','ask') for k in range(1,6)]])
        w.writerow(['window_end','direction','price','active_seconds','refill_seconds','quantity','max_visible','multiple','usdt'])
        for rows,windows in results:
            b.writerows(rows)
            w.writerows(windows)
