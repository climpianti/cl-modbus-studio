"""Installer dry-run, narrow overwrite, rollback source and invalid ZIP tests."""
from pathlib import Path
import sys
import zipfile
import json
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from deploy_local import deploy, VERSION


def make_zip(path,extra=None):
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('custom_components/cl_modbus_studio/manifest.json',json.dumps({'domain':'cl_modbus_studio','version':VERSION}))
        z.writestr('custom_components/cl_modbus_studio/native_hub.py','hello')
        z.writestr('custom_components/cl_modbus_studio/frontend/panel.js','window.test=true')
        for key,value in (extra or {}).items():z.writestr(key,value)


def test_dry_run_without_modification(tmp_path):
    (tmp_path/'configuration.yaml').write_text('default_config:')
    archive=tmp_path/'x.zip';make_zip(archive)
    report=deploy(archive,tmp_path)
    assert report['dry_run'] and report['files_count']==3
    assert not (tmp_path/'custom_components').exists()


def test_install_and_update_only_component_dir(tmp_path):
    (tmp_path/'configuration.yaml').write_text('modbus:\n  - name: modbus_hub\n')
    (tmp_path/'.storage').mkdir()
    (tmp_path/'.storage/test').write_text('leave me alone')
    old=tmp_path/'custom_components/cl_modbus_studio';old.mkdir(parents=True)
    (old/'marker').write_text('old version')
    archive=tmp_path/'x.zip';make_zip(archive)
    report=deploy(archive,tmp_path,True)
    assert not report['dry_run'] and report['existing']
    assert (old/'native_hub.py').read_text()=='hello'
    assert Path(report['backup'],'marker').read_text()=='old version'
    assert (tmp_path/'configuration.yaml').read_text()=='modbus:\n  - name: modbus_hub\n'
    assert (tmp_path/'.storage/test').read_text()=='leave me alone'
    assert report['serial_requests']==0 and not report['restarted']


def test_rejects_zip_traversal(tmp_path):
    (tmp_path/'configuration.yaml').write_text('default_config:')
    archive=tmp_path/'x.zip';make_zip(archive,{'custom_components/cl_modbus_studio/../../escape.txt':'x'})
    with pytest.raises(ValueError):deploy(archive,tmp_path,True)
    assert not (tmp_path/'escape.txt').exists()


def test_rejects_wrong_version(tmp_path):
    (tmp_path/'configuration.yaml').write_text('default_config:')
    archive=tmp_path/'x.zip';make_zip(archive)
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('custom_components/cl_modbus_studio/manifest.json',json.dumps({'domain':'cl_modbus_studio','version':'bad'}))
        z.writestr('custom_components/cl_modbus_studio/native_hub.py','a')
    with pytest.raises(ValueError):deploy(archive,tmp_path,True)
