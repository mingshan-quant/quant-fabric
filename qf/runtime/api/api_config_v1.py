"""Fixed API configuration without importing the retired Worker application."""
import os
from pathlib import Path

from producer.contract_v1 import ContractError


API_VERSION = "1.0.0"
DEFAULT_PROJECT_ROOT = "/opt/quant-fabric"


def project_root():
    """Keep the existing launcher setting; never create directories on import."""
    root = Path(os.environ.get("QUANT_FABRIC_ROOT", DEFAULT_PROJECT_ROOT))
    try:
        valid = (root.is_absolute() and ".." not in root.parts
                 and root.resolve(strict=True) == root and root.is_dir())
    except OSError:
        valid = False
    if not valid:
        raise ContractError("research_project_root_physical_directory_required")
    return root
