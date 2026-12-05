import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TmpCase:
    """Workspace-local temp directory.

    tempfile.mkdtemp() creates a 0700 DACL that the Windows sandbox token cannot
    write inside; a plain mkdir under the repo inherits the workspace ACL.
    """

    def __init__(self) -> None:
        self.path = ROOT / "tests" / "_tmp" / uuid.uuid4().hex
        self.path.mkdir(parents=True, exist_ok=True)

    def sub(self, name: str) -> Path:
        target = self.path / name
        target.mkdir(parents=True, exist_ok=True)
        return target

    def file(self, name: str) -> Path:
        return self.path / name

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


def synthetic_span(kind: str, name: str, status: str = "ok", **attrs):
    return {"kind": kind, "name": name, "status": status, "attributes": attrs}
