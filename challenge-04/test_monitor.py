import unittest
from monitor import sample,advance
def state(cycle=1,budget=6,alerts=None):
    return {"reindeer":"Comet","cycle":cycle,"cycleBudget":budget,"alerts":alerts or []}
class TelemetryTests(unittest.TestCase):
    def test_all_generations(self):
        st=state()
        for n in range(1,5):
            finished,st=advance(st,sample(st))
            self.assertEqual(finished,n==4)
        self.assertEqual((st["cyclesRun"],st["alertCount"],st["status"]),(4,2,"flight-ready"))
        self.assertEqual(st["alerts"],[{"cycle":2,"metric":"heartRate","value":91},{"cycle":3,"metric":"harnessTension","value":455}])
    def test_budget(self):
        done,out=advance(state(2,2),sample(state(2)))
        self.assertTrue(done); self.assertEqual(out["status"],"budget-exhausted")
    def test_ready_before_budget(self):
        _,out=advance(state(4,4),sample(state(4))); self.assertEqual(out["status"],"flight-ready")
    def test_threshold_equality_and_immutability(self):
        st=state(); _,nxt=advance(st,{"heartRate":85,"harnessTension":400,"flightReady":False})
        self.assertEqual(nxt["alerts"],[]); self.assertEqual(st["cycle"],1)
    def test_unknown(self):
        with self.assertRaises(ValueError): sample(state(0))
    def test_two_alerts_at_once(self):
        _,out=advance(state(),{"heartRate":86,"harnessTension":401,"flightReady":False})
        self.assertEqual([a["metric"] for a in out["alerts"]],["heartRate","harnessTension"])
