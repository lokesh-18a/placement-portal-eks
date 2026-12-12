#!/usr/bin/env python3
"""Small load generator for the HPA demo: concurrent logins (password hashing is CPU-bound).

Usage: python scripts/load_test.py --url http://<alb> --password <admin pw> --seconds 180 --workers 20
Prints requests/s, error count and latency percentiles every 15 s.
"""
import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request


def worker(url, body, stop, lat, errs, lock):
    while not stop.is_set():
        t = time.perf_counter()
        req = urllib.request.Request(url, data=body, method='POST', headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
            ok = True
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            ok = False
        dt = time.perf_counter() - t
        with lock:
            (lat if ok else errs).append(dt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', required=True)
    ap.add_argument('--email', default='admin@institute.com')
    ap.add_argument('--password', required=True)
    ap.add_argument('--seconds', type=int, default=180)
    ap.add_argument('--workers', type=int, default=20)
    a = ap.parse_args()

    body = json.dumps({'email': a.email, 'password': a.password}).encode()
    stop, lock = threading.Event(), threading.Lock()
    lat, errs = [], []
    threads = [threading.Thread(target=worker, args=(a.url.rstrip('/') + '/auth/login', body, stop, lat, errs, lock),
                                daemon=True) for _ in range(a.workers)]
    for t in threads:
        t.start()
    start = last = time.time()
    while time.time() - start < a.seconds:
        time.sleep(15)
        with lock:
            window, e = lat[:], len(errs)
            lat.clear(); errs.clear()
        now = time.time()
        if window:
            q = statistics.quantiles(window, n=100)
            print(f"t={now - start:5.0f}s  {len(window) / (now - last):6.1f} req/s  errors={e:3d}  "
                  f"p50={q[49] * 1000:6.0f}ms  p95={q[94] * 1000:6.0f}ms", flush=True)
        else:
            print(f"t={now - start:5.0f}s  no successful requests, errors={e}", flush=True)
        last = now
    stop.set()


if __name__ == '__main__':
    main()
