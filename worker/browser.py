"""One application run: open, find the form, fill it, screenshot, hand over to the user.

Nothing here clicks a submit button or presses Enter in a form.
"""
import asyncio
import logging
import re

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Frame, Page, async_playwright

import config
from db import save
from mapper import map_fields, match_option

SCRAPE_JS = (config.WORKER / "scrape.js").read_text(encoding="utf-8")
CAPTCHA = re.compile(r"recaptcha|hcaptcha|challenges\.cloudflare\.com|turnstile", re.I)

JOB_JS = r"""() => {
  let ld = {};
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const data = [JSON.parse(s.textContent)].flat().flatMap((d) => [d, ...(d["@graph"] || [])]);
      ld = data.find((d) => d["@type"] === "JobPosting") || ld;
    } catch {}
  }
  const main = document.querySelector("main") || document.body;
  return {
    title: document.title,
    role: String(ld.title || document.querySelector("h1")?.innerText || document.title),
    company: String(ld.hiringOrganization?.name || document.querySelector('meta[property="og:site_name"]')?.content || ""),
    description: main.innerText.slice(0, 8000),
  };
}"""

# Tags a button that opens the form. One inside a form that already has inputs could submit it: skip.
APPLY_JS = r"""() => {
  const re = /^((easy|quick) )?apply( now| here| manually| online| today| (for|to) this (job|position|role))?$|^start (your |my )?application$|^i['’]m interested$/i;
  for (const el of document.querySelectorAll('a, button, [role=button]')) {
    const text = (el.innerText || el.getAttribute("aria-label") || "").replace(/[^\w'’ ]+/g, " ").replace(/\s+/g, " ").trim();
    const inputs = [...(el.closest("form")?.elements || [])].filter((e) => !["BUTTON", "FIELDSET"].includes(e.tagName) && e.type !== "hidden");
    if (re.test(text) && el.checkVisibility() && !inputs.length && !el.dataset.autoapplyClicked) {
      el.dataset.autoapplyClicked = "1";
      document.querySelectorAll("[data-autoapply-open]").forEach((e) => delete e.dataset.autoapplyOpen);
      el.dataset.autoapplyOpen = "1";
      return true;
    }
  }
  return false;
}"""


async def settle(page: Page, ms: int = 6000) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=ms)
    except PlaywrightError:
        pass  # pages with long-polling never go idle


async def scan(page: Page, run: int) -> list[dict]:
    """All fields in every frame; ATS forms are often embedded in an iframe."""
    fields = []
    for i, frame in enumerate(page.frames):
        if CAPTCHA.search(frame.url):
            continue
        try:
            found = await frame.evaluate(SCRAPE_JS, f"p{run}f{i}")
        except PlaywrightError:
            continue  # frame navigated or detached
        fields += [f | {"frame": frame} for f in found]
    return fields


def looks_like_application(fields: list[dict]) -> bool:
    return len(fields) >= 3 or any(f["type"] == "file" for f in fields)


async def open_form(page: Page) -> tuple[Page, list[dict]]:
    """Looks for the form, following "Apply" buttons. Only runs before the user takes over:
    on a site they have logged in to, one "Apply" click can be the whole submission."""
    context, fields = page.context, []
    for _ in range(4):
        page = context.pages[-1]
        await settle(page)
        for _ in range(4):  # late JS rendering
            fields = await scan(page, 0)
            if looks_like_application(fields):
                return page, fields
            await page.wait_for_timeout(500)
        for frame in page.frames:
            try:
                if await frame.evaluate(APPLY_JS):
                    await frame.locator("[data-autoapply-open]").click(timeout=5000)
                    await page.wait_for_timeout(1000)  # let a new tab open
                    break
            except PlaywrightError:
                continue
        else:
            break
    return context.pages[-1], fields


async def has_captcha(page: Page) -> bool:
    for frame in page.frames[1:]:
        if CAPTCHA.search(frame.url) and "size=invisible" not in frame.url:
            try:
                if await (await frame.frame_element()).is_visible():
                    return True
            except PlaywrightError:
                pass
    return False


async def fill_field(field: dict, values: list[str]) -> str:
    """Fills one field. Returns "" on success or the reason it was left alone."""
    frame: Frame = field["frame"]
    el = frame.locator(f'[data-autoapply-id="{field["id"]}"]')
    labels = [o["label"] for o in field["options"]]

    if field["type"] in ("select", "radio", "checkbox"):
        picks = [match_option(v, labels) for v in values]
        if None in picks:
            return f"No option matches “{values[picks.index(None)]}”"
        if field["type"] == "select":
            chosen = picks if field["multiple"] else picks[:1]
            await el.select_option([field["options"][i]["value"] for i in chosen], timeout=5000)
            return ""
        for i in picks[:1] if field["type"] == "radio" else picks:
            box = frame.locator(f'[data-autoapply-id="{field["id"]}-{i}"]')
            if not await box.is_checked():
                await box.evaluate("e => e.click()")  # works for inputs hidden behind styled labels
            if not await box.is_checked():
                return "The option did not stay selected"
        return ""

    value = values[0]
    if field.get("max_length") and len(value) > field["max_length"]:
        return f"Answer is over the {field['max_length']} character limit"
    if field["type"] == "number":
        number = re.fullmatch(r"([\d.,]+)(/\d+)?", value)  # "7.61/10" -> 7.61
        if not number:
            return f"“{value}” is not a number"
        value = number[1].replace(",", "")
    if field["type"] == "combobox":
        for query in dict.fromkeys([value, value.split(",")[0]]):
            await el.fill("", timeout=5000)
            await el.press_sequentially(query, delay=20)
            options = frame.locator("[role=option]:visible")
            try:
                await options.first.wait_for(timeout=2500)
                pick = match_option(value, texts := await options.all_inner_texts())
                if pick is None:
                    pick = match_option(query, texts)
                if pick is not None:
                    await options.nth(pick).click(timeout=5000)
                    return ""
            except PlaywrightError:
                pass
        await el.fill("")
        return f"No dropdown option matches “{value}”"
    await el.fill(value, timeout=5000)
    return ""


async def fill_page(job_id: str, page: Page, run: int, job: dict, previous: list[dict]) -> list[dict]:
    """Maps and fills the visible page, saves the result, returns all answers so far."""
    fields = await scan(page, run)
    profile = config.read_profile()
    notes = []

    save(job_id, step="Mapping with Groq")
    mapping = await map_fields({"title": job["title"], "description": job["description"][:6000]}, profile, fields) if fields else {
        "answers": {}, "resume_id": "", "mapper": "", "warning": "", "company": "", "role": ""}
    if mapping["warning"]:
        notes.append(mapping["warning"])
    save(job_id, step="Filling Fields", mapper=mapping["mapper"],
         company=(mapping["company"] or job["company"])[:255], role=(mapping["role"] or job["role"])[:255])

    # Resume first: many sites parse it and overwrite the other fields.
    fields.sort(key=lambda f: f["type"] != "file")
    results = []
    for f in fields:
        values, source, note = [], "profile", ""
        try:
            if f["current"] and (f["type"] in ("file", "text", "email", "tel", "url", "number", "textarea", "combobox")):
                values, source = f["current"], "existing"
            elif f["type"] == "file":
                resume = config.resume_file(profile)
                if f["id"] != mapping["resume_id"]:
                    note = "Not a resume field: attach this yourself"
                elif not resume:
                    note = f"Resume PDF not found at {profile['resume_path']}"
                    notes.append(note + ".")
                else:
                    await f["frame"].locator(f'[data-autoapply-id="{f["id"]}"]').set_input_files(resume, timeout=15000)
                    values, source = [resume.name], "resume"
                    await settle(page, 4000)
            else:
                values, source = mapping["answers"][f["id"]]
                if values:
                    note = await fill_field(f, values)
                elif f["current"]:
                    values, source = f["current"], "existing"
                else:
                    note = "Consent: read and tick this yourself" if source == "consent" else "Not in your profile"
        except PlaywrightError as e:
            note = f"Could not fill: {e.message.splitlines()[0][:150]}"
        if not note:
            try:
                await f["frame"].evaluate(
                    """([id, label]) => { const go = (r) => r.querySelectorAll("*").forEach((e) => {
                         if ((e.dataset?.autoapplyId + "-").startsWith(id + "-")) e.dataset.autoapplyDone = label;
                         if (e.shadowRoot) go(e.shadowRoot); }); go(document); }""",
                    [f["id"], f["label"]])
            except PlaywrightError:
                pass  # frame was replaced; worst case it is offered again next time
        results.append({
            "id": f["id"], "label": f["label"], "type": f["type"], "required": f["required"],
            "options": [o["label"] for o in f["options"]][:60],
            "values": values, "source": source, "filled": not note, "note": note,
        })

    await page.wait_for_timeout(300)
    shot = config.SCREENSHOTS / f"{job_id}.png"
    try:
        await page.screenshot(path=shot, full_page=True)
        save(job_id, screenshot_path=str(shot))
    except PlaywrightError as e:
        notes.append(f"Screenshot failed: {e.message.splitlines()[0][:150]}.")

    if captcha := await has_captcha(page):
        notes.append("CAPTCHA on the page: solve it yourself.")
    missing = [r["label"] for r in results if r["required"] and not r["filled"]]
    if missing:
        notes.append(f"{len(missing)} required field(s) still need you.")
    if not results:
        notes.append("No fillable form found on this page.")
    ok = results and not missing and not captcha and not mapping["warning"] and not any("Resume PDF" in r["note"] for r in results)

    seen = {r["label"] for r in results}
    answers = [a for a in previous if a["filled"] or a["label"] not in seen] + results
    save(job_id, status="FILLED" if ok else "NEEDS_REVIEW", step="Ready for Review", answers=answers, message=" ".join(notes))
    return answers


async def run_job(job_id: str, url: str, fill_again: asyncio.Event) -> None:
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=config.HEADLESS)
            context = await browser.new_context(viewport={"width": 1280, "height": 900})
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            save(job_id, step="Parsing Form")
            await settle(page)
            job = await page.evaluate(JOB_JS)
            save(job_id, role=job["role"][:255], company=job["company"][:255], job_description=job["description"])

            page, fields = await open_form(page)
            found, run, answers = looks_like_application(fields), 1, []
            if found or config.HEADLESS:
                answers = await fill_page(job_id, page, run, job, answers)
            else:
                save(job_id, status="NEEDS_REVIEW", step="Waiting for You",
                     message="No application form yet. Log in or open the form in the browser window and it will be filled.")
            if config.HEADLESS:
                return

            # Hand over. Playwright auto-dismisses dialogs unless there is a listener,
            # which would cancel a site's own "Submit application?" prompt.
            context.on("dialog", lambda d: None)
            while browser.is_connected() and context.pages:
                try:
                    await asyncio.wait_for(fill_again.wait(), 1.5)
                except asyncio.TimeoutError:
                    if found or not looks_like_application(await scan(context.pages[-1], 0)):
                        continue
                    await settle(context.pages[-1])
                fill_again.clear()
                if not found:  # the first page may only have been a login screen
                    late = await context.pages[-1].evaluate(JOB_JS)
                    late["description"] = f"{job['description'][:3000]}\n\n{late['description']}"
                    job |= {k: v for k, v in late.items() if v}
                    save(job_id, job_description=job["description"])
                found, run = True, run + 1
                save(job_id, status="RUNNING", step="Parsing Form", message="")
                answers = await fill_page(job_id, context.pages[-1], run, job, answers)
    except Exception as e:
        logging.exception("job %s failed", job_id)
        reason = "The browser window was closed." if "has been closed" in str(e) else f"{type(e).__name__}: {str(e)[:500]}"
        save(job_id, status="FAILED", message=reason)
