# fastapi-scraper-check

An **"Are you human?" page for the visitors of your FastAPI site who look like scrapers and AI crawlers**, and only for them.

Most people never see it. A visitor who does ticks a box once and isn't asked again for 12 hours. **No address is ever blocked**:
everybody gets the check instead, so a real person behind a VPN can go on.

## Set it up

```
pip install fastapi-scraper-check
```

1. Make two free keys for your site at [Cloudflare Turnstile](https://www.cloudflare.com/products/turnstile/) (or hCaptcha, or reCAPTCHA v2).
   Your site doesn't have to be behind Cloudflare.
2. Where you make your app:

```python
from fastapi import FastAPI
from fastapi_scraper_check import ScraperCheck

app = FastAPI()
ScraperCheck(
    app,
    site_key="...",                                  # or SCRAPER_CHECK_SITE_KEY and
    secret_key="...",                                # SCRAPER_CHECK_SECRET_KEY in the environment
    lists_file="/var/lib/mysite/addresses.bin",      # where the address lists are kept
    exempt_paths=["/api/", "/webhooks/"],            # what programs are meant to use
    contact="help@example.com",                      # for who can't do the check
)
```

3. Download the address lists, now and every week (cron), or set `auto_update=True` and the site does it by itself:

```
fastapi-scraper-check main:app update-lists
```

Until there are keys and lists, nobody is asked anything. To see who would be asked first, set `only_watch=True`.

**An API isn't a page.** Programs are supposed to use it, so put it in `exempt_paths`, or they get the check. A site that is only an API doesn't need this at all.

**Behind a proxy** (nginx, a load balancer): uvicorn puts the visitor's address in place by itself when it trusts your proxy (`--forwarded-allow-ips`). Otherwise
set `address_header="X-Real-IP"`, the header your own proxy writes it in.

## Who is asked

Programs that say they are scrapers, addresses of known scrapers, rented servers, VPNs and Tor, browsers that don't send what a real one always
sends, whoever asks for hidden files like `/.env`, and anybody who opens more than 60 different pages in a minute.

**Never asked:** people who are signed in, whoever passed, the real crawlers of Google, Bing, Apple and DuckDuckGo, uptime monitors, your own server,
your static files, and anything but opening a page. When something breaks (the store, the lists, the provider), the visitor gets through.

## What it does by itself

* **Signed in:** with Starlette's `AuthenticationMiddleware` nothing is needed. Otherwise: `signed_in=lambda request: "user_id" in request.session`. It may be `async`.
* **It doesn't matter where you call it.** It always stands right before your pages, after sessions and sign-ins.
* **Files:** folders you mount with `StaticFiles` are never asked (with `html=True` they are pages, so they are), nor is `/openapi.json`.
* **WebSockets and streamed answers** go past untouched.
* **Content-Security-Policy:** the check's box is let in on the check page, and only there, whichever middleware writes your policy.
* **Starlette** without FastAPI works the same.

## Settings and the rest

[Every setting](https://github.com/JDODER260/scraper-check-python#settings), several worker processes with Redis, and proxies are explained at scraper-check, which holds
all the rules. Here they are written just like there.

```
fastapi-scraper-check main:app explain 203.0.113.9      would this address be asked, and why?
fastapi-scraper-check main:app report                   who was asked, day by day (needs Redis)
fastapi-scraper-check main:app kept-about 203.0.113.9   what is kept about somebody, --delete takes it away
```

For robots.txt: `"\n".join(current_check(request.app).robots_lines())` asks the AI crawlers to stay out.

* Your server sends nothing about your visitors to anybody. Only who is asked meets the provider, who then sees their address and browser.
  [Words for your privacy policy](https://jdoder260.github.io/django-scraper-check/legal/).
* **Not in this version**, but in [the one for Django](https://github.com/JDODER260/django-scraper-check): learning from your own visits, and admin pages.
* A scraper that runs a real browser on a home connection and reads slowly gets in. This makes copying a whole site slow and dear, not impossible.
* Python 3.9 or newer, FastAPI 0.100 or newer.

## Use at your own risk

This comes as it is, with no warranty. You are responsible for your own site and for keeping to the laws that apply to it. As far as the law allows, the
authors aren't liable for anything that comes from using it. [The whole notice](https://github.com/JDODER260/fastapi-scraper-check/blob/main/DISCLAIMER.md).

[MIT](https://github.com/JDODER260/fastapi-scraper-check/blob/main/LICENSE). This project has nothing to do with Cloudflare, hCaptcha, Google or any other company named here.
