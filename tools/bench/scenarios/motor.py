"""A3/A4/A6 acceptance on real HTTP; compares the same engine with/without sharing.

No upstream harness changes. Outputs contain only synthetic data and numeric metrics.
"""
import argparse
import ctypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('motor_bench_server', ROOT/'tools/bench/server.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def allocated(path):
    if os.name != 'nt':
        return path.stat().st_blocks*512
    high = ctypes.c_ulong()
    fn = ctypes.WinDLL('kernel32', use_last_error=True).GetCompressedFileSizeW
    fn.argtypes = (ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong))
    fn.restype = ctypes.c_ulong
    low = fn(str(path), ctypes.byref(high))
    if low == 0xFFFFFFFF:
        error = ctypes.get_last_error()
        if error in (2, 3):
            raise FileNotFoundError(str(path))
        if error:
            raise ctypes.WinError(error)
    return high.value*2**32+low


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT/'build/motor-bench.json')
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--only', default='throttle,slow3,free')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='sdm-motor-bench-') as folder:
        root = Path(folder)
        os.environ['SDM_DATA_DIR'] = str(root/'profile')
        from download_engine import DownloadTask
        import origin_budget
        count, mode, size = [0], ['throttle'], [64*2**20]
        lock = threading.Lock()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                start, end = map(int, self.headers['Range'][6:].split('-'))
                with lock:
                    if end > start:
                        count[0] += 1
                    number = count[0]
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {start}-{end}/{size[0]}')
                self.send_header('Content-Length', str(end-start+1))
                self.end_headers()
                # One eighth of peers: unambiguously below A6's one-quarter
                # threshold, rather than a boundary whose timing noise decides.
                rate = (512*1024 if number % 3 == 0 else 4*1024*1024) if mode[0] == 'slow3' else 4*1024*1024
                if mode[0] == 'free':
                    rate = 0
                began = time.monotonic()
                sent = 0
                try:
                    for offset in range(start, end+1, 65536):
                        data = fixture.chunk(offset, min(65536, end-offset+1))
                        self.wfile.write(data)
                        sent += len(data)
                        delay = sent/rate-(time.monotonic()-began) if rate else 0
                        if delay > 0:
                            time.sleep(delay)
                except OSError:
                    pass
        http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        http.daemon_threads = True
        threading.Thread(target=http.serve_forever, daemon=True).start()
        class Equal(DownloadTask):
            def _split_segment(self):
                return None
            def _retire_slow(self):
                pass
        results = {}
        try:
            for scenario in args.only.split(','):
                if scenario not in ('throttle', 'slow3', 'free'):
                    raise ValueError('Unknown synthetic scenario')
                mode[0] = scenario
                size[0] = (1024 if scenario == 'free' else 64)*2**20
                results[scenario] = {}
                for variant, task_type in (('equal', Equal), ('adaptive', DownloadTask)):
                    if scenario == 'free' and variant == 'equal':
                        continue
                    samples = []
                    for number in range(args.samples+1):
                        count[0] = 0
                        origin_budget.GLOBAL_BUDGET = origin_budget.OriginBudget(root/f'{scenario}-{variant}-{number}.db')
                        path = root/f'{scenario}-{variant}-{number}.bin'
                        task = task_type(number+1, f'http://127.0.0.1:{http.server_port}/file', path, 8)
                        started = time.monotonic()
                        task.start()
                        peak_disk, peak_files, tail = 0, 0, []
                        while task._worker.is_alive():
                            if time.monotonic()-started > 90:
                                task.cancel();task._worker.join(25)
                                raise RuntimeError('Synthetic benchmark timed out')
                            files = [p for p in root.glob(path.name+'*') if p.is_file()]
                            try:
                                peak_disk = max(peak_disk, sum(allocated(p) for p in files))
                                peak_files = max(peak_files, len([p for p in files if p.name.endswith('.sdmpart') or '.part.' in p.name or '.temp_final' in p.name]))
                            except FileNotFoundError:
                                pass
                            snap = task.transfer_snapshot()
                            share = sum(row['received'] for row in snap['rows'])/size[0]
                            if .9 <= share < .98:
                                tail.append(snap['active_count'])
                            task._worker.join(.01)
                        seconds = time.monotonic()-started
                        with path.open('rb') as handle:
                            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
                        value = dict(ok=task.status == 'Tamamlandı' and digest == fixture.expected_sha(size[0]),
                            seconds=round(seconds,3), peak_disk=peak_disk, size=size[0], peak_data_files=peak_files,
                            splits=task.split_count, replacements=task.slow_replacements,
                            tail_min=min(tail) if tail else None, tail_max=max(tail) if tail else None)
                        print(json.dumps(dict(scenario=scenario, variant=variant, sample=number, **value)), flush=True)
                        if number:
                            samples.append(value)
                        path.unlink()
                    results[scenario][variant] = dict(samples=samples, median_s=statistics.median(v['seconds'] for v in samples))
            accepted = all(v['ok'] for scenario in results.values() for variant in scenario.values() for v in variant['samples'])
            if 'throttle' in results:
                accepted &= results['throttle']['adaptive']['median_s'] <= results['throttle']['equal']['median_s']*1.05
            if 'slow3' in results:
                accepted &= (results['slow3']['adaptive']['median_s'] < results['slow3']['equal']['median_s']*.8
                             and any(v['replacements'] for v in results['slow3']['adaptive']['samples']))
            if 'free' in results:
                accepted &= all(v['peak_disk'] <= v['size']*1.02 and v['peak_data_files'] == 1 for v in results['free']['adaptive']['samples'])
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(dict(accepted=accepted, results=results), indent=2), encoding='utf-8')
            return 0 if accepted else 1
        finally:
            http.shutdown();http.server_close()


if __name__ == '__main__':
    raise SystemExit(main())
