import base64
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('contract', ROOT / 'tools/app-contract.py')
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name).resolve()
        self.previous = contract.ROOT; contract.ROOT = self.root
        subprocess.run(['git','init','-q',str(self.root)],check=True)
        subprocess.run(['git','-C',str(self.root),'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','--allow-empty','-qm','fixture'],check=True)
        (self.root/'.gitignore').write_text('release/\nstorage/\n')
        (self.root/'source.py').write_text('print("fixture")\n')
        (self.root/'doc.md').write_text('fixture\n')
        icon = b'\x89PNG\r\n\x1a\n' + b'\x00\x00\x00\x0dIHDR' + struct.pack('>II',128,128)
        (self.root/'icon.png').write_bytes(icon)
        (self.root/'app.tray.json').write_text(json.dumps({'schemaVersion':1,'id':'local.fixture','name':'fixture',
            'launch':{'kind':'url','value':'http://127.0.0.1:9999/'},'iconPNG':base64.b64encode(icon).decode()}))
        self.config={'schemaVersion':1,'developmentProtocolVersion':'1','appId':'local.fixture',
            'documents':dict.fromkeys(['brand','storage','operations'],'doc.md'),'brand':{'source':'icon.png'},
            'storage':{'entries':[dict.fromkeys(['name','host','location','role','access','recovery'],'fixture')]},
            'release':{'root':'release','version':'1.0.0','targets':{'fixture':{'commands':[],'artifacts':[]}}},
            'sourceRoots':['source.py','app.tray.json','tray-project.json','doc.md','icon.png','.gitignore']}
        (self.root/'tray-project.json').write_text(json.dumps(self.config))

    def tearDown(self):
        contract.ROOT=self.previous; self.tmp.cleanup()

    def test_prepare_preserves_source_and_detects_tampering(self):
        config=contract.check(); before=(self.root/'source.py').read_bytes()
        contract.prepare(config,'fixture')
        candidate=next((self.root/'release/1.0.0').iterdir())
        contract.verify(candidate)
        receipt=json.loads((candidate/'release.json').read_text())
        self.assertEqual(receipt['status'],'prepared'); self.assertEqual(receipt['deployment'],'not-performed')
        self.assertEqual((self.root/'source.py').read_bytes(),before)
        (candidate/'app.tray.json').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'校验失败'):contract.verify(candidate)

    def test_source_change_during_build_does_not_publish_candidate(self):
        self.config['release']['targets']['fixture']['commands']=[['python3','-c','from pathlib import Path; Path("source.py").write_text("changed")']]
        with self.assertRaisesRegex(ValueError,'源码发生变化'):contract.prepare(self.config,'fixture')
        self.assertFalse((self.root/'release/1.0.0').exists())

    def test_private_paths_and_links_are_rejected(self):
        for path in ['private/key.json','.env','oauth.credentials.json','foo/secret.pem','storage/state.json','foo/token.secret','rclone.conf']:
            self.assertTrue(contract.private(path))
        (self.root/'linked').symlink_to(self.root/'doc.md')
        with self.assertRaisesRegex(ValueError,'符号链接'):contract.local('linked')
        with self.assertRaises(ValueError):contract.local('../outside')


if __name__=='__main__':unittest.main()
