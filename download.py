import argparse
import calendar
import csv
import gzip
import hashlib
import io
import math
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import tempfile
import time
from urllib.request import urlopen
import zipfile

SYMBOLS = ('JUPUSDT', 'SOLUSDT', 'BTCUSDT')
UTC = timezone.utc

def month_shift(month, delta):
    y, m = map(int, month.split('-'))
    yr, mo = divmod(y * 12 + m - 1 + delta, 12)
    return f'{yr:04d}-{mo + 1:02d}'

def download(url, dest):
    for attempt in range(3):
        try:
            print('Fetching', url, flush=True)
            with urlopen(url, timeout=60) as response, dest.open('wb') as out:
                shutil.copyfileobj(response, out)
            return
        except OSError as err:
            if getattr(err, 'code', 0) in (400,401,403,404,451) or attempt == 2:
                raise
            time.sleep(2**attempt)

def candles(symbol, month, folder):
    name = f'{symbol}-5m-{month}.zip'
    url = f'https://data.binance.vision/data/spot/monthly/klines/{symbol}/5m/{name}'
    archive = folder / name
    checksum = folder / (name + '.CHECKSUM')
    if not checksum.exists() or not archive.exists():
        download(url + '.CHECKSUM', checksum)
        download(url, archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != checksum.read_text().split()[0].lower():
        raise ValueError(f'Checksum failed for {name}. Retry with a fresh output folder.')
    bars = {}
    with zipfile.ZipFile(archive) as z, z.open(name[:-4] + '.csv') as stream:
        for row in csv.reader(io.TextIOWrapper(stream, encoding='utf-8-sig')):
            if not row or row[0].lower().startswith('open'):
                continue
            stamp = int(row[0])
            unit = 1000000 if stamp >= 10**15 else 1000
            t, sub = divmod(stamp, unit)
            if sub or t % 300 or t in bars or datetime.fromtimestamp(t,UTC).strftime('%Y-%m') != month:
                raise ValueError(f'Unexpected timestamp for {symbol}: {stamp}')
            if not math.isfinite(float(row[4])) or float(row[4]) <= 0:
                raise ValueError(f'Bad close for {symbol} at {t}')
            bars[t] = (row[4],row[7],row[8],row[10])
    if not bars:
        raise ValueError(f'Empty file for {symbol}')
    return bars

def merge(months, folder):
    output = folder / f'aligned_{months[0]}_to_{months[-1]}.csv'
    previous, valid = {}, 0
    fields = ['close_usdt','volume_usdt','trades','taker_buy_usdt','return_bp']
    with tempfile.NamedTemporaryFile(mode='w', dir=folder, delete=False, newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['bar_open_utc'] + [s+'_'+k for s in SYMBOLS for k in fields])
        for month in months:
            records = {s:candles(s, month, folder) for s in SYMBOLS}
            start = datetime.strptime(month,'%Y-%m').replace(tzinfo=UTC)
            count = 288 * calendar.monthrange(start.year,start.month)[1]
            print(month, 'missing bars', {s:count-len(r) for s,r in records.items()})
            if not set.intersection(*(set(r) for r in records.values())):
                raise ValueError('No common timestamps for ' + month)
            for i in range(count):
                t = int(start.timestamp()) + 300*i
                row = [datetime.fromtimestamp(t,UTC).isoformat()]
                complete = True
                for s in SYMBOLS:
                    bar = records[s].get(t)
                    if bar is None:
                        previous.pop(s,None)
                        row.extend([''] * len(fields))
                        complete = False
                        continue
                    px = float(bar[0])
                    ret = round(10000*math.log(px/previous[s]),8) if s in previous else ''
                    complete = complete and ret != ''
                    row.extend([*bar,ret])
                    previous[s] = px
                writer.writerow(row)
                valid += int(complete)
    Path(f.name).replace(output)
    print('Rows with three usable returns:', valid, 'File:', output)

    return output

def sample(month, folder):
    # A price-level update cannot identify the original owner or hidden size.
    for kind in ('trades','incremental_book_L2'):
        url = f"https://datasets.tardis.dev/v1/binance/{kind}/{month.replace('-', '/')}/01/JUPUSDT.csv.gz"
        out = folder / f'JUPUSDT_{month}-01_{kind}.csv.gz'
        if out.exists():
            print('Using existing sample', out)
            continue
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            p = Path(tmp) / 'sample.gz'
            download(url, p)
            with gzip.open(p, 'rt', encoding='utf-8-sig') as file:
                reader = csv.DictReader(file)
                first = next(reader,None)
                if not first or first.get('symbol','').upper() != 'JUPUSDT':
                    raise ValueError('Unexpected sample contents for ' + kind)
                required = {'price','amount','side','timestamp'}
                if kind != 'trades':
                    required.add('is_snapshot')
                if not required.issubset(first):
                    raise ValueError('Unexpected columns for ' + kind)
                while file.read(1024*1024):
                    pass  # verify gzip integrity through end of file
            p.replace(out)
        print('Saved', out)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Optional public data rebuild for the historical experiment")
    parser.add_argument("--books",action="store_true",help="Fetch 24 first-day spot order book and trade samples")
    args=parser.parse_args()
    folder=Path(__file__).resolve().parent/"cache"
    folder.mkdir(exist_ok=True)
    months=[month_shift("2024-12",i) for i in range(24)]
    if args.books:
        for m in months: sample(m,folder)
    else:
        csv_file=merge(months,folder)
        with csv_file.open("rb") as f,gzip.open(folder.parent/"data"/"prices.csv.gz","wb") as target:
            shutil.copyfileobj(f,target)
