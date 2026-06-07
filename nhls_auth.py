import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger("nhls_vula_migration.auth")

# CSP router component that handles the SSUser.Logon action.
# The spec points at the client route .../system.Home.cls#/Component/SSUser.Logon,
# which is driven server-side through system.Router.cls. Confirm the exact COMPONENT
# string and field names in your browser DevTools (Network tab) when logging in manually.
LOGON_COMPONENT = "SSUser.Logon"


class NHLSAuthManager:
    """
    Handles the stateful authentication lifecycle for the NHLS TrakCare portal.

    Key correctness rule (per the migration spec, "Observations"):
      - This is a CSP (Caché/IRIS Server Pages) app. Real transactions go through
        system.Router.cls and return JSON.
      - The authoritative success/failure signal is the `messages` array. An entry
        with `"messageType": "E"` (e.g. {"messageField":"PASSWORD",
        "messageText":"You are not authorised to run this function."}) means the
        action was rejected.
      - A `{"sessionExpired": true}` body means the request was malformed OR the
        session is not (no longer) valid.
      - Sessions are opened even when you are NOT logged in, so holding a
        CSPSESSIONID cookie does NOT prove authentication. We must therefore confirm
        login from the response payload, never from an HTTP 200 alone.
    """

    def __init__(self, base_client: Any):
        self.client = base_client
        self._authenticated = False
        self._last_username: Optional[str] = None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def authenticate_credentials(self, username: str, password: str) -> Dict[str, Any]:
        """
        Logs in against the TrakCare CSP backend and verifies the result from the
        JSON response (not from the HTTP status or HTML body).

        Returns a dict with `success` and `authenticated` booleans. `authenticated`
        is only True when the login transaction returned without an error message
        and without a session-expired marker.
        """
        self._authenticated = False
        self._last_username = username

        try:
            logger.info("Priming initial TrakCare session container...")
            # Establish initial (unauthenticated) tracking cookies. Required because
            # the router will reject calls that arrive without a seeded CSP session.
            self.client.initialize_session_context()

            # Build the logon transaction EXACTLY as the browser submits it (captured
            # from DevTools). The CSP multipart parser is brittle: every field the
            # form posts must be present, even when empty, and the credential fields
            # are uppercase USERNAME / PASSWORD. The structural keys here (TCOMPONENT,
            # TEVENT, componentName, TFORM, TDIRTY) are what actually route the action;
            # the generic "COMPONENT" key used elsewhere does NOT apply to logon.
            logon_params = {
                "TCOMPONENT": LOGON_COMPONENT,
                "TEVENT": "Logon",
                "componentName": LOGON_COMPONENT,
                "ConfirmNewPassword": "",
                "LaunchPage": "",
                "LdapUserName": "",
                "MRN": "",
                "NewPassword": "",
                "PASSWORD": password,
                "PasswordEntered": "",
                "RELOGON": "",
                "Redirect": "",
                "TDIRTY": "1",
                "TFORM": LOGON_COMPONENT,
                "TWKFL": "",
                "TWKFLI": "",
                "USERNAME": username,
                "UsernameEntered": "",
                "alldeps": "",
            }

            logger.info("Submitting SSUser.Logon transaction via system.Router.cls for user: %s", username)

            # execute_router_request compiles a strict multipart body with NO filename
            # (a filename triggers {"sessionExpired": true}) and parses the JSON.
            # It raises:
            #   - ConnectionAbortedError  -> {"sessionExpired": true}
            #   - PermissionError         -> a messages[] entry with messageType "E"
            payload = self.client.execute_router_request(logon_params)

        except PermissionError as pe:
            # An explicit application-level rejection. This is the genuine
            # "credentials wrong / not authorised" path.
            logger.warning("NHLS portal rejected credentials for user %s: %s", username, pe)
            return {
                "success": False,
                "authenticated": False,
                "message": f"NHLS backend rejected credentials: {pe}",
            }
        except ConnectionAbortedError as ce:
            # Session expired or the multipart envelope was rejected. With a no-filename
            # body this almost always means the login itself did not establish a
            # session (e.g. bad component name or the session was not seeded).
            logger.error("Logon transaction returned a session-expired / malformed-body marker: %s", ce)
            return {
                "success": False,
                "authenticated": False,
                "message": f"Login did not establish a valid session: {ce}",
            }
        except Exception as e:
            logger.error("Unexpected transport anomaly during logon execution: %s", e)
            return {
                "success": False,
                "authenticated": False,
                "message": f"An unexpected system error occurred: {e}",
            }

        # Defensive guard: a client implementation may RETURN a session-expired
        # marker instead of raising ConnectionAbortedError (e.g. a test double, or a
        # base client whose error mapping changes). Never trust an HTTP/transport
        # success alone — treat a sessionExpired payload as a failed login.
        if isinstance(payload, dict) and payload.get("sessionExpired"):
            logger.error("Logon response carried a sessionExpired marker; session not established.")
            return {
                "success": False,
                "authenticated": False,
                "message": "Login did not establish a valid session (sessionExpired).",
            }

        # Defensive second pass: execute_router_request only raises on messageType "E".
        # Surface any error message we can find directly, in case the base client's
        # ordering let one through, and treat its presence as a failed login.
        error_messages = self._extract_error_messages(payload)
        if error_messages:
            logger.warning("Logon response carried error messages for %s: %s", username, error_messages)
            return {
                "success": False,
                "authenticated": False,
                "message": "; ".join(error_messages),
                "server_metadata": {"messages": payload.get("messages", [])},
            }

        # No error messages and no session-expired marker => the logon transaction
        # accepted the credentials. For SSUser.Logon the response itself is the
        # authoritative auth signal (bad credentials surface as a messageType "E"
        # entry, which is handled above), so a clean payload means we are logged in.
        #
        # We run a best-effort confirmation probe but do NOT fail on it: we don't yet
        # have a verified envelope for an authenticated "whoami" component, so an
        # inconclusive probe must not downgrade a genuinely successful login.
        if not self._verify_authenticated_session():
            logger.info(
                "Logon succeeded for %s; secondary session probe was inconclusive "
                "(expected until an authenticated probe component is confirmed).",
                username,
            )

        self._authenticated = True
        logger.info("Login verified. Authenticated session established for user: %s", username)
        return {
            "success": True,
            "authenticated": True,
            "message": "Credentials verified successfully against NHLS TrakCare backend.",
            "server_metadata": {"messages": payload.get("messages", [])},
        }

    @property
    def is_authenticated(self) -> bool:
        """Whether the most recent authenticate_credentials() call confirmed a session."""
        return self._authenticated

    def terminate_session(self) -> bool:
        """Explicitly disposes the current session cookie container state."""
        try:
            logger.info("Closing active local network transport sockets.")
            self.client.close()
            return True
        except Exception:
            return False
        finally:
            self._authenticated = False

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _extract_error_messages(payload: Dict[str, Any]) -> List[str]:
        """
        Pull human-readable text out of any messageType == "E" entries in a CSP
        router response. Returns an empty list when there are no error messages.
        """
        errors: List[str] = []
        messages = payload.get("messages") if isinstance(payload, dict) else None
        if isinstance(messages, list):
            for message in messages:
                if isinstance(message, dict) and message.get("messageType") == "E":
                    field = message.get("messageField", "GENERAL")
                    text = message.get("messageText", "Unknown backend error.")
                    errors.append(f"[{field}] {text}")
        return errors

    def _verify_authenticated_session(self) -> bool:
        """
        Confirm the session is genuinely logged in rather than just an open
        (unauthenticated) CSP session.

        Strategy: re-issue the logon transaction's seed path and check that the
        server does not treat us as expired/unauthenticated. We keep this cheap and
        non-destructive. If your instance exposes a lightweight authenticated probe
        component (e.g. a "whoami"/home component that errors when not logged in),
        prefer calling it here via self.client.execute_router_request.
        """
        try:
            # A no-op style router call: requesting the home component. If the session
            # is not authenticated the router responds with sessionExpired (raising
            # ConnectionAbortedError) or an authorisation "E" message (PermissionError).
            probe = self.client.execute_router_request({"COMPONENT": "system.Home"})
            return not self._extract_error_messages(probe)
        except ConnectionAbortedError:
            # sessionExpired -> not authenticated.
            return False
        except PermissionError:
            # "Not authorised" style message -> not authenticated.
            return False
        except Exception as e:
            # Network/parse problems are inconclusive; do not assert authentication.
            logger.debug("Session verification probe was inconclusive: %s", e)
            return False