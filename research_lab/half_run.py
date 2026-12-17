import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copyfile
from experiment8 import create, WINDOWS, ROOT, backtest


def half_run(source):
    run=create(source)
    path=copyfile(ROOT/'half_control.py',run/'strategies/half_control.py')
    manifest=json.loads((run/'manifest.json').read_text())
    manifest['hashes'][str(path.relative_to(run))]=hashlib.sha256(path.read_bytes()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(manifest,indent=2))
    def batch(label):
        backtest(run,manifest['image'],*WINDOWS[label],label,['G09'],market_timeout_ms=90000)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(batch,WINDOWS))
    return run


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description='Additional fixed half-size run for experiment 8')
    parser.add_argument('source',type=Path,help='Experiment 7 archive')
    half_run(parser.parse_args().source)
