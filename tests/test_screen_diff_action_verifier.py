import contextlib
import io
import json
import unittest
from screen_diff_action_verifier import (
    AssertionKind,
    RegionSnapshot,
    ScreenDiffVerifier,
    ScreenFrame,
    StateAssertion,
    VerificationError,
)
from screen_diff_action_verifier.cli import main


class TestScreenDiffActionVerifier(unittest.TestCase):
    def test_full_transition_verification_passes(self):
        pre = ScreenFrame("f0", 100, [RegionSnapshot("btn", (0, 0, 100, 40), "h1", "Submit", {"done": False})])
        post = ScreenFrame(
            "f1",
            220,
            [
                RegionSnapshot("btn", (0, 0, 100, 40), "h2", "Done", {"done": True}),
                RegionSnapshot("badge", (10, 10, 20, 20), "h3", "1"),
            ],
        )
        res = ScreenDiffVerifier().verify(
            pre,
            post,
            [
                StateAssertion(AssertionKind.REGION_CHANGED, "btn"),
                StateAssertion(AssertionKind.TEXT_CHANGED, "btn"),
                StateAssertion(AssertionKind.STATE_EQUALS, "btn", True, state_key="done"),
                StateAssertion(AssertionKind.NODE_APPEARED, "badge"),
            ],
        )
        self.assertTrue(res.verified)
        self.assertEqual(res.reward_score, 1.0)
        self.assertEqual(res.latency_ms, 120)

    def test_weighted_partial_reward_on_failed_assertion(self):
        pre = ScreenFrame("f0", 0, [RegionSnapshot("a", (0, 0, 10, 10), "h1", "Old")])
        post = ScreenFrame("f1", 50, [RegionSnapshot("a", (0, 0, 10, 10), "h2", "New")])
        res = ScreenDiffVerifier().verify(
            pre,
            post,
            [
                StateAssertion(AssertionKind.REGION_CHANGED, "a", weight=3.0),
                StateAssertion(AssertionKind.TEXT_CONTAINS, "a", "Missing", weight=1.0),
            ],
        )
        self.assertFalse(res.verified)
        self.assertEqual(res.reward_score, 0.75)

    def test_noop_frame_fails_without_assertions(self):
        r = RegionSnapshot.from_raw_bytes("canvas", (0, 0, 100, 100), b"pixel-data", "Ready")
        pre = ScreenFrame("f0", 10, [r])
        post = ScreenFrame("f1", 20, [r])
        res = ScreenDiffVerifier().verify(pre, post, [])
        self.assertFalse(res.verified)
        self.assertEqual(res.reward_score, 0.0)
        self.assertFalse(res.any_visual_change)

    def test_node_disappeared_and_region_unchanged(self):
        pre = ScreenFrame(
            "f0",
            10,
            [
                RegionSnapshot("hdr", (0, 0, 100, 20), "hdr1", "App"),
                RegionSnapshot("spinner", (50, 50, 20, 20), "sp1", "Loading"),
            ],
        )
        post = ScreenFrame("f1", 60, [RegionSnapshot("hdr", (0, 0, 100, 20), "hdr1", "App")])
        res = ScreenDiffVerifier().verify(
            pre,
            post,
            [
                StateAssertion(AssertionKind.REGION_UNCHANGED, "hdr"),
                StateAssertion(AssertionKind.NODE_DISAPPEARED, "spinner"),
            ],
        )
        self.assertTrue(res.verified)

    def test_validation_errors(self):
        with self.assertRaises(VerificationError):
            ScreenFrame("dup", 0, [RegionSnapshot("x", (0, 0, 1, 1), "a"), RegionSnapshot("x", (0, 0, 1, 1), "b")])
        with self.assertRaises(VerificationError):
            StateAssertion(AssertionKind.STATE_EQUALS, "x", True)
        with self.assertRaises(VerificationError):
            ScreenDiffVerifier().verify(ScreenFrame("a", 200, []), ScreenFrame("b", 100, []), [])

    def test_cli_demo_mode(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["verified"])
        self.assertEqual(out["reward_score"], 1.0)
