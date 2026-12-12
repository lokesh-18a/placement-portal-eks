import os
from flask import current_app


def upload_path(subdir):
    """Absolute folder for one kind of upload (resumes, offers, exports, reports).

    Everything lives under UPLOAD_DIR, which is a shared volume in Kubernetes,
    so a file written by the worker pod can be served by any API pod.
    """
    path = os.path.join(current_app.config['UPLOAD_DIR'], subdir)
    os.makedirs(path, exist_ok=True)
    return path
