"""Browser checks for Slave Scan using the explicit offline HA demo fixture."""
import argparse
import json
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def load_fixture(page):
    html = (ROOT / "tools/ui-demo.html").read_text()
    document = html.split('<script type="module">')[0] + "</body></html>"
    mock = html.split('<script type="module">')[1].split('</script>')[0]
    mock = mock.replace("import '/cl_modbus_studio_static/panel.js';", "")
    script = (ROOT / "custom_components/cl_modbus_studio/frontend/panel.js").read_text()
    css = (ROOT / "custom_components/cl_modbus_studio/frontend/panel.css").read_text()
    script = script.replace('<link rel="stylesheet" href="/cl_modbus_studio_static/panel.css?v=${VERSION}">', '<style>' + css + '</style>')
    page.set_content(document)
    page.add_script_tag(content=script)
    page.add_script_tag(content=mock)
    page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._loaded && !document.querySelector('cl-modbus-studio-panel')._scanStatusBusy")


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []
    def record(name):
        checks.append({"test": name, "result": "passed"})
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium") or shutil.which("google-chrome"), args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1366, "height": 1600}, accept_downloads=True)
        page.on("pageerror", lambda error: errors.append(str(error)))
        load_fixture(page)
        page.locator("#tab-discovery").click()
        assert page.locator("#scan-start").is_disabled()
        assert not page.evaluate("calls.some(c=>c.type.endsWith('/scan/start')||c.type.endsWith('/read'))")
        assert not page.locator("#results-card").is_visible()
        record("Opening Discovery sends no probes; maintenance consent required")
        page.locator("#scan-full").click()
        assert page.locator("#scan-end_id").input_value() == "247"
        page.locator("#scan-quick").click()
        assert page.locator("#scan-end_id").input_value() == "32"
        record("Quick and full Unit ID presets")
        page.locator("#maintenance").check()
        page.locator("#scan-start_id").fill("10")
        page.locator("#scan-end_id").fill("5")
        page.locator("#scan-start").click()
        assert "maggiore" in page.locator("#status-text").inner_text()
        assert not page.evaluate("calls.some(c=>c.type.endsWith('/scan/start'))")
        record("Reversed range rejected before API call")
        page.locator("#scan-start_id").fill("1")
        page.locator("#scan-address_mode").select_option("reference")
        page.locator("#scan-address").fill("40001")
        assert "offset trasmesso 0" in page.locator("#scan-hint").inner_text()
        record("Scan reference-address conversion is explicit")
        page.locator("#tab-explorer").click()
        page.locator("#poll").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._sessionReads===1")
        page.locator("#tab-discovery").click()
        page.locator("#scan-start").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._scan?.state==='running'")
        assert not page.evaluate("document.querySelector('cl-modbus-studio-panel')._polling")
        assert page.locator("#connection").is_disabled() and page.locator("#scan-function").is_disabled()
        record("Starting scan stops local monitoring and locks connection/settings")
        page.locator("#tab-explorer").click()
        assert page.locator("#read").is_disabled() and page.locator("#poll").is_disabled()
        count = page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length")
        page.evaluate("document.querySelector('cl-modbus-studio-panel')._read()")
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length") == count
        page.locator("#tab-discovery").click()
        record("Explorer and programmatic frontend read are blocked during scan")
        page.evaluate("async()=>{const el=document.querySelector('cl-modbus-studio-panel');for(let i=0;i<6&&el._scan.state==='running';i++)await el._refreshScan(true);}")
        assert page.locator("#scan-state").inner_text() == "Ricerca completata"
        assert page.locator("#scan-rows tr").count() == 5
        assert page.locator("#scan-valid").inner_text() == "2"
        assert page.locator("#scan-exceptions").inner_text() == "1"
        assert page.locator("#scan-missing").inner_text() == "2"
        assert "0x0B" in page.locator("#scan-rows").inner_text()
        record("Valid, exception, gateway 0B and timeout outcomes have separate counts")
        assert page.locator("#scan-identical").is_visible()
        assert "non prova" in page.locator("#scan-identical").inner_text()
        record("Identical values warning does not merge responding IDs")
        page.locator("#scan-only-replies").check()
        assert page.locator("#scan-rows tr").count() == 3
        page.locator("#scan-only-replies").uncheck()
        record("Reply filter excludes gateway errors and timeouts")
        with page.expect_download() as download:
            page.locator("#scan-json").click()
        data = json.loads(Path(download.value.path()).read_text())
        assert data["studio_version"] == "0.1.0-beta.3"
        assert data["request"]["address"] == 40001 and len(data["results"]) == 5
        assert data["results"][2]["exception_code"] == 11
        with page.expect_download() as download:
            page.locator("#scan-csv").click()
        csv = Path(download.value.path()).read_text()
        assert csv.startswith("unit_id;status;") and len(csv.splitlines()) == 6
        record("CSV/JSON export all outcomes and original scan parameters")
        page.evaluate("(()=>{const el=document.querySelector('cl-modbus-studio-panel');el._scan.results[0].message='<img src=x onerror=window.XSS=1>';el._showScan();})()")
        assert page.evaluate("window.XSS===undefined")
        assert "<img" in page.locator("#scan-rows").inner_text()
        page.evaluate("document.querySelector('cl-modbus-studio-panel')._scan.results[0].message='Lettura riuscita';document.querySelector('cl-modbus-studio-panel')._showScan()")
        record("Result messages are escaped, not executable markup")
        for width in (320, 390, 768, 1024, 1366, 1920):
            page.set_viewport_size({"width": width, "height": 1600})
            dims = page.evaluate("(()=>{const e=document.querySelector('cl-modbus-studio-panel').shadowRoot.querySelector('.app');return [e.scrollWidth,e.clientWidth]})()")
            assert dims[0] <= dims[1] + 1, (width, dims)
            record(f"Discovery layout {width}px without page-level horizontal overflow")
        page.set_viewport_size({"width": 1366, "height": 2100})
        page.evaluate("document.querySelector('cl-modbus-studio-panel').shadowRoot.querySelector('.app').scrollTop=0")
        page.screenshot(path=str(output / "preview-discovery-desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 1100})
        page.locator("#scan-form").scroll_into_view_if_needed()
        page.screenshot(path=str(output / "preview-discovery-mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1366, "height": 1000})
        before = page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length")
        page.locator('button[data-unit="2"]').click()
        assert page.locator("#unit_id").input_value() == "2"
        assert page.locator("#address").input_value() == "40001"
        assert page.locator("#count").input_value() == "1"
        assert page.locator("#address_mode").input_value() == "reference"
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length") == before
        record("Open in Explorer transfers exact probe settings without a read")
        page.locator("#tab-discovery").click()
        page.locator("#scan-start").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._scan?.state==='running'")
        page.evaluate("document.querySelector('cl-modbus-studio-panel')._refreshScan(true)")
        page.locator("#scan-stop").click()
        assert page.locator("#scan-state").inner_text() == "Ricerca interrotta"
        count = page.evaluate("calls.filter(c=>c.type.endsWith('/scan/status')&&c.keep_alive).length")
        page.wait_for_timeout(1100)
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/scan/status')&&c.keep_alive).length") == count
        assert page.locator("#scan-rows tr").count() >= 1
        record("Stop preserves partial results and sends no more keep-alives")
        page.locator("#scan-start").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._scan?.state==='running'")
        page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function("window.scanJob.state==='cancelled'")
        page.evaluate("Object.defineProperty(document,'hidden',{value:false,configurable:true})")
        record("Hiding the document stops the owner's scan")
        page.evaluate("window.scanStartDelay=100")
        page.locator("#scan-start").click()
        page.locator("#maintenance").uncheck()
        page.wait_for_timeout(200)
        assert page.evaluate("window.scanJob.state") == "cancelled"
        page.evaluate("window.scanStartDelay=0")
        record("Maintenance revoked during start cancels the late-started job")
        page.locator("#maintenance").check()
        page.locator("#scan-start").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._scan?.state==='running'")
        page.evaluate("""() => {
          window.originalWS=window.hassMock.callWS;
          window.hassMock.callWS=async message=>{const response=await originalWS(message);if(message.type.endsWith('/scan/status'))await new Promise(r=>setTimeout(r,150));return response;};
          void document.querySelector('cl-modbus-studio-panel')._refreshScan(true);
        }""")
        page.wait_for_timeout(20)
        page.locator("#scan-stop").click()
        page.wait_for_timeout(200)
        assert page.locator("#scan-state").inner_text() == "Ricerca interrotta"
        page.evaluate("() => { window.hassMock.callWS=window.originalWS; }")
        record("A late running-status response cannot resurrect a stopped scan")
        page.locator("#scan-start").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._scan?.state==='running'")
        page.evaluate("window.scanJob.owner_user_id='other-installer';document.querySelector('cl-modbus-studio-panel')._scan.owner_user_id='other-installer'")
        before = page.evaluate("calls.filter(c=>c.type.endsWith('/scan/status')&&c.keep_alive).length")
        page.evaluate("document.querySelector('cl-modbus-studio-panel')._refreshScan(true)")
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/scan/status')&&c.keep_alive).length") == before
        page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
        assert page.evaluate("window.scanJob.state") == "running"
        page.evaluate("Object.defineProperty(document,'hidden',{value:false,configurable:true})")
        page.locator("#scan-stop").click()
        record("Observer admin neither renews nor implicitly cancels another owner's scan")
        page.evaluate("window.scanStartDelay=120")
        page.locator("#scan-start").click()
        page.evaluate("window.detached=document.querySelector('cl-modbus-studio-panel');window.detached.remove()")
        page.wait_for_timeout(200)
        assert page.evaluate("window.scanJob.state") == "cancelled"
        page.evaluate("window.scanStartDelay=0;document.body.append(window.detached)")
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._loaded")
        record("Navigating away during start cancels the late job")
        page.evaluate("document.querySelector('cl-modbus-studio-panel').hass={...hassMock,user:{id:'ordinary-user',is_admin:false}}")
        assert page.locator("#access-denied").is_visible()
        assert page.evaluate("document.querySelector('cl-modbus-studio-panel')._scan===null")
        assert "0 / 0" in page.locator("#scan-progress-text").text_content()
        record("Account change clears discovery results and denies non-admin UI")
        assert not errors, errors
        record("No uncaught browser exceptions")
        browser.close()
    (output / "discovery-ui-test-results.json").write_text(json.dumps({"environment": "Chromium / explicit simulated HA frontend", "tests": checks}, indent=2) + "\n")
    print(f"{len(checks)} discovery browser checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "build/ui")
    run(parser.parse_args().output)
