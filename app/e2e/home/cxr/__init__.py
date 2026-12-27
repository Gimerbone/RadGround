"""Test stand-in: the real package, but with e2e/home/cxr/api/__main__.py as the service."""

import os

__path__.append(os.path.join(os.environ["E2E_REPO"], "src", "cxr"))
