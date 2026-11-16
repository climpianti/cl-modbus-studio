"""Reproducible source and installation archives, no cache or credentials."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={".git","__pycache__",".pytest_cache",".venv","build","dist"}


def files():
    return sorted(path for path in ROOT.rglob("*") if path.is_file()
                  and not (set(path.relative_to(ROOT).parts)&EXCLUDED)
                  and path.suffix not in {".pyc",".log"} and path.name!=".env")


def archive(path,selected):
    with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as out:
        for file in selected:
            info=zipfile.ZipInfo(file.relative_to(ROOT).as_posix(),date_time=(2026,11,4,0,0,0))
            info.external_attr=0o644 << 16
            info.compress_type=zipfile.ZIP_DEFLATED
            out.writestr(info,file.read_bytes())


def main(output):
    output.mkdir(parents=True,exist_ok=True)
    version=json.loads((ROOT/"custom_components/cl_modbus_studio/manifest.json").read_text())["version"]
    all_files=files()
    manifest=ROOT/"FILE_MANIFEST.sha256"
    manifest.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT).as_posix()}\n" for p in all_files if p!=manifest))
    all_files=files()
    source=output/f"CL-Modbus-Studio-{version}-REPOSITORY.zip"
    install=output/f"CL-Modbus-Studio-{version}-INSTALLAZIONE.zip"
    selected=[p for p in all_files if p.relative_to(ROOT).as_posix().startswith("custom_components/") or p.relative_to(ROOT).as_posix() in {"INSTALLAZIONE.md","CHANGELOG.md","NOTICE.md","docs/TEST_REPORT.md","docs/SLAVE_SCAN.md"}]
    archive(source,all_files);archive(install,selected)
    checksums=output/f"CL-Modbus-Studio-{version}-SHA256.txt"
    checksums.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (source,install)))
    print(json.dumps({"version":version,"source_files":len(all_files),"installation_files":len(selected),"archives":[str(source),str(install)],"checksums":str(checksums)},indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--output",type=Path,default=ROOT/"dist");args=parser.parse_args();main(args.output)
