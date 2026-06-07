import requests
from nhls_base_client import NHLSBaseClient

def inspect_outbound_payload():
    client = NHLSBaseClient(base_url="https://trakcarelabwebview.nhls.ac.za")
    
    # We prepare the request manually to inspect its components without sending it
    payload = {"COMPONENT": "SSUser.Logon", "WEBSCRIPT": "web.DEBDebtor.FindList"}
    strict_multipart = client._compile_strict_multipart(payload)
    
    req = requests.Request('POST', client.router_url, files=strict_multipart)
    prepared = req.prepare()
    
    print("--- RAW OUTBOUND BODY INSPECTION ---")
    # Decode body payload safely to inspect individual headers
    body_text = prepared.body.decode('utf-8', errors='ignore')
    print(body_text)
    
    # CRITICAL VERIFICATION CHECK:
    # A malformed standard python upload includes: ; filename="WEBSCRIPT"
    # A successful NHLS Caché string upload must ONLY contain: Content-Disposition: form-data; name="WEBSCRIPT"
    if 'filename=' in body_text:
        print("\n❌ TEST FAILED: 'filename=' attribute found! The router will reject this request.")
    else:
        print("\n✅ TEST PASSED: No filename attributes present. Strict multi-part layout confirmed.")

if __name__ == "__main__":
    inspect_outbound_payload()