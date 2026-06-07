import logging
import time
from typing import Dict, Any, List

logger = logging.getLogger("nhls_vula_migration.mock")

class NHLSMockClient:
    """
    A drop-in simulation engine for the NHLS TrakCare interface.
    Emulates the network behavior and processing logic of the live system.
    """
    def __init__(self, base_url: str = "mock://trakcarelabwebview.nhls.ac.za"):
        self.base_url = base_url
        self.authenticated = False

    def initialize_session_context(self) -> str:
        logger.info("[MOCK] Initializing unauthenticated tracking context...")
        return "Mock Session Initialized"

    def authenticate_form(self, payload: Dict[str, str]) -> bool:
        """Simulates standard URL-encoded form validation logic."""
        username = payload.get("Username", "")
        password = payload.get("PASSWORD", "")
        
        # Block default placeholder configurations
        if not username or username == "your_nhls_username":
            logger.warning(f"[MOCK] Form login blocked: invalid or default username assignment '{username}'.")
            return False
            
        logger.info(f"[MOCK] Validating credentials on simulation thread for user: {username}")
        self.authenticated = True
        return True

    def execute_router_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulates the InterSystems router component routing matrix.

        Mirrors the REAL NHLSBaseClient contract so it is a faithful test double:
          - The SSUser.Logon transaction is the login. Valid (non-placeholder)
            credentials establish the session; otherwise we raise PermissionError,
            exactly as the base client does when the server returns a
            messageType "E" ("You are not authorised to run this function.").
          - Any other call on an unauthenticated session raises ConnectionAbortedError
            (the {"sessionExpired": true} path) rather than returning the marker, so
            callers cannot mistake a dead session for success.
        """
        tcomponent = payload.get("TCOMPONENT", "")
        is_logon = tcomponent == "SSUser.Logon" or payload.get("TEVENT") == "Logon"

        # Route 0: Logon transaction (SSUser.Logon) -------------------------------
        if is_logon:
            username = payload.get("USERNAME", "") or payload.get("Username", "")
            password = payload.get("PASSWORD", "") or payload.get("Password", "")
            if not username or username == "your_nhls_username" or not password:
                logger.warning("[MOCK] SSUser.Logon rejected: missing or placeholder credentials ('%s').", username)
                raise PermissionError(
                    "NHLS TrakCare App Error [PASSWORD]: You are not authorised to run this function."
                )
            self.authenticated = True
            logger.info("[MOCK] SSUser.Logon accepted; authenticated session established for user: %s", username)
            return {"status": "success", "messages": []}

        # Every other transaction requires an authenticated session.
        if not self.authenticated:
            raise ConnectionAbortedError(
                "TrakCare session has expired, or the multipart body was rejected due to strict structural parameters."
            )

        component = payload.get("WEBSCRIPT", payload.get("COMPONENT", ""))
        method = payload.get("METHOD", "")

        # Introduce a realistic latency loop (~250ms) to mirror internet routing
        time.sleep(0.25)

        # Route 1: Patient Search Component Logic
        if component == "web.DEBDebtor.FindList" and method == "FindList":
            surname_query = payload.get("p1", "").upper()
            return {
                "status": "success",
                "dataset": [
                    {
                        "PatientID": "ZOW-99281-01",
                        "Surname": surname_query if surname_query else "SMITH",
                        "FirstName": "John",
                        "DOB": "1984-11-14",
                        "Gender": "M",
                        "MRN": "MRN-7738102"
                    },
                    {
                        "PatientID": "ZOW-44102-09",
                        "Surname": "MOKOENA",
                        "FirstName": "Thabo",
                        "DOB": "1991-03-22",
                        "Gender": "M",
                        "MRN": "MRN-8829103"
                    }
                ]
            }

        # Route 2: Lab Results / Barcode Tracking View
        if component == "web.DEBItem.FindList":
            barcode = payload.get("Barcode", "UNKNOWN")
            return {
                "status": "success",
                "metadata": {
                    "Barcode": barcode,
                    "EpisodeNumber": "EP-2026-9910",
                    "ReceivingLab": "Gauteng Central Lab",
                    "TestStatus": "Authorized",
                    "CollectedDate": "2026-06-05 08:30:00",
                    "Panels": ["Full Blood Count", "Urea & Electrolytes"]
                }
            }

        return {"error": "Unknown backend component target or action map."}

    def close(self):
        logger.info("[MOCK] Closing simulation transport loop hooks.")
        self.authenticated = False