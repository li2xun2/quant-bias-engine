"""Join Gate archives to the pinned experiment 5 snapshot inside the lab image."""
from pathlib import Path
import pandas as pd


def build(root, old, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for coin in ('BTC','ETH','SOL'):
        for kind, folder, step in [('15m-futures','candlesticks', '15min'), ('1h-funding_rate','funding','8h'),
                                   ('1h-futures','e6hours','1h'), ('1h-mark','e6hours','1h'),
                                   ('4h-futures','e6history','4h'), ('1d-futures','e6history','1D')]:
            name = f'{coin}_USDT_USDT-{kind}.feather'
            tail = pd.read_feather(old/name).set_index('date')
            if folder.startswith('e6'):
                head = pd.read_feather(root/folder/'data/gate/futures'/name).set_index('date')
            else:
                files = sorted((root/'e6archive').glob(f'{coin}-*-{folder}*.csv.gz'))
                head = pd.concat([pd.read_csv(f,header=None) for f in files])
                head.index = pd.to_datetime(head.pop(0),unit='s',utc=True)
                if not head.index.is_monotonic_increasing or not head.index.is_unique:
                    raise ValueError(name)
                if folder == 'funding':
                    aligned = head.index.round('8h')
                    if abs(head.index - aligned).max() > pd.Timedelta(seconds=5):
                        raise ValueError('Unexpected settlement time')
                    head.index = aligned
                    head.columns = ['funding_rate']
                else:
                    head.columns = ['volume','close','high','low','open']
                    print(coin,'partial 15m buckets:',(head.resample(step).size() < 15).sum())
                    head = head.resample(step).agg(dict(open='first',high='max',low='min',close='last',volume='sum'))
            overlap = head.index.intersection(tail.index)
            cols = ['funding_rate'] if folder == 'funding' else ['open','high','low','close']
            diff = (head.loc[overlap,cols] - tail.loc[overlap,cols]).abs().max(axis=1)
            print(name, len(overlap), 'overlap differences:', (diff>1e-9).sum())
            if not len(overlap) or (folder=='funding' and diff.max()>1e-9):
                raise ValueError(name)
            data = pd.concat([head[head.index < tail.index.min()],tail]).sort_index()
            if data.isna().any().any() or not (data.index.to_series().diff().dropna()==pd.Timedelta(step)).all():
                raise ValueError(f'Gap or duplicate: {name}')
            data.index.name = 'date'
            data.astype(float).reset_index().to_feather(dest/name)


if __name__ == '__main__':
    build(Path('/runs'),Path('/old'),Path('/out'))
