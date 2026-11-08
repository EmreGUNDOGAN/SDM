"""Measure SDM's DownloadTask against tools/bench/server.py; prints one JSON line per run.

Usage: python -I tools/bench/run_sdm.py [--conns 8] [--repeat 3] [--only throttle,drop]
Profile is a temp dir (SDM_DATA_DIR); downloaded files are deleted. 1 warm-up run is discarded,
then the median of --repeat runs is reported. CPU = process time of this process, memory = peak
working set (Windows), so run one scenario set per process for clean numbers.
"""
import argparse
import ctypes
import hashlib
import json
import os
import statistics
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
os.environ['SDM_DATA_DIR'] = tempfile.mkdtemp(prefix='sdm-bench-profile-')
os.environ.setdefault('NO_PROXY', '*')
from download_engine import DownloadTask  # noqa: E402
from server import expected_sha, serve  # noqa: E402

SCENARIOS = {'throttle': 256, 'free': 1024, 'limit4': 64, 'drop': 256}
DONE = ('Tamamlandı', 'Hata', 'İptal Edildi')


def peak_mib():
    if os.name != 'nt':
        return None

    class PMC(ctypes.Structure):
        _fields_ = [('cb', ctypes.c_ulong), ('PageFaultCount', ctypes.c_ulong),
                    ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                    ('a', ctypes.c_size_t), ('b', ctypes.c_size_t), ('c', ctypes.c_size_t),
                    ('d', ctypes.c_size_t), ('e', ctypes.c_size_t), ('f', ctypes.c_size_t)]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    if not k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        return None
    return round(pmc.PeakWorkingSetSize / (1 << 20), 1)


def sha_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def one(base, scen, mib, conns, out):
    urllib.request.urlopen(base + '/stats?reset=1').read()
    dest = out / f'{scen}.bin'
    task = DownloadTask(1, f'{base}/{scen}/{mib}/file.bin', dest, num_connections=conns)
    cpu0, t0 = time.process_time(), time.time()
    task.start()
    while task.status not in DONE and time.time() - t0 < 600:
        time.sleep(0.05)
    secs, cpu = time.time() - t0, time.process_time() - cpu0
    ok = task.status == 'Tamamlandı' and dest.exists() and sha_of(dest) == expected_sha(mib << 20)
    stats = json.loads(urllib.request.urlopen(base + '/stats').read()).get(f'{scen}/{mib}', {})
    dest.unlink(missing_ok=True)
    return {'ok': ok, 'seconds': secs, 'cpu_s': cpu, 'requests': stats.get('requests'),
            'peak_conns': stats.get('peak_conns'), 'status': task.status}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--conns', type=int, default=8)
    ap.add_argument('--repeat', type=int, default=3)
    ap.add_argument('--only', default=','.join(SCENARIOS))
    ap.add_argument('--port', type=int, default=18765)
    a = ap.parse_args()
    srv = serve(a.port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{a.port}'
    out = Path(tempfile.mkdtemp(prefix='sdm-bench-out-'))
    for scen in a.only.split(','):
        mib = SCENARIOS[scen]
        one(base, scen, mib, a.conns, out)  # warm-up, discarded
        runs = [one(base, scen, mib, a.conns, out) for _ in range(a.repeat)]
        secs = statistics.median(r['seconds'] for r in runs)
        print(json.dumps({'engine': 'sdm', 'scenario': scen, 'MiB': mib, 'conns': a.conns,
                          'all_ok': all(r['ok'] for r in runs), 'statuses': [r['status'] for r in runs],
                          'median_s': round(secs, 2), 'MiB_s': round(mib / secs, 1),
                          'cpu_s': round(statistics.median(r['cpu_s'] for r in runs), 2),
                          'peak_conns': max(r['peak_conns'] or 0 for r in runs),
                          'peak_mem_mib': peak_mib()}, ensure_ascii=False), flush=True)
    srv.shutdown()


if __name__ == '__main__':
    main()
