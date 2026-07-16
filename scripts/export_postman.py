import json
from pathlib import Path
from app.main import app

spec = app.openapi()
items = []
for path, methods in spec["paths"].items():
    for method, operation in methods.items():
        if method.lower() not in {"get", "post", "put", "patch", "delete"}: continue
        url = "{{base_url}}" + path
        headers = [{"key": "Authorization", "value": "Bearer {{access_token}}", "type": "text"}]
        if any(p.get("name") == "Idempotency-Key" for p in operation.get("parameters", [])):
            headers.append({"key": "Idempotency-Key", "value": "{{$guid}}", "type": "text"})
        req = {"method": method.upper(), "header": headers, "url": {"raw": url, "host": ["{{base_url}}"], "path": [x for x in path.split("/") if x]}}
        body_schema = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
        if body_schema:
            req["body"] = {"mode": "raw", "raw": "{}", "options": {"raw": {"language": "json"}}}
        items.append({"name": operation.get("summary", f"{method.upper()} {path}"), "request": req})
collection = {"info": {"name": "Enterprise Rental Management API", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"}, "variable": [{"key": "base_url", "value": "http://127.0.0.1:8000/api/v1"}, {"key": "access_token", "value": ""}], "item": items}
Path("postman_collection.json").write_text(json.dumps(collection, indent=2), encoding="utf-8")
print(f"Exported {len(items)} Postman requests")
