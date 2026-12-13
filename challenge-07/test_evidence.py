"""Check two independently captured dashboard histories against the task contract."""
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).with_name("evidence")
ORDER = [
    "reserve-stock", "reserve-wrapping-line", "reserve-sleigh-bay",
    "assign-pilot", "assign-pilot", "assign-pilot",
    "release-sleigh-bay", "release-wrapping-line", "release-stock",
]
EVENTS = (
    ["ExecutionStarted"]
    + ["TaskScheduled", "TaskCompleted"] * 3
    + ["TaskScheduled", "TaskFailed", "TimerCreated", "TimerFired"] * 2
    + ["TaskScheduled", "TaskFailed"]
    + ["TaskScheduled", "TaskCompleted"] * 3
    + ["ExecutionCompleted"]
)


class EvidenceTests(unittest.TestCase):
    def test_two_dashboard_exports(self):
        local = (HERE / "event-history.txt").read_text(encoding="utf-8").splitlines()
        cloud = (HERE / "cloud-timeline.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual([local[i+1] for i, s in enumerate(local) if s == "TaskScheduled"], ORDER)
        self.assertEqual([cloud[i-1] for i, s in enumerate(cloud) if s == "TaskScheduled"], ORDER)
        self.assertEqual([s for s in local if s in EVENTS], EVENTS)
        # Cloud history renders a timer's name and event type on successive lines.
        self.assertEqual(
            [s for i, s in enumerate(cloud) if s in EVENTS and s != cloud[i-1]], EVENTS
        )
        self.assertEqual(
            [int(s) for s in re.findall(r"Event ID:\s+(\d+)", "\n".join(cloud))],
            list(range(1, 12)),
        )

    def test_business_state(self):
        for name in ("workflow-output.json", "cloud-output.json"):
            with self.subTest(name=name):
                result = json.loads((HERE / name).read_text(encoding="utf-8"))
                self.assertEqual(result["bookingId"], "BK-12")
                self.assertEqual(result["status"], "compensated")
                self.assertEqual(result["failedStep"], ORDER[3])
                self.assertEqual(result["completedSteps"], ORDER[:3])
                self.assertEqual(result["compensations"], ORDER[6:])
                self.assertEqual(result["compensationsRun"], len(ORDER[6:]))
