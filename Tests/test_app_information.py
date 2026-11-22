import importlib.util
import json
from pathlib import Path
import unittest
import tempfile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('app_information',ROOT/'tools/app-information.py')
info=importlib.util.module_from_spec(spec);spec.loader.exec_module(info)


class InformationTests(unittest.TestCase):
    def test_web_catalog_removes_all_local_paths_without_changing_lifecycle(self):
        original={'schemaVersion':1,'apps':{'local.fixture':{'schemaVersion':1,'project':{'state':'development','repository':{'localPath':'/Users/private/secret-project','workingTree':'dirty','branch':'work','webURL':'https://example.invalid/owner/repo'}},'deployments':[{'environment':'production'}]}}}
        public=info.public_catalog(original)
        self.assertNotIn('localPath',json.dumps(public))
        self.assertNotIn('/Users/',json.dumps(public))
        self.assertEqual(public['apps']['local.fixture']['project']['state'],'development')
        self.assertEqual(public['apps']['local.fixture']['deployments'][0]['environment'],'production')
        self.assertIn('localPath',original['apps']['local.fixture']['project']['repository'])

    def test_local_only_git_association_does_not_invent_remote_url(self):
        value={'apps':{'local.fixture':{'project':{'state':'unknown','repository':{'localPath':'/private/project','branch':'main','workingTree':'clean'}}}}}
        repo=info.public_catalog(value)['apps']['local.fixture']['project']['repository']
        self.assertNotIn('localPath',repo)
        self.assertNotIn('webURL',repo)
        self.assertEqual(repo['branch'],'main')

    def test_project_sources_and_probe_targets_have_same_explicit_app_set(self):
        example_projects = json.loads((ROOT/'Config/app-projects.example.json').read_text())
        example_portal = info.load_portal_config(ROOT/'Config/portal.example.json')
        self.assertEqual(set(example_projects['apps']), set(info.personal_entrances(example_portal)))
        if (ROOT/'Config/app-projects.json').is_file() and (ROOT/'local/portal.json').is_file():
            local_projects = json.loads((ROOT/'Config/app-projects.json').read_text())
            local_portal = info.load_portal_config(ROOT/'local/portal.json')
            self.assertEqual(set(local_projects['apps']), set(info.personal_entrances(local_portal)))

    def test_owner_cleared_repository_is_not_silently_reassociated(self):
        example_portal = info.load_portal_config(ROOT/'Config/portal.example.json')
        with tempfile.TemporaryDirectory() as directory:
            registry=Path(directory)/'registry.json'
            registry.write_text(json.dumps({'apps':[{'manifest':{'id':'local.guitar-daily','information':{'schemaVersion':1,'project':{'state':'unknown'},'deployments':[]}}}]}))
            result=info.collect({'apps':{'local.guitar-daily':{'directory':'/not-a-repository','host':'Server'}}},registry,Path('/must-not-run-git'),False,portal_config=example_portal)
            self.assertIsNone(result['apps']['local.guitar-daily']['project']['repository'])


if __name__=='__main__':unittest.main()
