"""uvicorn main:app --app-dir example, then open http://localhost:8000/

The address lists are downloaded first, which takes about half a minute. The keys are Turnstile's own for
testing: they always pass. You are on this computer, so you aren't asked. See the check itself at
http://localhost:8000/are-you-human/
"""
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from fastapi_scraper_check import ScraperCheck

app = FastAPI()
ScraperCheck(app, site_key="1x00000000000000000000AA", secret_key="1x0000000000000000000000000000000AA",
             lists_file="addresses.bin", auto_update=True, contact="help@example.com", exempt_paths=["/api/"])


@app.get("/", response_class=HTMLResponse)
async def home():
    return "The page you came for."
