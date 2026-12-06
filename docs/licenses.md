# Dependency licenses

| Package | Use | License |
| --- | --- | --- |
| fastapi | web app | MIT |
| uvicorn | server | BSD-3-Clause |
| pydantic | models, validation | MIT |
| jinja2 | templates | BSD-3-Clause |
| htmx (vendored, v2) | UI interactions | 0BSD |
| sse-starlette | live console/logs | BSD-3-Clause |
| typer | CLI | MIT |
| httpx | downloads | BSD-3-Clause |
| psutil | process control | BSD-3-Clause |
| keyring | RCON passwords in the OS keychain | MIT |
| platformdirs | config/data paths | MIT |
| python-a2s | server query | MIT |

Dev only: pytest (MIT), ruff (MIT), pip-licenses (MIT).
Do not use the `rcon` PyPI package (GPLv3); we write our own RCON client.

Desktop shell (B2c): pywebview (BSD-3-Clause) and its dependencies bottle (MIT), proxy_tools (MIT),
pythonnet (MIT), clr_loader (MIT, checked from its LICENSE file), cffi (MIT-0), pycparser (BSD-3-Clause);
infi.systray (BSD) and setuptools (MIT). pystray was rejected: LGPL-3.
