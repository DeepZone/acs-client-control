import unittest
from unittest.mock import patch

import app as application


USP_ROOT = "InternetGatewayDevice.ManagementServer.X_AVM-DE_USPController"


class UspPermissionTest(unittest.TestCase):
    def setUp(self):
        self.client = application.app.test_client()

    def authenticate(self, role):
        with self.client.session_transaction() as session:
            session.update(authenticated=True, role=role, user="tester", csrf="csrf-test")

    def post(self, payload):
        return self.client.post("/api/device/action", headers={"X-CSRF-Token": "csrf-test"}, json={
            "deviceId": "test-device", **payload,
        })

    def test_operator_cannot_change_usp_controller(self):
        self.authenticate("operator")
        response = self.post({
            "action": "set",
            "parameterValues": [[USP_ROOT + ".1.Enable", True, "xsd:boolean"]],
        })
        self.assertEqual(response.status_code, 403)

    def test_operator_cannot_add_usp_controller(self):
        self.authenticate("operator")
        response = self.post({
            "action": "addObject", "objectName": USP_ROOT + ".",
            "parameterValues": [["Enable", True, "xsd:boolean"]],
        })
        self.assertEqual(response.status_code, 403)

    def test_admin_can_submit_usp_controller_task(self):
        self.authenticate("admin")
        with patch.object(application, "nbi", return_value=({"_id": "usp-task"}, 202)) as nbi:
            response = self.post({
                "action": "set",
                "parameterValues": [[USP_ROOT + ".1.Enable", True, "xsd:boolean"]],
            })
        self.assertEqual(response.status_code, 202)
        self.assertEqual(nbi.call_args.kwargs["body"]["name"], "setParameterValues")


if __name__ == "__main__":
    unittest.main()
