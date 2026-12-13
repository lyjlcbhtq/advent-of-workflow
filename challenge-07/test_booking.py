"""Exercise the scheduling decisions. Actual SDK retries are checked in the run history."""
from datetime import timedelta
import json
from pathlib import Path
import unittest

from app import ACTIVITIES, book_sleigh, TaskFailedError, RetryPolicy

BOOKING = json.loads(Path(__file__).with_name("input.json").read_text())
RESERVE = ["reserve-stock", "reserve-wrapping-line", "reserve-sleigh-bay", "assign-pilot"]
RELEASE = ["release-stock", "release-wrapping-line", "release-sleigh-bay"]


class Exhausted(TaskFailedError):
    """Terminal task error injected at the generator boundary."""
    def __init__(self):
        Exception.__init__(self, "no attempts left")


class Schedule:
    def call_activity(self, activity, *, input, retry_policy=None):
        return activity, input, retry_policy


class BookingTests(unittest.TestCase):
    def drive(self, failed_index=None, fail_release=False):
        booking = dict(BOOKING, pilotAvailable=failed_index != 3)
        process = book_sleigh(Schedule(), booking)
        receipts = []
        step = next(process)
        try:
            for i, expected in enumerate(RESERVE):
                name, payload, policy = step
                self.assertEqual((name, payload), (expected, booking))
                self.assertIsInstance(policy, RetryPolicy)
                self.assertEqual(policy.obj.max_number_of_attempts, 3)
                self.assertEqual(policy.obj.first_retry_interval, timedelta(seconds=1))
                if i == failed_index:
                    step = process.throw(Exhausted())
                    break
                receipt = ACTIVITIES[name](None, payload)
                receipts.append(receipt)
                step = process.send(receipt)

            for i in reversed(range(len(receipts))):
                name, payload, policy = step
                self.assertEqual((name, payload, policy), (RELEASE[i], receipts[i], None))
                if fail_release:
                    process.throw(Exhausted())
                result = ACTIVITIES[name](None, payload)
                self.assertEqual(result["bookingId"], BOOKING["bookingId"])
                step = process.send(result)
        except StopIteration as done:
            return done.value
        self.fail(f"Unexpected next activity: {step}")

    def test_sample(self):
        self.assertEqual(self.drive(3), {
            "bookingId": "BK-12",
            "status": "compensated",
            "failedStep": "assign-pilot",
            "completedSteps": [
                "reserve-stock",
                "reserve-wrapping-line",
                "reserve-sleigh-bay"
            ],
            "compensations": [
                "release-sleigh-bay",
                "release-wrapping-line",
                "release-stock"
            ],
            "compensationsRun": 3
        })

    def test_every_earlier_failure(self):
        for i in range(3):
            with self.subTest(failed=i):
                result = self.drive(i)
                self.assertEqual(result["status"], "compensated")
                self.assertEqual(result["failedStep"], RESERVE[i])
                self.assertEqual(result["completedSteps"], RESERVE[:i])
                self.assertEqual(result["compensations"], RELEASE[:i][::-1])
                self.assertEqual(result["compensationsRun"], i)

    def test_booked(self):
        result = self.drive()
        self.assertEqual(result["status"], "booked")
        self.assertIsNone(result["failedStep"])
        self.assertEqual(result["completedSteps"], RESERVE)
        self.assertEqual((result["compensations"], result["compensationsRun"]), ([], 0))

    def test_pilot_fails_every_time(self):
        for _ in range(4):
            with self.assertRaisesRegex(RuntimeError, "Rudolph"):
                ACTIVITIES["assign-pilot"](None, BOOKING)

    def test_incomplete_release_is_not_success(self):
        with self.assertRaises(Exhausted):
            self.drive(3, fail_release=True)

    def test_release_receipts(self):
        for i, resource in enumerate(["TRAIN", "WL-2", "BAY-4"]):
            receipt = ACTIVITIES[RESERVE[i]](None, BOOKING)
            result = ACTIVITIES[RELEASE[i]](None, receipt)
            self.assertEqual(result["released"], resource)
            if i == 0:
                self.assertEqual(result["quantity"], 40)
