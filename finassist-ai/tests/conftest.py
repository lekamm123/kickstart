"""Keep the suite offline: a developer's .env may select paid live providers.

Tests marked ``live`` are deselected by default. They receive the real
configuration only through the ``live_env`` fixture.
"""

from __future__ import annotations

import os

import pytest
from app.config import Settings
from dotenv import dotenv_values

_names = {name.upper() for name in Settings.model_fields}
_live_env = {k: v for k, v in {**dotenv_values(".env"), **os.environ}.items() if k in _names and v}

Settings.model_config["env_file"] = None
for _name in _names:
    os.environ.pop(_name, None)


@pytest.fixture()
def live_env(request) -> dict[str, str]:
    """Real credentials, for tests marked live only."""
    if request.node.get_closest_marker("live") is None:
        pytest.fail("live_env may only be used by tests marked live")
    return dict(_live_env)
