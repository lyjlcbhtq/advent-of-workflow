"""District manifest rules. All values come from a roster or a child's return."""


def read_roster(source):
    district = source["district"]
    households = source["households"]
    if not isinstance(district, str) or not district.strip():
        raise ValueError("Every district needs a name")
    if type(households) is not int or households < 0:
        raise ValueError("Households must be a nonnegative integer")
    return {"district": district, "households": households}


def allocate(roster):
    return {**roster, "sleighLoads": (roster["households"] + 49) // 50}


def seal(allocation):
    return {**allocation, "manifestId": "MAN-" + allocation["district"]}


def assemble_plan(plan_id, manifests):
    return {
        "planId": plan_id,
        "districts": manifests,
        "totalHouseholds": sum(item["households"] for item in manifests),
        "totalSleighLoads": sum(item["sleighLoads"] for item in manifests),
    }
