"""Production settings for a Passenger process on shared hosting."""

import json
import os
from pathlib import Path

environment = Path.home() / "shso" / "environment.json"
if environment.is_file():
    for key, value in json.loads(environment.read_text(encoding="utf-8")).items():
        os.environ.setdefault(key, value)

from .prod import *  # noqa: E402

if DB_ENGINE != "mysql":
    raise ImproperlyConfigured("ISPmanager requires DJANGO_DB_ENGINE=mysql")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "shso_cache",
    }
}
Q_CLUSTER = {**Q_CLUSTER, "sync": True}
