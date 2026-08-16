"""Test-suite isolation from the developer's local configuration.

`Settings` reads `.env`, and `transit_backend.main` builds its settings at
import time. Without this, configuring the backend for a local run — enabling
OTP and the schedule index, which is exactly what makes the app usable — turns
the suite red, so "it works" and "it is verified" become mutually exclusive.

The suite must describe the code, not the machine it runs on.
"""

from transit_backend.config import Settings

Settings.model_config["env_file"] = None
