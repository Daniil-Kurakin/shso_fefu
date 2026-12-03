"""Copy this entry point to the domain's document root in ISPmanager."""

import os
import site
import sys
from pathlib import Path

project_home = Path.home() / "shso"
site.addsitedir(str(project_home / ".venv" / "lib" / "python3.12" / "site-packages"))
sys.path.insert(0, str(project_home / "app"))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.ispmanager"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
