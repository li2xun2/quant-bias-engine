import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / 'user_data'
BASE = 'HumanBiasExecutionStrategy'
MODELS = [BASE, 'NoTilt', 'FreshTilt', 'TrendER']


def prepare(exchange, scalp=False, data_root=SOURCE / 'data', *, stop_study=False, profit_study=False):
    run = ROOT / 'runs' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    strategies = run / 'strategies'
    strategies.mkdir(parents=True)
    shutil.copy(SOURCE / 'strategies' / (BASE + '.py'), strategies)
    shutil.copy(ROOT / 'variants.py', strategies)
    if profit_study:
        shutil.copy(ROOT / 'profit_variants.py', strategies)
    if stop_study or profit_study:
        shutil.copy(ROOT / 'stop_variants.py', strategies)
    coins = ['BTC', 'ETH', 'SOL'] if scalp else ['BTC', 'ETH']
    pairs = [f'{coin}/USDT:USDT' for coin in coins]
    config = dict(timeframe='15m', dry_run=True, dry_run_wallet=1000 if scalp else 100, stake_currency='USDT', stake_amount='unlimited',
                  max_open_trades=len(pairs), trading_mode='futures', margin_mode='isolated', fee=0.0005,
                  exchange=dict(name=exchange, pair_whitelist=pairs), pairlists=[dict(method='StaticPairList')],
                  entry_pricing=dict(price_side='other', use_order_book=True),
                  exit_pricing=dict(price_side='other', use_order_book=True))
    (run / 'config.json').write_text(json.dumps(config, indent=2))
    data = run / 'data' / exchange / 'futures'
    data.mkdir(parents=True)
    for coin in coins:
        for kind in ['15m-futures', '1h-futures', '4h-futures', '1d-futures', '1h-mark', '1h-funding_rate']:
            name = f'{coin}_USDT_USDT-{kind}.feather'
            shutil.copy(data_root / exchange / 'futures' / name, data)
    image = subprocess.check_output(['docker','image','inspect','freqtradeorg/freqtrade:stable','--format','{{.Id}}'], text=True).strip()
    hashes = {str(path.relative_to(run)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in run.rglob('*') if path.is_file()}
    (run / 'manifest.json').write_text(json.dumps(dict(image=image, hashes=hashes), indent=2))
    return run, image


def backtest(run, image, start, end, label, models, *, fee=None, market_timeout_ms=None):
    folder = run / label
    folder.mkdir()
    span = f'{start:%Y%m%d}-{end:%Y%m%d}'
    command = ['docker','run','--rm','--cpus=2','--memory=2g','-v',f'{run}:/lab',image,
               'backtesting','--userdir','/lab','-c','/lab/config.json','--cache','none',
               '--timerange',span,'--backtest-directory','/lab/'+label,'--export','trades','--strategy-list',*models]
    if market_timeout_ms is not None:
        command[3:3] = ['-e', f'FREQTRADE__EXCHANGE__CCXT_ASYNC_CONFIG__TIMEOUT={market_timeout_ms}']
    if fee is not None:
        index = command.index('--strategy-list')
        command[index:index] = ['--fee', str(fee)]
    print(label, span, models, flush=True)
    (folder / 'command.json').write_text(json.dumps(command))
    with (folder / 'run.log').open('wb') as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=900, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--exchange', choices=['gate','binance'], default='gate')
    parser.add_argument('--start', default='20261001')
    parser.add_argument('--end', default='20261212')
    parser.add_argument('--walk', action='store_true')
    parser.add_argument('--scalp', action='store_true', help='Run the isolated SCALP baseline')
    parser.add_argument('--data-root', type=Path, default=SOURCE / 'data')
    args = parser.parse_args()
    if args.scalp and args.walk:
        parser.error('--walk requires a model comparison')
    start, end = [datetime.strptime(value,'%Y%m%d') for value in (args.start,args.end)]
    if (end-start).days < (42 if args.walk else 1):
        parser.error('Invalid window length')
    run, image = prepare(args.exchange, args.scalp, args.data_root)
    print(run, flush=True)
    if not args.walk:
        backtest(run, image, start, end, 'compare', ['ScalpBaseline'] if args.scalp else MODELS)
    else:
        from report import winner
        while start + timedelta(days=42) <= end:
            split = start + timedelta(days=28)
            train = f'train-{start:%Y%m%d}'
            backtest(run, image, start, split, train, MODELS)
            selected = winner(run / train)
            backtest(run, image, split, split+timedelta(days=14), f'test-{split:%Y%m%d}', [selected])
            start += timedelta(days=14)
    from report import render
    render(run)


if __name__ == '__main__':
    main()
