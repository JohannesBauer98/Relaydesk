"""One disposable, installed-Chrome context per job."""

import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from .worker import KEYS, Stop, computer, reported

GOOGLE = {
    "www.google.com",
    "google.com",
    "consent.google.com",
    "www.google.de",
    "google.de",
    "consent.google.de",
    "www.gstatic.com",
    "ssl.gstatic.com",
    "www.recaptcha.net",
}


def allowed(url, hosts):
    try:
        p = urlsplit(url)
        return (
            p.scheme == "https"
            and p.hostname in hosts
            and p.username is None
            and p.port in (None, 443)
        )
    except ValueError:
        return False


def search_results(page):
    """Only links that are actually displayed as search result headings."""
    headings = page.locator("#search a:has(h3), #rso a:has(h3), #main a:has(h3)")
    results, seen = [], set()
    for link in headings.all()[:30]:
        if not link.is_visible():
            continue
        url = link.get_attribute("href") or ""
        if url.startswith("/url?"):
            params = parse_qs(urlsplit(url).query)
            url = (params.get("q") or params.get("url") or [""])[0]
        if urlsplit(url).scheme not in ("https", "http") or url in seen:
            continue
        title = link.locator("h3").first.inner_text().strip()
        if not title:
            continue
        results.append(f"{title[:250]}\n{url[:1200]}")
        seen.add(url)
        if len(results) == 5:
            break
    return "\n\n".join(results)


def reject_optional(page, lease):
    """Only opt out on the Google consent host or search page's consent dialog."""
    url = urlsplit(page.url)
    if not allowed(page.url, GOOGLE) or url.path.startswith("/sorry"):
        return False
    if url.hostname in ("consent.google.com", "consent.google.de"):
        scope = page
    elif url.hostname in ("www.google.com", "www.google.de") and url.path == "/search":
        scope = page.locator("#consent-bump, [role=dialog], form[action*=consent]")
    else:
        return False
    reject = scope.get_by_role(
        "button", name=re.compile(r"^(Reject all|Alle ablehnen)$", re.IGNORECASE)
    )
    for button in reject.all():
        if button.is_visible():
            with reported(lease, browser="reject_optional"):
                button.click(timeout=3500)
            return True
    return False


def google(page, lease, headless, reject_cookies=False):
    """Never accept terms or bypass an interstitial on behalf of the operator."""
    end = time.monotonic() + (12 if headless else 90)
    prompted = rejected = False
    while time.monotonic() < end:
        lease.check()
        if not allowed(page.url, GOOGLE):
            raise Stop("Search left the expected host.")
        path = urlsplit(page.url)
        challenge = (
            path.path.startswith("/sorry")
            or page.locator(
                "#captcha-form, #g-recaptcha, iframe[src*='recaptcha/api2/bframe']"
            ).first.is_visible()
        )
        if (
            reject_cookies
            and not rejected
            and not challenge
            and reject_optional(page, lease)
        ):
            rejected = True
            page.wait_for_timeout(800)
            continue
        consent = (
            path.hostname.startswith("consent.google.")
            or page.locator(
                "#consent-bump, #L2AGLb, #W0wltc, [role=dialog] form[action*=consent]"
            ).first.is_visible()
        )
        if consent or challenge:
            if headless and (challenge or not reject_cookies):
                raise Stop(
                    "Google requires user interaction. Retry with a visible browser."
                )
            if not prompted:
                print(
                    "Google requests a decision or verification. Review the browser window.",
                    flush=True,
                )
                prompted = True
        else:
            result = search_results(page)
            if result:
                return result
        page.wait_for_timeout(500)
    raise Stop(
        "No visible Google result links. Check consent, network, or search page layout."
    )


class BrowserTarget:
    def __init__(self, page, hosts):
        self.page = page
        self.hosts = hosts

    def check(self):
        if not allowed(self.page.url, self.hosts) or len(self.page.context.pages) != 1:
            raise Stop("Browser left the allowed page.")

    def capture(self):
        self.check()
        image = self.page.screenshot(timeout=5000, scale="css")
        self.check()
        return (
            image,
            self.page.viewport_size["width"],
            self.page.viewport_size["height"],
        )

    def act(self, action):
        self.check()
        kind = action["type"]
        if kind == "type":
            self.page.keyboard.insert_text(action["text"])
        elif kind == "keypress":
            self.page.keyboard.press(KEYS[action["keys"][0].lower()])
        else:
            mouse = self.page.mouse
            x, y = action["x"], action["y"]
            if kind == "click":
                mouse.click(x, y, button=action.get("button", "left"))
            elif kind == "double_click":
                mouse.dblclick(x, y)
            elif kind == "move":
                mouse.move(x, y)
            elif kind == "scroll":
                mouse.move(x, y)
                mouse.wheel(action["scroll_x"], action["scroll_y"])


def browser(options, job, lease):
    from playwright.sync_api import sync_playwright

    if job["kind"] == "google":
        url = "https://www.google.com/search?" + urlencode(
            {"q": job["input"], "hl": "en"}
        )
        hosts = GOOGLE
    else:
        url = options.start_url
        if not url or not urlsplit(url).hostname:
            raise Stop(
                "Set --start-url locally to enable Computer Use in browser mode."
            )
        hosts = {urlsplit(url).hostname, *(host.lower() for host in options.allow_host)}
        if not allowed(url, hosts):
            raise Stop("Browser mode requires a valid HTTPS start URL.")

    def route_request(route):
        if allowed(route.request.url, hosts):
            route.continue_()
        else:
            route.abort()

    with sync_playwright() as pw:
        lease.check()
        # Do not use the operator's Chrome profile or inherit their authenticated tabs.
        instance = pw.chromium.launch(
            channel="chrome", headless=options.headless, chromium_sandbox=True
        )
        try:
            ctx = instance.new_context(
                service_workers="block",
                accept_downloads=False,
                viewport={"width": 1280, "height": 800},
            )
            ctx.route("**/*", route_request)
            ctx.route_web_socket("**/*", lambda ws: ws.close())
            page = ctx.new_page()
            ctx.on("page", lambda new: new.close())
            page.on("filechooser", lambda chooser: chooser.set_files([]))
            page.on("download", lambda download: download.cancel())
            page.set_default_timeout(5000)
            with reported(lease, browser="navigate"):
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
            if job["kind"] == "google":
                return google(
                    page, lease, options.headless, options.reject_optional_cookies
                )
            return computer(BrowserTarget(page, hosts), lease)
        finally:
            instance.close()
