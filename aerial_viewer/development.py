"""
Development-only browser version checks, independent of imagery and runtime data.
Each server instance changes its token so connected pages refresh after a restart.
"""

from hashlib import sha256
from uuid import uuid4

from flask import jsonify


def frontend_version(root, instance):

    entries = []

    for directory, extensions in [("static", {".js", ".css"}), ("templates", {".html"})]:

        for path in sorted((root / directory).rglob("*")):

            if not path.is_file() or path.suffix not in extensions: continue

            stat = path.stat()
            entries.append(f"{path.relative_to(root)}:{stat.st_mtime_ns}:{stat.st_size}")

    return instance + ":" + sha256("\n".join(entries).encode()).hexdigest()


def install_reload(app, root):

    instance = uuid4().hex
    app.config.setdefault("AUTO_RELOAD", False)
    app.jinja_env.globals["development_version"] = lambda: frontend_version(root, instance)

    @app.get("/api/development/version")
    def development_version():

        enabled = app.config["AUTO_RELOAD"]
        response = jsonify(enabled=enabled, version=frontend_version(root, instance) if enabled else None)
        response.cache_control.no_store = True

        return response
