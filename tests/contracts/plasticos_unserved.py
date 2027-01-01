"""PlasticOS cartridge 0.6.6: in the repository, and not the one that is served.

``domains/plasticos/current.json`` names 0.6.5. Revision 0.6.6 is the one that
matches CEG's PlasticOS pack, and ``CHANGELOG.md`` says what has to happen before
it may be served. Its tests read it from here, so they keep proving those bytes
while production serves the older ones.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TENANT = ROOT / "domains/plasticos"
SHA_0_6_6 = "8783b26b64bdf4c814982575088a7646fc85f19cef0d1c0ecda6cf8f0b0551bb"
SPEC_0_6_6 = TENANT / "revisions" / SHA_0_6_6 / "spec.yaml"


def store_serving_0_6_6(root: Path) -> Path:
    """A copy of the published store under ``root`` whose pointer names 0.6.6."""
    shutil.copytree(TENANT, root / "plasticos")
    pointer = {"schema": "eie.domain-current/v1", "sha256": SHA_0_6_6}
    (root / "plasticos/current.json").write_text(json.dumps(pointer), encoding="utf-8")
    shutil.copyfile(SPEC_0_6_6, root / "plasticos/spec.yaml")
    return root
