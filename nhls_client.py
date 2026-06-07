import time
import logging
from typing import Dict, Any, List, Optional
from nhls_base_client import NHLSBaseClient
from nhls_auth import NHLSAuthManager
from nhls_search import NHLSSearchManager
from nhls_fetcher import NHLSDataFetcher

logger = logging.getLogger("nhls_vula_migration.orchestrator")

class VulaNHLSClient:
    """
    The primary unified facade interface for the Vula-NHLS API Migration.
    Orchestrates authentication, patient searches, detail fetching, and background polling.
    """
    def __init__(self, base_url: str = "https://trakcarelabwebview.nhls.ac.za"):
        self.base_url = base_url
        self.base_client = NHLSBaseClient(base_url=self.base_url)
        
        # Inject the low-level client across dedicated functional sub-managers
        self.auth = NHLSAuthManager(self.base_client)
        self.search_manager = NHLSSearchManager(self.base_client)
        self.fetcher = NHLSDataFetcher(self.base_client)

    def validate_vula_credentials(self, username: str, password: str) -> Dict[str, Any]:
        """
        Maps to: /api/{api_version}/vula/{platform}/nhls/validateCredentials
        """
        return self.auth.authenticate_credentials(username, password)

    def search_vula_admissions(self, criteria: Dict[str, Any]) -> Dict[str, Any]:
        """
        Maps to: /api/{api_version}/vula/{platform}/nhls/searchAdmissions
        """
        return self.search_manager.search_admissions(criteria)

    def fetch_vula_admission(self, mrn: str) -> Dict[str, Any]:
        """
        Maps to: /api/{api_version}/vula/{platform}/nhls/fetchAdmission/{mrn}
        """
        return self.fetcher.fetch_admission_details(mrn)

    def fetch_vula_episode(self, barcode: str) -> Dict[str, Any]:
        """
        Maps to: /api/{api_version}/vula/{platform}/nhls/fetchEpisode/{barcode}
        """
        return self.fetcher.fetch_episode_details(barcode)

    def fetch_vula_pdf(self, barcode: str) -> Dict[str, Any]:
        """
        Maps to: /api/{api_version}/vula/{platform}/nhls/fetchPdf/{barcode}
        """
        return self.fetcher.fetch_pdf_binary(barcode)

    def run_background_worker_sync(self, execution_credentials: Dict[str, str], pending_barcodes: List[str]) -> Dict[str, Any]:
        """
        Implements the automated background monitor interface specified in the documentation.
        Queries the current statuses of active tracking tokens and saves diagnostic updates.
        Ensures the remote session is completely destroyed on termination to avoid resource leaks.
        """
        logger.info(f"Starting background polling worker job sync for {len(pending_barcodes)} records.")
        results_processed = []
        
        # Authenticate the long-lived session lifecycle
        auth_status = self.validate_vula_credentials(
            username=execution_credentials.get("username", ""),
            password=execution_credentials.get("password", "")
        )
        
        if not auth_status.get("authenticated"):
            logger.error("Background sync worker aborted: Auth failure against TrakCare portal.")
            return {"success": False, "error": "Worker authentication failure", "processed": []}

        try:
            for barcode in pending_barcodes:
                logger.info(f"Worker reviewing state for tracking barcode: {barcode}")
                
                # 1. Pull the structural episode state
                episode_state = self.fetch_vula_episode(barcode)
                
                if not episode_state.get("success"):
                    logger.warning(f"Worker failed to verify status tracking for barcode {barcode}. Skipping.")
                    continue
                
                # 2. Inspect the returned content to check if results are complete/authorized
                data_payload = episode_state.get("episode_data", {})
                
                # Custom logic placeholder: verify specific text status fields (e.g., Status == "Authorized")
                # depending on what data your TrakCare router instance exposes.
                is_ready = data_payload.get("ResultStatus") == "Authorized" or "pdf_bytes" in data_payload
                
                if is_ready:
                    logger.info(f"New data detected for barcode {barcode}. Downloading report binary.")
                    pdf_blob = self.fetch_vula_pdf(barcode)
                    
                    if pdf_blob.get("success"):
                        # Append the verified result payload to save directly to your Vula databases
                        results_processed.append({
                            "barcode": barcode,
                            "status": "COMPLETED",
                            "binary_payload": pdf_blob["pdf_bytes"]
                        })
                else:
                    results_processed.append({
                        "barcode": barcode,
                        "status": "PENDING_OR_INCOMPLETE",
                        "binary_payload": None
                    })
                
                # Small defensive sleep to avoid slamming the fragile InterSystems thread pool
                time.sleep(0.5)

        finally:
            # CRITICAL: Always clean up sessions explicitly to prevent remote stateful leaks
            logger.info("Background synchronization loop complete. Tearing down remote session context.")
            self.auth.terminate_session()

        return {
            "success": True,
            "processed_count": len(results_processed),
            "processed": results_processed
        }