from pathlib import Path
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor
import gzip

def get(item):
    kind, month, coin = item
    url = f'https://download.gatedata.org/futures_usdt/{kind}/{month}/{coin}_USDT-{month}.csv.gz'
    dest = Path('runs/e6archive') / f'{coin}-{month}-{kind}.csv.gz'
    dest.parent.mkdir(exist_ok=True, parents=True)
    if dest.exists():
        return
    for i in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                data = response.read()
            if not gzip.decompress(data):
                raise ValueError('empty')
            dest.write_bytes(data)
            return
        except Exception as exc:
            if i == 2:
                print(dest, exc, flush=True)
                return dest

if __name__ == '__main__':
    months = [202512, *range(202601, 202610)]
    with ThreadPoolExecutor(5) as pool:
        failures = list(pool.map(get, [(kind, month, coin) for kind in ['candlesticks_1m','funding_applies']
                                      for month in months if kind != 'funding_applies' or month <= 202606
                                      for coin in ['BTC','ETH','SOL']]))
    if any(failures):
        raise SystemExit(1)
