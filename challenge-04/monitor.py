"""Telemetry readings and state transition rules for the fourth challenge."""
TELEMETRY = {"Comet": [(62,310,False),(91,320,False),(70,455,False),(66,300,True)]}
LIMITS = {"heartRate":85, "harnessTension":400}

def sample(request):
    name=request["reindeer"]
    cycle=request["cycle"]
    if name not in TELEMETRY or not 1 <= cycle <= len(TELEMETRY[name]):
        raise ValueError("No published reading for this reindeer and cycle")
    hr,tension,ready=TELEMETRY[name][cycle-1]
    return {"heartRate":hr, "harnessTension":tension, "flightReady":ready}

def advance(state, reading):
    cycle=state["cycle"]
    alerts=[*state["alerts"], *({"cycle":cycle,"metric":metric,"value":reading[metric]}
            for metric, limit in LIMITS.items() if reading[metric] > limit)]
    status="flight-ready" if reading["flightReady"] else "budget-exhausted" if cycle>=state["cycleBudget"] else None
    if status:
        return True, {"reindeer":state["reindeer"], "cyclesRun":cycle,"alertCount":len(alerts),"alerts":alerts,"status":status}
    return False, {**state,"cycle":cycle+1,"alerts":alerts}
