"""Puts the agents of ai/agents in Hermes' list of machines (Settings > Machines).

Runs at every start, so a new key reaches Hermes. Machines added by hand stay.
"""

import os
import sys

sys.path.insert(0, "/opt/hermes")

from hermes_cli.gateway_connections import find_connection, remove_connection, save_connection  # noqa: E402

# The refiner was called planner until January 2027
if find_connection("planner"):
    remove_connection("planner")

for name in ("refiner", "designer", "reviewer"):
    save_connection(
        {
            "id": name,
            "kind": "remote",
            "label": name.capitalize(),
            "url": f"http://{name}.ai.svc.cluster.local:9120",
            "authMode": "token",
            "token": os.environ[f"{name.upper()}_WEB_KEY"],
        }
    )
