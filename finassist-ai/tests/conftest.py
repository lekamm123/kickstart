"""Keep the suite offline: a developer's .env may select paid live providers."""

from __future__ import annotations

import os

from app.config import Settings

Settings.model_config["env_file"] = None
for _name in Settings.model_fields:
    os.environ.pop(_name.upper(), None)
