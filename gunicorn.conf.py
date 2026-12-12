# Gunicorn settings for the API container (Dockerfile: gunicorn -c gunicorn.conf.py app:app).
import os
import shutil

bind = '0.0.0.0:8000'
workers = 2
threads = 4
timeout = 60
graceful_timeout = 20
accesslog = '-'

# Prometheus metrics across worker processes: each worker writes to a shared directory and the
# master serves the combined view on METRICS_PORT (not routed by the Ingress, so not public).
# Set here, in the master, before any worker imports the app.
_metrics_dir = os.environ.setdefault('PROMETHEUS_MULTIPROC_DIR', '/tmp/prometheus_multiproc')
shutil.rmtree(_metrics_dir, ignore_errors=True)
os.makedirs(_metrics_dir, exist_ok=True)
METRICS_PORT = int(os.environ.get('METRICS_PORT', '9100'))


def when_ready(server):
    from prometheus_flask_exporter.multiprocess import GunicornPrometheusMetrics
    GunicornPrometheusMetrics.start_http_server_when_ready(METRICS_PORT)


def child_exit(server, worker):
    from prometheus_flask_exporter.multiprocess import GunicornPrometheusMetrics
    GunicornPrometheusMetrics.mark_process_dead_on_child_exit(worker.pid)
