import logging
from typing import Dict, Any, List
from nhls_base_client import NHLSBaseClient

logger = logging.getLogger("nhls_vula_migration.search")

class NHLSSearchManager:
    """
    Manages patient and admission search operations against the NHLS TrakCare backend.
    """
    def __init__(self, base_client: NHLSBaseClient):
        self.client = base_client

    def search_admissions(self, criteria: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes a patient search by mapping criteria to the InterSystems router format.
        """
        surname = criteria.get("Surname", "")
        first_name = criteria.get("FirstName", "")
        
        logger.info("Assembling search query parameters for web.DEBDebtor.FindList")
        
        # This structure replicates the standard InterSystems web gateway payload format.
        # It passes search values positionally (p1, p2) while specifying the required framework keys.
        search_payload = {
            "WEBSCRIPT": "web.DEBDebtor.FindList",
            "COMPONENT": "web.DEBDebtor.FindList",
            "METHOD": "FindList",
            "CONTEXT": "W5",
            "TUID": "1",
            "p1": surname,
            "p2": first_name,
            "p3": "",  # Often reserved for DOB or Hospital Number
            "p4": ""
        }

        try:
            logger.debug(f"Dispatching search payload keys: {list(search_payload.keys())}")
            response_data = self.client.execute_router_request(search_payload)
            
            # Unpack the returned rows based on standard TrakCare dataset arrays
            results_list = response_data.get("dataset", [])
            
            return {
                "success": True,
                "count": len(results_list),
                "results": results_list
            }

        except Exception as e:
            logger.error(f"Failed to execute admission search transaction: {str(e)}")
            return {
                "success": False,
                "results": [],
                "error": f"Internal lookup failure: {str(e)}"
            }