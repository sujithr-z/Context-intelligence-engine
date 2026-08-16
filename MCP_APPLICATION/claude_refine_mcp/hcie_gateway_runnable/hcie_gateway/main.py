"""
main.py — entrypoint for the HCIE MCP Gateway.

Run with:
    python main.py
or:
    uvicorn gateway.gateway:app --reload
"""
import os
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "gateway.gateway:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        reload=os.environ.get("RELOAD", "true").lower() == "true",
    )
