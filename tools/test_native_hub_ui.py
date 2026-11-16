"""Offline UI checks for the native HA YAML Modbus hub mode."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def run(out):
    out.mkdir(parents=True,exist_ok=True)
    checks=[]
    def record(x): checks.append({"test":x,"result":"passed"})
    with sync_playwright() as playwright:
        binary=shutil.which('chromium') or shutil.which('google-chrome')
        browser=playwright.chromium.launch(headless=True,args=['--no-sandbox'],**({'executable_path':binary} if binary else {}))
        page=browser.new_page(viewport={'width':1366,'height':1000})
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        html=(ROOT/'tools/ui-demo.html').read_text()
        doc=html.split('<script type="module">')[0]+'</body></html>'
        mock=html.split('<script type="module">')[1].split('</script>')[0].replace("import '/cl_modbus_studio_static/panel.js';",'')
        js=(ROOT/'custom_components/cl_modbus_studio/frontend/panel.js').read_text()
        css=(ROOT/'custom_components/cl_modbus_studio/frontend/panel.css').read_text()
        js=js.replace('<link rel="stylesheet" href="/cl_modbus_studio_static/panel.css?v=${VERSION}">', '<style>'+css+'</style>')
        page.set_content(doc)
        page.add_script_tag(content=js)
        page.add_script_tag(content=mock)
        page.wait_for_function("document.querySelector('cl-modbus-studio-panel')._loaded")
        assert page.locator('#transport-tag').inner_text()=='TCP'
        record('Previous TCP connection still shown correctly')
        page.evaluate("""() => {
            const panel=document.querySelector('cl-modbus-studio-panel');
            panel._connections[0]={...panel._connections[0],transport:'native_hub',
                host:null,port:null,hub_name:'modbus_hub',serial_port:'/dev/ttyUSB0',timeout:null};
            panel._updateConnection();
        }""")
        assert page.locator('#transport-tag').inner_text()=='RTU USB · HA'
        assert page.locator('#host').inner_text()=='modbus_hub'
        assert page.locator('#port').inner_text()=='/dev/ttyUSB0'
        assert page.locator('#timeout').inner_text()=='Gestito da YAML HA'
        record('RTU USB hub, serial device path and shared native timeout displayed')
        assert page.locator('#scan-full').is_disabled()
        assert page.locator('#scan-delay').input_value()=='2'
        assert page.locator('#scan-retries').input_value()=='0'
        assert 'serializzate' in page.locator('#scan-safety').inner_text()
        record('Full scan disabled, 2 s pause and zero retries on shared line')
        assert not page.locator('#maintenance').is_checked()
        assert page.locator('#scan-start').is_disabled()
        assert not page.evaluate("calls.some(c=>c.type.endsWith('/read')||c.type.endsWith('/scan/start'))")
        record('No automatic reads or scans when selecting RTU')
        for width in (320,390,768,1366):
            page.set_viewport_size({'width':width,'height':1200})
            overflow=page.evaluate("(()=>{const x=document.querySelector('cl-modbus-studio-panel').shadowRoot.querySelector('.app');return x.scrollWidth>x.clientWidth+1})()")
            assert not overflow
            record(f'Shared RTU layout fits {width}px')
        page.set_viewport_size({'width':1366,'height':1000})
        page.screenshot(path=str(out/'preview-rtu-hub-desktop.png'),full_page=True)
        page.set_viewport_size({'width':390,'height':1000})
        page.screenshot(path=str(out/'preview-rtu-hub-mobile.png'),full_page=True)
        assert not errors,errors
        record('No browser runtime exceptions')
        browser.close()
    (out/'native-ui-tests.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(f'{len(checks)} native-hub browser checks passed')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=ROOT/'build/ui');run(parser.parse_args().output)
