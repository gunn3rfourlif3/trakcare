import unittest
from unittest.mock import MagicMock, patch
import requests
from nhls_base_client import NHLSBaseClient

class TestNHLSClientLogic(unittest.TestCase):
    def setUp(self):
        self.client = NHLSBaseClient(base_url="https://mock-trakcare.nhls.ac.za")

    def test_strict_multipart_compilation_removes_filenames(self):
        """Ensures that tuples are formed as (None, value) so requests doesn't pass a filename."""
        test_data = {"COMPONENT": "web.Test", "Active": True, "Count": 5}
        compiled = self.client._compile_strict_multipart(test_data)
        
        self.assertEqual(compiled["COMPONENT"], (None, "web.Test"))
        self.assertEqual(compiled["Active"], (None, "true"))
        self.assertEqual(compiled["Count"], (None, "5"))

    def test_process_response_raises_on_session_expired_json(self):
        """Ensures brittle structural rejections trigger ConnectionAbortedError."""
        mock_response = MagicMock(spec=requests.Response)
        mock_response.status_code = 200
        mock_response.json.return_value = {"sessionExpired": True}
        
        with self.assertRaises(ConnectionAbortedError):
            self.client._process_response(mock_response)

    def test_process_response_intercepts_app_errors(self):
        """Ensures inner message structures with type 'E' raise PermissionErrors."""
        mock_response = MagicMock(spec=requests.Response)
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "messages": [
                {
                    "messageField": "PASSWORD",
                    "messageText": "You are not authorised to run this function.",
                    "messageType": "E"
                }
            ]
        }
        
        with self.assertRaises(PermissionError) as context:
            self.client._process_response(mock_response)
        self.assertIn("You are not authorised", str(context.exception))

    def tearDown(self):
        self.client.close()

if __name__ == "__main__":
    unittest.main()