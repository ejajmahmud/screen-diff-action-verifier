"""CLI for Screen Diff Action Verifier."""
import argparse
import json
from typing import List, Optional
from .core import AssertionKind, RegionSnapshot, ScreenDiffVerifier, ScreenFrame, StateAssertion


def _demo_frames():
    pre = ScreenFrame(
        frame_id="pre-click",
        timestamp_ms=1000,
        regions=[
            RegionSnapshot("nav", (0, 0, 1280, 60), "hash-nav-1", "Dashboard"),
            RegionSnapshot("form-status", (400, 300, 320, 40), "hash-idle", "Pending", {"submitted": False}),
        ],
    )
    post = ScreenFrame(
        frame_id="post-click",
        timestamp_ms=1180,
        regions=[
            RegionSnapshot("nav", (0, 0, 1280, 60), "hash-nav-1", "Dashboard"),
            RegionSnapshot("form-status", (400, 300, 320, 40), "hash-ok", "Submitted Successfully", {"submitted": True}),
            RegionSnapshot("toast", (900, 40, 280, 50), "hash-toast", "Saved!"),
        ],
    )
    assertions = [
        StateAssertion(AssertionKind.REGION_UNCHANGED, "nav"),
        StateAssertion(AssertionKind.TEXT_CONTAINS, "form-status", "Submitted"),
        StateAssertion(AssertionKind.STATE_EQUALS, "form-status", True, state_key="submitted"),
        StateAssertion(AssertionKind.NODE_APPEARED, "toast"),
    ]
    return pre, post, assertions


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify pre/post GUI screen transitions for RLVR loops")
    parser.add_argument("--input", help="Optional JSON file with pre, post, and assertions")
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        pre = ScreenFrame(
            frame_id=data["pre"]["frame_id"],
            timestamp_ms=data["pre"]["timestamp_ms"],
            regions=[RegionSnapshot(**r) for r in data["pre"]["regions"]],
        )
        post = ScreenFrame(
            frame_id=data["post"]["frame_id"],
            timestamp_ms=data["post"]["timestamp_ms"],
            regions=[RegionSnapshot(**r) for r in data["post"]["regions"]],
        )
        assertions = [
            StateAssertion(
                kind=AssertionKind(a["kind"]),
                target_region=a["target_region"],
                expected_value=a.get("expected_value"),
                state_key=a.get("state_key"),
                weight=a.get("weight", 1.0),
            )
            for a in data.get("assertions", [])
        ]
    else:
        pre, post, assertions = _demo_frames()

    result = ScreenDiffVerifier().verify(pre, post, assertions)
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
