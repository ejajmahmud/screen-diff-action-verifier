"""Core pre/post-action UI state-transition differ and RLVR verifier."""
from dataclasses import dataclass, field
from difflib import unified_diff
from enum import Enum
import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple


class AssertionKind(str, Enum):
    TEXT_CONTAINS = "text_contains"
    TEXT_CHANGED = "text_changed"
    REGION_CHANGED = "region_changed"
    REGION_UNCHANGED = "region_unchanged"
    NODE_APPEARED = "node_appeared"
    NODE_DISAPPEARED = "node_disappeared"
    STATE_EQUALS = "state_equals"


class VerificationError(ValueError):
    """Raised when screen frames or assertions are malformed."""


@dataclass(frozen=True)
class RegionSnapshot:
    """Captured UI region with visual hash/bytes, accessibility text, and state flags."""

    region_id: str
    bbox: Tuple[int, int, int, int]
    pixel_hash: str
    ax_text: str = ""
    ax_state: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_raw_bytes(
        cls,
        region_id: str,
        bbox: Tuple[int, int, int, int],
        raw_pixels: bytes,
        ax_text: str = "",
        ax_state: Optional[Dict[str, Any]] = None,
    ) -> "RegionSnapshot":
        digest = hashlib.sha256(raw_pixels).hexdigest()[:16]
        return cls(
            region_id=region_id,
            bbox=bbox,
            pixel_hash=digest,
            ax_text=ax_text,
            ax_state=dict(ax_state or {}),
        )


@dataclass
class ScreenFrame:
    """Point-in-time snapshot of screen regions and active focus metadata."""

    frame_id: str
    timestamp_ms: int
    regions: Sequence[RegionSnapshot]
    focused_id: Optional[str] = None
    title: str = ""

    def __post_init__(self) -> None:
        if self.timestamp_ms < 0:
            raise VerificationError("timestamp_ms must be non-negative")
        seen = set()
        for r in self.regions:
            if r.region_id in seen:
                raise VerificationError(f"Duplicate region_id in frame {self.frame_id!r}: {r.region_id!r}")
            seen.add(r.region_id)

    def region_map(self) -> Dict[str, RegionSnapshot]:
        return {r.region_id: r for r in self.regions}


@dataclass(frozen=True)
class StateAssertion:
    """Expected post-action transition condition for deterministic UI verification."""

    kind: AssertionKind
    target_region: str
    expected_value: Any = None
    state_key: Optional[str] = None
    weight: float = 1.0

    def __post_init__(self) -> None:
        if self.weight <= 0:
            raise VerificationError("Assertion weight must be positive")
        if self.kind == AssertionKind.STATE_EQUALS and not self.state_key:
            raise VerificationError("STATE_EQUALS assertion requires state_key")


@dataclass
class RegionDelta:
    region_id: str
    status: str  # added, removed, changed, unchanged
    hash_changed: bool
    text_changed: bool
    state_changed: bool
    text_diff: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "region_id": self.region_id,
            "status": self.status,
            "hash_changed": self.hash_changed,
            "text_changed": self.text_changed,
            "state_changed": self.state_changed,
            "text_diff": list(self.text_diff),
        }


@dataclass
class AssertionOutcome:
    assertion: StateAssertion
    passed: bool
    observed: Any
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.assertion.kind.value,
            "target_region": self.assertion.target_region,
            "passed": self.passed,
            "observed": self.observed,
            "reason": self.reason,
        }


@dataclass
class VerificationResult:
    verified: bool
    reward_score: float
    any_visual_change: bool
    changed_regions: List[str]
    deltas: List[RegionDelta]
    outcomes: List[AssertionOutcome]
    latency_ms: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "verified": self.verified,
            "reward_score": round(self.reward_score, 4),
            "any_visual_change": self.any_visual_change,
            "changed_regions": list(self.changed_regions),
            "deltas": [d.to_dict() for d in self.deltas],
            "outcomes": [o.to_dict() for o in self.outcomes],
            "latency_ms": self.latency_ms,
        }


class ScreenDiffVerifier:
    """Evaluates pre/post UI frame transitions against deterministic RLVR assertions."""

    def compute_deltas(self, pre: ScreenFrame, post: ScreenFrame) -> List[RegionDelta]:
        pre_map = pre.region_map()
        post_map = post.region_map()
        all_ids = sorted(set(pre_map) | set(post_map))
        deltas: List[RegionDelta] = []
        for rid in all_ids:
            a = pre_map.get(rid)
            b = post_map.get(rid)
            if a is None and b is not None:
                deltas.append(
                    RegionDelta(
                        region_id=rid,
                        status="added",
                        hash_changed=True,
                        text_changed=bool(b.ax_text),
                        state_changed=bool(b.ax_state),
                        text_diff=[f"+{b.ax_text}"] if b.ax_text else [],
                    )
                )
            elif a is not None and b is None:
                deltas.append(
                    RegionDelta(
                        region_id=rid,
                        status="removed",
                        hash_changed=True,
                        text_changed=bool(a.ax_text),
                        state_changed=bool(a.ax_state),
                        text_diff=[f"-{a.ax_text}"] if a.ax_text else [],
                    )
                )
            elif a is not None and b is not None:
                h_chg = a.pixel_hash != b.pixel_hash
                t_chg = a.ax_text != b.ax_text
                s_chg = a.ax_state != b.ax_state
                diff_lines = list(
                    unified_diff(
                        a.ax_text.splitlines(),
                        b.ax_text.splitlines(),
                        fromfile="pre",
                        tofile="post",
                        lineterm="",
                    )
                )
                status = "changed" if (h_chg or t_chg or s_chg) else "unchanged"
                deltas.append(
                    RegionDelta(
                        region_id=rid,
                        status=status,
                        hash_changed=h_chg,
                        text_changed=t_chg,
                        state_changed=s_chg,
                        text_diff=diff_lines,
                    )
                )
        return deltas

    def _eval_assertion(
        self,
        assertion: StateAssertion,
        pre_map: Dict[str, RegionSnapshot],
        post_map: Dict[str, RegionSnapshot],
    ) -> AssertionOutcome:
        rid = assertion.target_region
        pre_reg = pre_map.get(rid)
        post_reg = post_map.get(rid)

        if assertion.kind == AssertionKind.NODE_APPEARED:
            passed = pre_reg is None and post_reg is not None
            return AssertionOutcome(assertion, passed, post_reg is not None, "appeared" if passed else "did_not_appear")

        if assertion.kind == AssertionKind.NODE_DISAPPEARED:
            passed = pre_reg is not None and post_reg is None
            return AssertionOutcome(assertion, passed, post_reg is None, "disappeared" if passed else "still_present")

        if post_reg is None:
            return AssertionOutcome(assertion, False, None, "target_region_missing_in_post")

        if assertion.kind == AssertionKind.TEXT_CONTAINS:
            needle = str(assertion.expected_value or "")
            passed = needle in post_reg.ax_text
            return AssertionOutcome(assertion, passed, post_reg.ax_text, "matched" if passed else "substring_missing")

        if assertion.kind == AssertionKind.TEXT_CHANGED:
            prev_text = pre_reg.ax_text if pre_reg else ""
            passed = prev_text != post_reg.ax_text
            return AssertionOutcome(assertion, passed, post_reg.ax_text, "text_delta" if passed else "text_identical")

        if assertion.kind == AssertionKind.REGION_CHANGED:
            prev_hash = pre_reg.pixel_hash if pre_reg else None
            passed = prev_hash != post_reg.pixel_hash
            return AssertionOutcome(assertion, passed, post_reg.pixel_hash, "hash_delta" if passed else "hash_identical")

        if assertion.kind == AssertionKind.REGION_UNCHANGED:
            prev_hash = pre_reg.pixel_hash if pre_reg else None
            passed = prev_hash == post_reg.pixel_hash
            return AssertionOutcome(assertion, passed, post_reg.pixel_hash, "stable" if passed else "unexpected_mutation")

        if assertion.kind == AssertionKind.STATE_EQUALS:
            val = post_reg.ax_state.get(assertion.state_key or "")
            passed = val == assertion.expected_value
            return AssertionOutcome(assertion, passed, val, "state_matched" if passed else "state_mismatch")

        raise VerificationError(f"Unsupported assertion kind: {assertion.kind}")

    def verify(
        self,
        pre: ScreenFrame,
        post: ScreenFrame,
        assertions: Sequence[StateAssertion],
    ) -> VerificationResult:
        """Compare pre/post frames and evaluate weighted state assertions."""
        if post.timestamp_ms < pre.timestamp_ms:
            raise VerificationError("post frame timestamp_ms cannot precede pre frame")
        deltas = self.compute_deltas(pre, post)
        changed = [d.region_id for d in deltas if d.status != "unchanged"]
        any_visual = any(d.hash_changed for d in deltas)

        pre_map = pre.region_map()
        post_map = post.region_map()
        outcomes = [self._eval_assertion(a, pre_map, post_map) for a in assertions]

        if not outcomes:
            reward = 1.0 if changed else 0.0
            verified = bool(changed)
        else:
            total_w = sum(o.assertion.weight for o in outcomes)
            passed_w = sum(o.assertion.weight for o in outcomes if o.passed)
            reward = passed_w / total_w if total_w > 0 else 0.0
            verified = all(o.passed for o in outcomes)

        return VerificationResult(
            verified=verified,
            reward_score=round(reward, 4),
            any_visual_change=any_visual,
            changed_regions=changed,
            deltas=deltas,
            outcomes=outcomes,
            latency_ms=post.timestamp_ms - pre.timestamp_ms,
        )
