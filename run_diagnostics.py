import os
import sys

# Force local environment flag settings for safety verification loops
os.environ["APP_ENVIRONMENT"] = "STAGING_MOCK"  # Set to "PRODUCTION" when real credentials land

if os.getenv("APP_ENVIRONMENT") == "PRODUCTION":
    from nhls_base_client import NHLSBaseClient as ClientEngine
    print("🌐 Running in PRODUCTION mode targeting real NHLS clusters.")
else:
    from nhls_mock_client import NHLSMockClient as ClientEngine
    print("🧪 Running in SIMULATION mode using local decoupled components.")

from nhls_auth import NHLSAuthManager

if __name__ == "__main__":
    # Supply dummy string details to satisfy initial parameters verification checks
    test_username = "vventer_integration"
    test_password = "SecurePassword123!"

    print("🔄 Booting diagnostic interface harness pipeline...")
    
    # Initialize whichever client engine was selected above
    client = ClientEngine()
    auth = NHLSAuthManager(base_client=client)
    
    # Run Step 1: Authentication lifecycle check
    auth_result = auth.authenticate_credentials(test_username, test_password)
    print(f"-> Step 1 Authentication Result: {auth_result}")
    
    if auth_result["success"]:
        # Run Step 2: Query / Search lookup simulation loop
        print("\n🔄 Step 2: Testing Patient Criteria Search Routines...")
        search_query = {"WEBSCRIPT": "web.DEBDebtor.FindList", "METHOD": "FindList", "p1": "VAN_DER_MERWE"}
        search_data = client.execute_router_request(search_query)
        print(f"-> Search Dataset Returned:\n{search_data}")
        
        # Run Step 3: Individual record fetch lookup tracking
        print("\n🔄 Step 3: Testing Barcode Result Fetch Routines...")
        fetch_query = {"WEBSCRIPT": "web.DEBItem.FindList", "Barcode": "LAB2026-000918"}
        fetch_data = client.execute_router_request(fetch_query)
        print(f"-> Barcode Metadata Returned:\n{fetch_data}")
        
    print("\n🔄 Step 4: Dismantling active connection frameworks...")
    client.close()
    print("Done.")