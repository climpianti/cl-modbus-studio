"""Safe offline installer for CL Modbus Studio, for Codex on the local HA host.

Only replaces custom_components/cl_modbus_studio; never modifies YAML or HA .storage.
Dry-run by default. Does not restart Home Assistant or open Modbus devices.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile

DOMAIN='cl_modbus_studio'
PREFIX=f'custom_components/{DOMAIN}/'
VERSION='0.1.0-beta.4'


def _validate_zip(archive: Path) -> dict[str, bytes]:
    if not archive.is_file():
        raise ValueError('Archivio ZIP non trovato.')
    files={}
    total=0
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith(PREFIX):
                continue
            relative=info.filename[len(PREFIX):]
            path=PurePosixPath(relative)
            if (not relative or path.is_absolute() or '..' in path.parts or
                    len(path.parts)>6 or '\\' in relative or info.file_size > 1_500_000):
                raise ValueError('Percorso o file non valido nello ZIP.')
            # Zip symlinks are not accepted.
            if info.create_system==3 and ((info.external_attr >> 16) & 0o170000)==0o120000:
                raise ValueError('Link simbolico non consentito nello ZIP.')
            total+=info.file_size
            if total > 5_000_000:
                raise ValueError('Pacchetto eccessivamente grande.')
            if relative in files:
                raise ValueError('File duplicato nello ZIP.')
            files[relative]=z.read(info)
    if not files or 'manifest.json' not in files or 'native_hub.py' not in files:
        raise ValueError('L\'archivio non contiene i file della beta.4.')
    manifest=json.loads(files['manifest.json'])
    if manifest.get('domain')!=DOMAIN or manifest.get('version')!=VERSION:
        raise ValueError('Manifesto non valido o versione differente.')
    return files


def deploy(archive:Path, config_dir:Path, apply:bool=False) -> dict:
    config_dir=config_dir.resolve()
    if not config_dir.is_dir() or not (config_dir/'configuration.yaml').is_file():
        raise ValueError('Directory HA non valida: configuration.yaml assente.')
    files=_validate_zip(archive)
    components=config_dir/'custom_components'
    target=components/DOMAIN
    if components.is_symlink() or target.is_symlink():
        raise ValueError('Percorso di destinazione con link simbolico non supportato.')
    status={'version':VERSION,'config':str(config_dir),'target':str(target),
            'existing':target.exists(),'files_count':len(files),'dry_run':not apply,
            'restarted':False,'serial_requests':0}
    if not apply:
        return status
    components.mkdir(exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=f'.{DOMAIN}_stage_',dir=components))
    backup=None
    moved=False
    try:
        for rel,data in files.items():
            out=stage/rel
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_bytes(data)
        if target.exists():
            history=config_dir/f'.{DOMAIN}_backups'
            history.mkdir(exist_ok=True)
            stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            backup=history/f'{DOMAIN}_{stamp}'
            os.replace(target,backup)
            moved=True
        try:
            os.replace(stage,target)
        except Exception:
            if moved and backup and backup.exists():
                os.replace(backup,target)
            raise
        status.update(dry_run=False,backup=str(backup) if backup else None)
        return status
    finally:
        if stage.exists():
            shutil.rmtree(stage)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Installer CL Modbus Studio beta.4, dry-run per default')
    parser.add_argument('--zip',dest='archive',type=Path,required=True)
    parser.add_argument('--config-dir',type=Path,default=Path('/config'))
    parser.add_argument('--apply',action='store_true',help='Copia realmente la cartella dopo il dry-run')
    args=parser.parse_args()
    print(json.dumps(deploy(args.archive,args.config_dir,args.apply),indent=2,ensure_ascii=False))
