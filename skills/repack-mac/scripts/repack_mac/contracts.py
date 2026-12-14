"""Machine-readable I/O contracts, exit codes, and failure taxonomy."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import IntEnum
from typing import Any


SCHEMA_VERSION = "1.0"


class ExitCode(IntEnum):
    """Canonical exit-code ladder shared across all repack-mac subcommands."""

    OK = 0
    ERR_HOST_PREREQ = 2
    ERR_INPUT_UNTRUSTED = 3
    ERR_INNO_LOG_FAILURE = 4
    ERR_HASH_MISMATCH = 5
    ERR_BUNDLE_PLIST = 6
    ERR_MACOS_POLICY = 7


TAXONOMY_BY_EXIT: dict[int, str] = {
    ExitCode.OK: "OK",
    ExitCode.ERR_HOST_PREREQ: "ERR_HOST_PREREQ",
    ExitCode.ERR_INPUT_UNTRUSTED: "ERR_INPUT_UNTRUSTED",
    ExitCode.ERR_INNO_LOG_FAILURE: "ERR_INNO_LOG_FAILURE",
    ExitCode.ERR_HASH_MISMATCH: "ERR_HASH_MISMATCH",
    ExitCode.ERR_BUNDLE_PLIST: "ERR_BUNDLE_PLIST",
    ExitCode.ERR_MACOS_POLICY: "ERR_MACOS_POLICY",
}


@dataclass
class CommandEnvelope:
    """Versioned JSON output contract returned by every repack-mac CLI command."""

    command: str
    status: str
    exit_code: int
    taxonomy: str
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_envelope(
    command: str,
    exit_code: ExitCode,
    data: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    errors: list[str] | None = None,
) -> CommandEnvelope:
    """Build a CommandEnvelope with status derived deterministically from exit_code."""
    warn_list = warnings or []
    err_list = errors or []
    if exit_code == ExitCode.OK:
        status = "warn" if warn_list else "ok"
    else:
        status = "error"
    return CommandEnvelope(
        command=command,
        status=status,
        exit_code=int(exit_code),
        taxonomy=TAXONOMY_BY_EXIT[int(exit_code)],
        data=data or {},
        warnings=warn_list,
        errors=err_list,
    )
