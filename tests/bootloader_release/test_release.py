#!/usr/bin/env python3
"""Offline release-workflow tests. No GitHub connection or actual firmware build."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import os
import json
import shutil
import unittest
import zipfile
from types import SimpleNamespace

HELPER = Path(__file__).resolve().parents[2] / 'tools/bootloader_release.py'
spec = importlib.util.spec_from_file_location('release', HELPER)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.oldcwd = Path.cwd()
        self.root = Path(self.tmp.name) / 'source'
        self.root.mkdir()
        os.chdir(self.root)
        subprocess.run(['git', 'init', '-q'], check=True)
        (self.root / '.gitignore').write_text('_build/\nMakefile.user\n')
        (self.root / 'src/lora_ota').mkdir(parents=True)
        (self.root / 'src/lora_ota/boot.c').write_text('fixture')
        subprocess.run(['git', 'add', '.'], check=True)
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                        'commit', '-qm', 'fixture'], check=True)
        self.destination = Path(self.tmp.name) / 'releases/test-1'
        self.args = SimpleNamespace(tag='test-1', repo='lmartini/meshcore-loraota', make='mockmake', gh='mockgh', cross='mock-', nrfutil='mocknrfutil',
                                    jobs=4, version='0.9.2-test', board=['wiscore_rak3401','xiao_nrf52840_ble_sense'])
        self.realrun = r.run
        self.calls = []
        self.server = Path(self.tmp.name) / 'server'
        self.server.mkdir()
        self.failbuild = self.failupload = self.wrongtag = self.corruptdownload = self.staleclean = False
        self.existing = False
        r.run = self.mockrun

    def tearDown(self):
        r.run = self.realrun
        os.chdir(self.oldcwd)
        self.tmp.cleanup()

    def mockrun(self, *args, capture=False):
        args = list(map(str, args)); self.calls.append(args)
        if args[0] == 'git':
            return self.realrun(*args, capture=capture)
        if args[0] == 'mock-gcc': return 'Mock ARM compiler'
        if args[0] == 'mock-size': return 'text data bss\n30000 700 30000'
        if len(args) > 1 and args[1] == 'tests/lora_ota/test_svc_vector.py': return ''
        if args[0] == 'mockmake':
            board=next(x.split('=',1)[1] for x in args if x.startswith('BOARD='))
            folder=Path('_build')/('build-'+board)
            if 'clean' in args:
                if not self.staleclean: shutil.rmtree(folder, ignore_errors=True)
                return ''
            if self.failbuild: raise RuntimeError('simulated compile failure')
            folder.mkdir(parents=True, exist_ok=True)
            stem=board+'_bootloader-'+self.args.version
            sd=r.BOARDS[board][0]
            for name in [stem+'_s140_'+sd+'.zip', stem+'_s140_'+sd+'.hex', 'update-'+stem+'_nosd.uf2']:
                (folder/name).write_bytes(b'fresh mock bootloader')
            return ''
        if args[1:3] == ['repo','view']: return 'PUBLIC'
        if args[1] == 'api':
            if '/git/ref/' in args[2]: return json.dumps({'object':{'type':'tag','sha':'annotated'}})
            sha = '0'*40 if self.wrongtag else self.realrun('git','rev-parse','HEAD',capture=True).strip()
            return json.dumps({'object':{'type':'commit','sha':sha}})
        action=args[2]
        if action=='create':
            if self.existing: raise RuntimeError('release already exists')
            self.existing=True;return ''
        if action=='upload':
            if self.failupload: raise RuntimeError('simulated upload failure')
            for filename in args[6:]: shutil.copyfile(filename, self.server/Path(filename).name)
            return ''
        if action=='download':
            dst=Path(args[args.index('--dir')+1])
            for p in self.server.iterdir(): shutil.copyfile(p,dst/p.name)
            if self.corruptdownload: next(dst.glob('*.zip')).write_bytes(b'bad')
            return ''
        return ''

    def build(self): r.build(self.args,self.destination)
    def published(self): return any(x[1:3]==['release','edit'] for x in self.calls)

    def test_complete_and_publish(self):
        self.build(); m=r.verify(self.destination)
        self.assertEqual(len(m['artifacts']),6)
        self.assertEqual({a['application_start'] for a in m['artifacts']},{'0x26000','0x27000'})
        self.assertTrue(all('LORA_OTA_BLE=1' in c for c in self.calls if c[0]=='mockmake'))
        self.assertFalse(any(x[0]=='mockgh' for x in self.calls))
        r.publish(self.args,self.destination); self.assertTrue(self.published())
        with self.assertRaises(RuntimeError): r.publish(self.args,self.destination)

    def test_failed_build_no_release(self):
        self.failbuild=True
        with self.assertRaises(RuntimeError): self.build()
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.destination.parent.glob('.release-building-*')))

    def test_dirty_source(self):
        Path('unexpected.cpp').write_text('untracked')
        with self.assertRaises(RuntimeError): self.build()
        self.assertFalse(any(x[0]=='mockmake' for x in self.calls))

    def test_stale_and_duplicate_outputs(self):
        p=Path('_build/build-wiscore_rak3401/old.hex');p.parent.mkdir(parents=True);p.write_bytes(b'old')
        self.staleclean=True
        with self.assertRaises(RuntimeError): self.build()
        self.assertFalse(self.destination.exists())
        self.staleclean=False;self.args.board.append('wiscore_rak3401')
        with self.assertRaises(RuntimeError): self.build()

    def test_local_corruption(self):
        self.build();next(self.destination.glob('*.zip')).write_bytes(b'changed')
        with self.assertRaises(RuntimeError): r.publish(self.args,self.destination)
        self.assertFalse(any(x[0]=='mockgh' for x in self.calls))

    def test_wrong_remote_tag(self):
        self.build();self.wrongtag=True
        with self.assertRaises(RuntimeError):r.publish(self.args,self.destination)
        self.assertFalse(self.existing)

    def test_failed_upload_stays_draft(self):
        self.build();self.failupload=True
        with self.assertRaises(RuntimeError):r.publish(self.args,self.destination)
        self.assertTrue(self.existing);self.assertFalse(self.published())

    def test_corrupt_download_stays_draft(self):
        self.build();self.corruptdownload=True
        with self.assertRaises(RuntimeError):r.publish(self.args,self.destination)
        self.assertFalse(self.published())

    def test_extra_asset_rejected(self):
        self.build();(self.destination/'old.bin').write_bytes(b'stale')
        with self.assertRaises(RuntimeError):r.verify(self.destination)

    def test_unrecorded_makefile_user(self):
        Path('Makefile.user').write_text('CFLAGS += -DUNRECORDED')
        with self.assertRaises(RuntimeError): self.build()

if __name__=='__main__':unittest.main()
