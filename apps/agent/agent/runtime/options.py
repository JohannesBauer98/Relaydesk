"""Fixed startup choices. Discovery and consent checks belong to the poll loop."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol


class ExecutionMode(Enum):
    SINGLE_APP = "single"
    LOCAL_APPS = "local"
    MANAGED_APPS = "managed"
    FULL_DESKTOP = "desktop"


class StopFile(Protocol):
    def exists(self) -> bool: ...


@dataclass(frozen=True)
class WorkerOptions:
    mode: ExecutionMode
    stop_file: StopFile
    once: bool = False
    app: Optional[str] = None
    local_apps: tuple[tuple[str, str], ...] = ()
    revision: str = ""
    allowed_paths: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.mode, ExecutionMode):
            raise ValueError("Invalid execution mode")
        if (self.mode is ExecutionMode.SINGLE_APP) != bool(self.app):
            raise ValueError("Single-app mode requires one foreground target")
        if (self.mode is ExecutionMode.LOCAL_APPS) != bool(self.local_apps):
            raise ValueError("Local launcher mode requires approved applications")
