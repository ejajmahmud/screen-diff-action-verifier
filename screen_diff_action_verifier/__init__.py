"""Screen Diff Action Verifier: deterministic pre/post-action UI transition verifier."""
from .core import (
    AssertionKind,
    AssertionOutcome,
    RegionDelta,
    RegionSnapshot,
    ScreenDiffVerifier,
    ScreenFrame,
    StateAssertion,
    VerificationError,
    VerificationResult,
)

__version__ = "0.1.0"
__all__ = [
    "AssertionKind",
    "AssertionOutcome",
    "RegionDelta",
    "RegionSnapshot",
    "ScreenDiffVerifier",
    "ScreenFrame",
    "StateAssertion",
    "VerificationError",
    "VerificationResult",
]
