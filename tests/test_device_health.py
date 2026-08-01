import unittest
from datetime import datetime, timezone

import app


def leaf(value):
    return {"_value": value}


def device(access, statuses):
    return {
        "_lastInform": datetime.now(timezone.utc).isoformat(),
        "InternetGatewayDevice": {"WANDevice": {"1": {"WANCommonInterfaceConfig": {
            "WANAccessType": leaf(access), "PhysicalLinkStatus": leaf("Up")
        }}}},
        "VirtualParameters": {name: leaf(value) for name, value in statuses.items()},
    }


class DeviceHealthTest(unittest.TestCase):
    def test_dsl_ignores_stale_critical_fiber_values(self):
        subject = device("DSL", {
            "DslLinkStatus": "Online", "DslSignalStatus": "Gut",
            "DslStabilityStatus": "Gut", "DslCapacityStatus": "Gut",
            "FiberRxStatus": "Kritisch", "FiberTxStatus": "Kritisch",
        })
        self.assertEqual(app.device_health(subject), "Gut")

    def test_dsl_critical_value_still_marks_device_critical(self):
        subject = device("DSL", {"DslLinkStatus": "Online", "DslSignalStatus": "Kritisch"})
        self.assertEqual(app.device_health(subject), "Kritisch")


if __name__ == "__main__":
    unittest.main()
