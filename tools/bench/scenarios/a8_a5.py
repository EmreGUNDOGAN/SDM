"""A8/A5 acceptance against Claude's unchanged bench server.

python tools/bench/scenarios/a8_a5.py --harness tools/bench --output build/a8-a5.json
Until the bench branch is merged, --harness may point to an ignored exact copy.
One discarded warmup + three samples per case. Every output must match SHA-256.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
import os

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--harness', type=Path, default=ROOT / 'tools' / 'bench')
    parser.add_argument('--output', type=Path, default=ROOT / 'build' / 'a8-a5.json')
    parser.add_argument('--port', type=int, default=18765)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('sdm_bench_server', args.harness / 'server.py')
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    rejected = [0]
    counter_lock = threading.Lock()

    class CountingHandler(server.Handler):
        def _empty(self, code):
            if code == 503:
                with counter_lock:rejected[0] += 1
            return super()._empty(code)

    # No benchmark-server behavior is replaced: only count its existing 503s.
    http = ThreadingHTTPServer(('127.0.0.1', args.port), CountingHandler)
    http.daemon_threads = True
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    results = {}
    try:
        with tempfile.TemporaryDirectory(prefix='sdm-a8-a5-') as temporary:
            os.environ['SDM_DATA_DIR'] = temporary
            from download_engine import DownloadTask
            import origin_budget

            def run(case, scenario, connections, index):
                deadline = time.monotonic() + 10
                while True:
                    with server.LOCK:
                        idle = not any(server.ACTIVE.values())
                    if idle:break
                    if time.monotonic() > deadline:raise RuntimeError('Bench server did not become idle')
                    time.sleep(.02)
                with server.LOCK:server.STATS.clear()
                with counter_lock:rejected[0] = 0
                random.seed(42)
                origin_budget.GLOBAL_BUDGET = origin_budget.OriginBudget(Path(temporary) / f'{case}.db')
                size = 256 if scenario == 'drop' else 64
                path = Path(temporary) / f'{case}-{index}.bin'
                task = DownloadTask(index + 1, f'http://127.0.0.1:{args.port}/{scenario}/{size}/file.bin',
                                    path, connections)
                cpu, started = time.process_time(), time.monotonic()
                task.start();task._worker.join(600)
                if task._worker.is_alive():
                    task.cancel();task._worker.join(30)
                    raise RuntimeError('Bench download timed out')
                elapsed, cpu = time.monotonic() - started, time.process_time() - cpu
                digest = None
                if path.exists():
                    with open(path, 'rb') as handle:
                        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
                expected = server.expected_sha(size << 20)
                with server.LOCK:stats = dict(server.STATS.get(f'{scenario}/{size}', {}))
                with counter_lock:errors = rejected[0]
                value = dict(status=task.status, sha256=digest, expected_sha256=expected,
                    ok=task.status == 'Tamamlandı' and digest == expected,
                    seconds=round(elapsed, 3), cpu_s=round(cpu, 3), rejected_503=errors,
                    peak_connections=stats.get('peak_conns'), requests=stats.get('requests'))
                path.unlink(missing_ok=True)
                print(json.dumps(dict(case=case, sample=index, **value)), flush=True)
                return value

            for case, scenario, connections in (('drop8', 'drop', 8), ('drop16', 'drop', 16),
                                                 ('limit4', 'limit4', 8)):
                warmup = run(case, scenario, connections, 0)
                samples = [run(case, scenario, connections, i) for i in range(1, 4)]
                results[case] = dict(warmup=warmup, samples=samples,
                    median_s=statistics.median(item['seconds'] for item in samples),
                    all_sha_ok=all(item['ok'] for item in [warmup, *samples]))
    finally:
        http.shutdown();http.server_close();thread.join(5)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding='utf-8')
    accepted = all(case['all_sha_ok'] for case in results.values()) and all(
        sample['rejected_503'] == 0 for sample in results['limit4']['samples'])
    print(json.dumps(dict(accepted=accepted, output=str(args.output))), flush=True)
    return 0 if accepted else 1


if __name__ == '__main__':
    raise SystemExit(main())
