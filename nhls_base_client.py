import json
import logging
import requests
from typing import Dict, Any, Union

logger = logging.getLogger("nhls_vula_migration")

class NHLSBaseClient:
    """
    Base low-level HTTP client wrapper tailored for InterSystems Caché/IRIS Server Pages (CSP).
    Handles stateful sessions, error intercepting, and raw multipart form compilation.
    """
    def __init__(self, base_url: str = "https://trakcarelabwebview.nhls.ac.za"):
        self.base_url = base_url.rstrip('/')
        self.router_url = f"{self.base_url}/trakcarelab/csp/system.Router.cls"
        
        # Using requests.Session ensures CSPSESSIONID cookies are pinned across requests
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Origin': self.base_url,
            'Referer': f"{self.base_url}/"
        })

    def _compile_strict_multipart(self, data_dict: Dict[str, Any]) -> Dict[str, tuple]:
        """
        Translates a dictionary into a strict multipart/form-data structure.
        Crucially sets the filename component to None to avoid triggering 
        {"sessionExpired": true} on the TrakCare router.
        """
        multipart_data = {}
        for key, value in data_dict.items():
            # If value is a boolean or int, cast it safely to string representation
            if isinstance(value, bool):
                str_val = str(value).lower()
            else:
                str_val = str(value)
            
            # Format: (filename, content) -> Setting filename to None is intentional
            multipart_data[key] = (None, str_val)
        return multipart_data

    def _process_response(self, response: requests.Response) -> Dict[str, Any]:
        """
        Intercepts and parses responses. Translates structural Caché app 
        errors and expiration states directly into operational Python exceptions.
        """
        if response.status_code != 200:
            raise RuntimeError(f"Unexpected HTTP status code: {response.status_code}")

        try:
            payload = response.json()
        except json.JSONDecodeError:
            raise ValueError(f"Server returned a non-JSON response body. Raw snippet: {response.text[:200]}")

        # Explicitly catch brittle structural validation rejections
        if payload.get("sessionExpired") is True:
            raise ConnectionAbortedError(
                "TrakCare session has expired, or the multipart body was rejected due to strict structural parameters."
            )

        # Check for application level warning/error matrices inside CSP JSON
        if "messages" in payload and isinstance(payload["messages"], list):
            for message in payload["messages"]:
                if message.get("messageType") == "E":  # 'E' denotes an explicit Error state
                    error_text = message.get("messageText", "Unknown backend error processing action.")
                    field = message.get("messageField", "GENERAL")
                    raise PermissionError(f"NHLS TrakCare App Error [{field}]: {error_text}")

        return payload

    def execute_router_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Dispatches an authenticated or unauthenticated transaction directly to the system router.
        """
        strict_payload = self._compile_strict_multipart(params)
        
        try:
            # We use 'files' instead of 'data' to gain absolute control over the multipart assembly loop
            response = self.session.post(self.router_url, files=strict_payload)
            # FIXED: Explicitly maps to _process_response here
            return self._process_response(response)
        except requests.RequestException as e:
            logger.error(f"Network transport level anomaly communicating with TrakCare Router: {str(e)}")
            raise

    def initialize_session_context(self) -> str:
        """
        Triggers an initial GET request to seed the cookie jar on the server.
        Required because TrakCare tracks initial unauthenticated session parameters.
        """
        init_url = f"{self.base_url}/trakcarelab/csp/system.Home.cls"
        try:
            response = self.session.get(init_url, timeout=10)
            response.raise_for_status()
            return "Session Context Successfully Established"
        except requests.RequestException as e:
            raise ConnectionError(f"Failed to prime session context at target system entry point: {str(e)}")

    def close(self):
        """Clean resource destruction."""
        self.session.close()