"""Serve a clearly labelled UI demo, loopback only. No device access."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse

ROOT=Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
    def translate_path(self,path):
        from urllib.parse import urlparse
        path=urlparse(path).path
        if path in ("/","/ui-demo.html"): return str(ROOT/"tools"/"ui-demo.html")
        prefix="/cl_modbus_studio_static/"
        if path.startswith(prefix):
            name=Path(path).name
            if name in ("panel.js","panel.css"):return str(ROOT/"custom_components"/"cl_modbus_studio"/"frontend"/name)
        return str(ROOT/"tools"/"nonexistent")
    def log_message(self,*args): pass
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--port",type=int,default=8765);args=parser.parse_args()
    print(f"Demo UI locale: http://127.0.0.1:{args.port}",flush=True)
    ThreadingHTTPServer(("127.0.0.1",args.port),Handler).serve_forever()
