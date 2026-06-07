import logging
from typing import Dict, Any, Optional
from nhls_base_client import NHLSBaseClient

logger = logging.getLogger("nhls_vula_migration.fetcher")

class NHLSDataFetcher:
    """
    Manages specific target retrievals for Admissions, Episodes, and PDF binaries.
    Maps to the /fetchAdmission/{mrn}, /fetchEpisode/{barcode}, and /fetchPdf/{barcode} endpoints.
    """
    def __init__(self, base_client: NHLSBaseClient):
        self.client = base_client

    def fetch_admission_details(self, mrn: str) -> Dict[str, Any]:
        """
        Retrieves complete data structure for a specific Admission via Medical Record Number (MRN).
        """
        logger.info(f"Requesting admission detail record for MRN: {mrn}")
        
        # NOTE: If the discovered component differs from the standard 'web.PAAdmission.Edit' 
        # package pattern, update the COMPONENT string value here.
        payload = {
            "COMPONENT": "web.PAAdmission.Edit", 
            "METHOD": "Fetch",
            "MRN": mrn,
            "ID": mrn
        }
        
        try:
            raw_response = self.client.execute_router_request(payload)
            return {
                "success": True,
                "mrn": mrn,
                "admission_data": raw_response.get("metadata", raw_response.get("data", {}))
            }
        except Exception as e:
            logger.error(f"Failed to retrieve admission for MRN {mrn}: {str(e)}")
            return {"success": False, "mrn": mrn, "error": str(e)}

    def fetch_episode_details(self, barcode: str) -> Dict[str, Any]:
        """
        Retrieves detailed diagnostic test statuses and results using a specimem lab barcode.
        """
        logger.info(f"Requesting episode data tracking layout for Barcode: {barcode}")
        
        # NOTE: Update COMPONENT string once the URL/Component signature is discerned from dev tools.
        payload = {
            "COMPONENT": "web.EPVisitNumber.FindList", 
            "METHOD": "FetchByBarcode",
            "Barcode": barcode,
            "EpisodeID": barcode
        }
        
        try:
            raw_response = self.client.execute_router_request(payload)
            return {
                "success": True,
                "barcode": barcode,
                "episode_data": raw_response.get("metadata", raw_response.get("data", {}))
            }
        except Exception as e:
            logger.error(f"Failed to retrieve episode details for Barcode {barcode}: {str(e)}")
            return {"success": False, "barcode": barcode, "error": str(e)}

    def fetch_pdf_binary(self, barcode: str) -> Dict[str, Any]:
        """
        Downloads the official lab results PDF binary blob.
        Checks for dynamic JSON application errors before returning byte data.
        """
        logger.info(f"Initiating binary data stream request for PDF Report Barcode: {barcode}")
        
        # NOTE: Update COMPONENT string once the exact URL/Stream method is discerned.
        payload = {
            "COMPONENT": "web.LabReport.StreamPDF",
            "METHOD": "GetPDFBlob",
            "Barcode": barcode
        }
        
        try:
            # Build the clean, strict multipart layout to query the router
            strict_payload = self.client._compile_strict_multipart(payload)
            
            # Post directly via base session to inspect headers or raw binary data
            response = self.client.session.post(self.client.router_url, files=strict_payload)
            
            # Defensive check: if the application returns a JSON string instead of a PDF binary stream,
            # it indicates a structural issue or an authorization failure.
            if "application/json" in response.headers.get("Content-Type", "").lower():
                parsed_error = self.client._process_response(response)
                return {
                    "success": False, 
                    "barcode": barcode, 
                    "error": f"Server returned unexpected meta payload: {parsed_error}"
                }
            
            if response.status_code == 200 and len(response.content) > 0:
                return {
                    "success": True,
                    "barcode": barcode,
                    "content_type": "application/pdf",
                    "pdf_bytes": response.content  # Native bytes ready to be written to disk or sent to Vula
                }
            
            return {"success": False, "barcode": barcode, "error": "Empty response body or invalid resource endpoint."}
            
        except Exception as e:
            logger.error(f"Failed to extract PDF binary artifact for Barcode {barcode}: {str(e)}")
            return {"success": False, "barcode": barcode, "error": str(e)}