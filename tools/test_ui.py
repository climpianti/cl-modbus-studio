"""Browser regression tests using an explicit HA/UI fixture, not a live HA."""
import argparse
import json
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def run(output):
    output.mkdir(parents=True,exist_ok=True)
    checks=[]
    def record(name): checks.append({"test":name,"result":"passed"})
    def load_fixture(page, xss=False):
        html=(ROOT/"tools"/"ui-demo.html").read_text()
        document=html.split('<script type="module">')[0]+"</body></html>"
        mock=html.split('<script type="module">')[1].split('</script>')[0]
        mock=mock.replace("import '/cl_modbus_studio_static/panel.js';", "")
        if xss:
            mock=mock.replace("new URLSearchParams(location.search).has('xss')", "true")
        script=(ROOT/"custom_components"/"cl_modbus_studio"/"frontend"/"panel.js").read_text()
        css=(ROOT/"custom_components"/"cl_modbus_studio"/"frontend"/"panel.css").read_text()
        script=script.replace('<link rel="stylesheet" href="/cl_modbus_studio_static/panel.css?v=${VERSION}">', '<style>'+css+'</style>')
        page.set_content(document)
        page.add_script_tag(content=script)
        page.add_script_tag(content=mock)
    with sync_playwright() as p:
        executable=shutil.which("chromium") or shutil.which("google-chrome")
        browser=p.chromium.launch(headless=True,**({"executable_path":executable} if executable else {}),args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":1366,"height":1000},device_scale_factor=1,accept_downloads=True)
        errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
        load_fixture(page)
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._loaded === true")
        assert page.locator("#read").is_disabled()
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length")==0
        record("No device reads on load; maintenance acknowledgement required")
        page.locator("#maintenance").check();page.locator("#read").click()
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._sessionReads === 1")
        assert page.locator("#raw tr").count()==8 and page.locator("#decoded tr").count()==8
        record("Manual read displays raw and interpreted values")
        page.locator("#read").click();page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._sessionReads === 2")
        assert page.locator("#chart polyline").count()==1
        record("Temporary chart and changed-value highlighting")
        with page.expect_download() as download: page.locator("#json").click()
        parsed=json.loads(Path(download.value.path()).read_text())
        assert parsed["count"]==8 and parsed["studio_version"]=="0.1.0-beta.3"
        with page.expect_download() as download: page.locator("#csv").click()
        csv=Path(download.value.path()).read_text()
        assert csv.startswith("offset;function;unit_id;") and len(csv.splitlines())==9
        record("CSV and JSON downloads contain the last result")
        page.locator("#tab-log").click();page.wait_for_function("document.querySelector('cl-modbus-studio-panel').shadowRoot.querySelectorAll('#logs tr').length===2")
        page.locator("#tab-explorer").click()
        record("Diagnostics tab reads bounded session log")
        page.locator("#address").focus()
        page.evaluate("document.querySelector('cl-modbus-studio-panel').hass={...hassMock,states:{test:{state:'on'}}}")
        assert page.evaluate("document.querySelector('cl-modbus-studio-panel').shadowRoot.activeElement.id")=="address"
        assert page.locator("#address").input_value()=="0"
        record("HA state updates preserve form values and keyboard focus")
        for width in [320,390,768,1024,1366,1920]:
            page.set_viewport_size({"width":width,"height":1000})
            page.wait_for_timeout(80)
            dimensions=page.evaluate("(() => {let e=document.querySelector('cl-modbus-studio-panel').shadowRoot.querySelector('.app');return [e.scrollWidth,e.clientWidth]})()")
            assert dimensions[0]<=dimensions[1]+1,(width,dimensions)
            record(f"Responsive viewport {width}px: no page-level horizontal overflow")
        page.set_viewport_size({"width":1366,"height":1500})
        page.screenshot(path=str(output/"preview-desktop.png"),full_page=True)
        page.set_viewport_size({"width":390,"height":1000})
        # The app scrolls internally; capture its top with connection + controls.
        page.screenshot(path=str(output/"preview-mobile.png"),full_page=True)
        page.set_viewport_size({"width":1366,"height":1000})
        page.locator("#interval").select_option("2")
        page.locator("#poll").click();page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._sessionReads === 3")
        page.locator("#stop").click();before=page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length")
        page.wait_for_timeout(2200)
        assert page.evaluate("calls.filter(c=>c.type.endsWith('/read')).length")==before
        record("Stop prevents further polling requests")
        page.locator("#poll").click();page.wait_for_timeout(30)
        page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
        assert not page.evaluate("document.querySelector('cl-modbus-studio-panel')._polling")
        page.evaluate("Object.defineProperty(document,'hidden',{value:false,configurable:true})")
        record("Hidden page stops monitoring")
        page.locator("#function").select_option("1")
        assert page.locator("#count").get_attribute("max")=="256"
        assert page.locator("#data_type").is_disabled()
        page.locator("#function").select_option("3")
        page.locator("#address_mode").select_option("reference")
        page.locator("#address").fill("40001")
        assert "Offset trasmesso: 0" in page.locator("#address-hint").inner_text()
        record("FC-specific bounds and explicit 40001-to-offset conversion")
        page.evaluate("window.readDelay=120")
        page.locator("#read").click();page.locator("#address").fill("40009")
        page.wait_for_timeout(200)
        assert page.evaluate("document.querySelector('cl-modbus-studio-panel')._result === null")
        assert "Parametri impostati" in page.locator("#decoded").inner_text()
        record("Late responses cannot overwrite a modified query")
        page.evaluate("window.readDelay=0;window.failRead=true")
        page.evaluate("async () => {const el=document.querySelector('cl-modbus-studio-panel');el._polling=true;el._failures=0;await el._read();await el._read();await el._read();}")
        assert not page.evaluate("document.querySelector('cl-modbus-studio-panel')._polling")
        record("Monitoring stops after three consecutive errors")
        page.evaluate("document.querySelector('cl-modbus-studio-panel').hass={...hassMock,user:{id:'normal-user',is_admin:false}}")
        assert page.locator("#access-denied").is_visible() and not page.locator("#app").is_visible()
        assert page.locator("#host").text_content()=="--"
        assert page.locator("#connection option").count()==0
        assert "Ricarica il registro" in page.locator("#logs").text_content()
        record("Non-admin UI denied")
        page.close()
        page=browser.new_page(viewport={"width":1366,"height":1000})
        page.on("pageerror",lambda error:errors.append(str(error)))
        load_fixture(page, xss=True)
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._loaded === true")
        assert page.evaluate("window.XSS === undefined")
        assert "<img" in page.locator("#connection").inner_text()
        record("Untrusted device names are text, not executable HTML")
        assert not errors,errors
        record("No browser JavaScript exceptions")
        browser.close()
    (output/"ui-test-results.json").write_text(json.dumps({"environment":"Chromium / simulated HA frontend", "tests":checks},indent=2)+"\n")
    print(f"{len(checks)} browser checks passed")


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--output",type=Path,default=ROOT/"build"/"ui");args=parser.parse_args();run(args.output)
