import unittest
from unittest.mock import patch

try:
    import observer_candidate_bridge as observer
except ModuleNotFoundError:
    observer = None


@unittest.skipIf(observer is None, "observer production dependencies are remote-only")
class ObserverDispatchGuardTest(unittest.TestCase):
    def test_failed_frontend_refresh_cannot_consume_stale_candidate(self):
        with patch.object(
            observer,
            "bnb_strategy_family_artifact_candidate",
            side_effect=AssertionError("stale candidate reader must not run"),
        ):
            self.assertIsNone(
                observer.refreshed_strategy_family_artifact_candidate(
                    {"status": "failed", "returncode": 1}
                )
            )

    def test_successful_frontend_refresh_can_use_current_candidate(self):
        expected = {"candidate_id": "fresh"}
        with patch.object(
            observer,
            "bnb_strategy_family_artifact_candidate",
            return_value=expected,
        ):
            self.assertEqual(
                observer.refreshed_strategy_family_artifact_candidate(
                    {"status": "ok", "returncode": 0}
                ),
                expected,
            )


if __name__ == "__main__":
    unittest.main()
