import os
import tempfile
import unittest
from unittest.mock import patch


TEST_DATA = tempfile.mkdtemp(prefix="acs-control-test-")
os.environ.setdefault("SESSION_SECRET", "test-session-secret")
os.environ.setdefault("ACS_NBI_URL", "http://genieacs.test:7557")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
os.environ.setdefault("USER_DB_PATH", os.path.join(TEST_DATA, "users.db"))
os.environ.setdefault("ENABLE_TRAFFIC_SAMPLER", "false")

import app as application


DEVICE_ID = "test-device"
ACCESS_PATH = "InternetGatewayDevice.WANDevice.1.WANCommonInterfaceConfig.X_AVM-DE_InternetConnectionLinkType"


def device_payload():
    return [{
        "InternetGatewayDevice": {
            "WANDevice": {
                "1": {
                    "WANCommonInterfaceConfig": {
                        "X_AVM-DE_InternetConnectionLinkType": {
                            "_value": "RBE", "_writable": True,
                        },
                    },
                    "WANConnectionDevice": {
                        "1": {
                            "WANPPPConnection": {
                                "1": {
                                    "Username": {"_value": "", "_writable": True},
                                    "Password": {"_value": "", "_writable": True},
                                },
                            },
                        },
                    },
                },
            },
        },
    }]


class AccessModeSequenceTest(unittest.TestCase):
    def setUp(self):
        self.client = application.app.test_client()
        with self.client.session_transaction() as session:
            session.update(authenticated=True, role="admin", user="tester", csrf="csrf-test")

    def request(self):
        return self.client.post(
            "/api/device/access-mode",
            headers={"X-CSRF-Token": "csrf-test"},
            json={
                "deviceId": DEVICE_ID,
                "path": ACCESS_PATH,
                "mode": "PPPoE",
                "username": "ppp-user",
                "password": "ppp-password",
                "confirmed": True,
            },
        )

    def test_credentials_complete_before_switch_task_is_created(self):
        calls = []

        def fake_nbi(method, path, params=None, body=None, **kwargs):
            calls.append((method, path, body))
            if method == "GET" and path == "/devices":
                return device_payload(), 200
            if method == "POST" and path.endswith("/tasks"):
                task_id = "credentials-task" if len([call for call in calls if call[0] == "POST"]) == 1 else "switch-task"
                return {"_id": task_id}, 202
            if method == "GET" and path == "/faults":
                return [], 200
            if method == "GET" and path == "/tasks":
                return [], 200
            raise AssertionError((method, path))

        with patch.object(application, "nbi", side_effect=fake_nbi):
            response = self.request()

        self.assertEqual(response.status_code, 202)
        posts = [call for call in calls if call[0] == "POST"]
        self.assertEqual([row[0].rsplit(".", 1)[-1] for row in posts[0][2]["parameterValues"]], ["Username", "Password"])
        self.assertEqual(posts[1][2]["parameterValues"], [[ACCESS_PATH, "PPPoE", "xsd:string"]])
        self.assertLess(calls.index(posts[0]), next(index for index, call in enumerate(calls) if call[0] == "GET" and call[1] == "/tasks"))
        self.assertLess(next(index for index, call in enumerate(calls) if call[0] == "GET" and call[1] == "/tasks"), calls.index(posts[1]))

    def test_switch_is_not_created_when_credentials_fail(self):
        posts = []

        def fake_nbi(method, path, params=None, body=None, **kwargs):
            if method == "GET" and path == "/devices":
                return device_payload(), 200
            if method == "POST" and path.endswith("/tasks"):
                posts.append(body)
                return {"_id": "credentials-task"}, 202
            if method == "GET" and path == "/faults":
                return [{"detail": {"message": "Invalid parameter value"}}], 200
            raise AssertionError((method, path))

        with patch.object(application, "nbi", side_effect=fake_nbi):
            response = self.request()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(posts), 1)
        self.assertNotIn(ACCESS_PATH, [row[0] for row in posts[0]["parameterValues"]])


if __name__ == "__main__":
    unittest.main()
