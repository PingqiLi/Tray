import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import socket
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('isolated',ROOT/'tools/isolated-deploy.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
REAL_HEADROOM=module.headroom

class FakeHost:
 def __init__(self,registry):
  self.registry=registry;self.events=[];self.candidate_ok=True;self.main_ok=True;self.changed_peer=False
  self.units={key:{'id':key+'-old'} for key in registry['apps']}
 def fingerprint(self,exclude=None):
  value={k:dict(v) for k,v in self.units.items() if k!=exclude}
  value['serve']={'443':'unchanged'}
  if self.changed_peer:value['local.peer']['id']='external-change'
  return value
 def probes(self):return {k:'200' for k in self.registry['apps']}
 def candidate(self,app,release,config,name):
  self.events.append(('candidate',app['service']));return name
 def discard_candidate(self,app,candidate):self.events.append(('discard',app['service']))
 def ready(self,port):return self.candidate_ok if port>=19000 else self.main_ok
 def candidate_alive(self,app,candidate):return True
 def active(self,app):return True
 def cutover(self,app,release,config,transaction):
  self.events.append(('cutover',app['service']))
  self.units['target']={'id':'new'}
  return {'driver':'fake','oldId':'target-old','newId':'new'}
 def restore(self,app,record,transaction):
  self.events.append(('restore',app['service']));self.units['target']={'id':record['oldId']};self.main_ok=True

class IsolatedDeployTests(unittest.TestCase):
 def setUp(self):
  gate=patch.object(module,'headroom');gate.start();self.addCleanup(gate.stop)
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
  self.source=self.root/'source';self.source.mkdir();(self.source/'personal-access.py').write_text('print("fixture")')
  (self.source/'web').mkdir();(self.source/'web/index.html').write_text('fixture')
  self.bundle=self.root/'app.tgz';module.pack('local.target',self.source,self.bundle,'1')
  self.apps={}
  for key,port in [('local.target',18001),('local.peer',18002),('local.tray',18003)]:
   directory=self.root/key;directory.mkdir();config=directory/'base.json';config.write_text(json.dumps({'kind':'static','port':port,'root':'/old/web','origin':'https://node.tail.ts.net','allowedUsers':['fixture@example.invalid']}))
   self.apps[key]={'root':str(directory),'driver':'docker','service':'tray-personal-'+key.split('.')[-1],'image':'sha256:'+'a'*64,'kind':'static','port':port,'candidatePort':port+1000,'configTemplate':str(config),'command':['python','{release}/personal-access.py','run','--config','{config}']}
  self.registry={'schemaVersion':1,'lockRoot':str(self.root/'locks'),'apps':self.apps}
  # Tests use launchd to avoid changing filesystem owners while staging.
  for app in self.apps.values():app['driver']='launchd'
  self.host=FakeHost(self.registry)
  self.host.units={key:{'id':key+'-old'} for key in self.apps}
  self.host.cutover=self.cutover
  self.host.restore=self.restore
  self.engine=module.Engine(self.registry,self.host)
 def cutover(self,app,release,config,transaction):
  self.host.events.append(('cutover',app['service']));self.host.units['local.target']={'id':'new'}
  return {'driver':'fake','oldId':'local.target-old','newId':'new','rollbackIsolated':True,'oldRelease':'old-fixture'}
 def restore(self,app,record,transaction):
  self.host.events.append(('restore',app['service']));self.host.units['local.target']={'id':record['oldId']};self.host.main_ok=True
 def test_success_only_cuts_over_target_and_keeps_peer_and_tray_identities(self):
  before=copy.deepcopy(self.host.units)
  result=self.engine.deploy('local.target',self.bundle)
  self.assertEqual(result['status'],'deployed')
  for peer in ['local.peer','local.tray']:self.assertEqual(self.host.units[peer],before[peer])
  self.assertTrue(all(service=='tray-personal-target' for _,service in self.host.events))
 def test_failed_candidate_does_not_stop_any_current_service(self):
  self.host.candidate_ok=False;before=copy.deepcopy(self.host.units)
  with self.assertRaisesRegex(RuntimeError,'候选'):self.engine.deploy('local.target',self.bundle)
  self.assertEqual(self.host.units,before)
  self.assertFalse(any(e[0]=='cutover' for e in self.host.events))
 def test_failed_cutover_restores_only_target(self):
  self.host.main_ok=False;before=copy.deepcopy(self.host.units)
  with self.assertRaisesRegex(RuntimeError,'切换后'):self.engine.deploy('local.target',self.bundle)
  self.assertEqual(self.host.units,before)
  self.assertIn(('restore','tray-personal-target'),self.host.events)
 def test_wrong_app_bundle_is_rejected_before_any_service_action(self):
  with self.assertRaisesRegex(ValueError,'目标app'):self.engine.deploy('local.peer',self.bundle)
  self.assertEqual(self.host.events,[])
 def test_manual_rollback_does_not_touch_other_apps(self):
  self.engine.deploy('local.target',self.bundle);self.host.events=[]
  self.engine.rollback('local.target')
  self.assertEqual(self.host.events,[('restore','tray-personal-target')])
  current=json.loads((Path(self.apps['local.target']['root'])/'current.json').read_text())
  self.assertEqual(current['release'],'old-fixture')
 def test_manual_rollback_cannot_restore_a_shared_legacy_runtime(self):
  self.engine.deploy('local.target',self.bundle)
  path=Path(self.apps['local.target']['root'])/'current.json';record=json.loads(path.read_text())
  record['rollback']['rollbackIsolated']=False;path.write_text(json.dumps(record));self.host.events=[]
  with self.assertRaisesRegex(ValueError,'共享运行目录'):self.engine.rollback('local.target')
  self.assertEqual(self.host.events,[])
 def test_overlapping_roots_or_ports_or_service_names_are_rejected(self):
  for change in ['root','port','service']:
   registry=copy.deepcopy(self.registry);registry['apps']['local.peer'][change]=registry['apps']['local.target'][change]
   with self.assertRaises(ValueError):module.registry_check(registry)
 def test_gateway_driver_requires_unique_users_and_pinned_infrastructure_image(self):
  registry=copy.deepcopy(self.registry)
  registry['gateway']={'service':'tray-access-gateway','image':'sha256:'+'a'*64,
                       'controlRoot':str(self.root/'infra/control'),'stateRoot':str(self.root/'infra/state')}
  for i,app in enumerate(registry['apps'].values()):
   app.update(driver='gateway',gatewayUID=61001+i)
  module.registry_check(registry)
  for change in ['uid','image','control']:
   invalid=copy.deepcopy(registry)
   if change=='uid':invalid['apps']['local.peer']['gatewayUID']=61001
   elif change=='image':invalid['gateway']['image']='sha256:'+'b'*64
   else:invalid['gateway']['controlRoot']=invalid['apps']['local.target']['root']+'/control'
   with self.assertRaises(ValueError):module.registry_check(invalid)
 def test_bundle_rejects_links_path_traversal_undeclared_and_tampered_files(self):
  for name,type_,content in [('payload/../escape',tarfile.REGTYPE,b'x'),('payload/link',tarfile.SYMTYPE,b''),('payload/undeclared',tarfile.REGTYPE,b'x')]:
   bad=self.root/(type_.decode()+name.replace('/','-')+'.tgz')
   with tarfile.open(self.bundle,'r:gz') as src,tarfile.open(bad,'w:gz') as dst:
    for m in src.getmembers():dst.addfile(m,src.extractfile(m))
    entry=tarfile.TarInfo(name);entry.type=type_;entry.size=len(content)
    if type_==tarfile.SYMTYPE:entry.linkname='/etc/passwd'
    dst.addfile(entry,io.BytesIO(content))
   target=self.root/('unpack-'+str(len(list(self.root.iterdir()))));target.mkdir()
   with self.assertRaises(ValueError):module.unpack(bad,target,'local.target')
 def test_runtime_config_is_not_accepted_from_package(self):
  with tarfile.open(self.bundle,'r:gz') as src:
   manifest=json.load(src.extractfile('deployment.json'))
  manifest['commands']=['docker','restart','tray-personal-tray']
  bad=self.root/'instructions.tgz'
  with tarfile.open(bad,'w:gz') as dst:
   data=json.dumps(manifest).encode();m=tarfile.TarInfo('deployment.json');m.size=len(data);dst.addfile(m,io.BytesIO(data))
  with self.assertRaises(ValueError):module.unpack(bad,self.root/'unused','local.target')
 def test_pack_rejects_source_links_and_runtime_storage(self):
  (self.source/'linked').symlink_to('/etc/passwd')
  with self.assertRaises(ValueError):module.pack('local.target',self.source,self.root/'linked.tgz','2')
  (self.source/'linked').unlink();(self.source/'storage').mkdir();(self.source/'storage/key.json').write_text('{}')
  with self.assertRaises(ValueError):module.pack('local.target',self.source,self.root/'storage.tgz','2')
 def test_docker_candidate_command_has_only_target_mount_and_bounded_resources(self):
  host=module.Host(self.registry);calls=[];host.run=lambda args,**kwargs:calls.append(args) or 'id'
  app=dict(self.apps['local.target'],driver='docker')
  release=Path(app['root'])/'releases/x';config=Path(app['root'])/'configs/x.json'
  host.start_container(app,'tray-personal-target-candidate-x',release,config)
  command=calls[0];self.assertIn('--pids-limit',command);self.assertIn('--memory',command);self.assertIn('--cpus',command)
  self.assertEqual(command[command.index('--pull')+1],'never')
  self.assertEqual(command[command.index('-v')+1],app['root']+':'+app['root']+':ro')
  self.assertNotIn('/var/run/docker.sock',' '.join(command))
  with self.assertRaises(ValueError):host.start_container(app,'bad',Path(self.apps['local.peer']['root']),config)
 def test_detected_peer_change_rejects_publish_without_restarting_peer(self):
  original=self.host.candidate
  def candidate(*args):
   value=original(*args);self.host.changed_peer=True;return value
  self.host.candidate=candidate
  with self.assertRaisesRegex(RuntimeError,'其他应用'):self.engine.deploy('local.target',self.bundle)
  self.assertFalse(any(e[0]=='cutover' for e in self.host.events))
 def test_checksum_tampering_is_rejected_before_any_service_action(self):
  bad=self.root/'tampered.tgz'
  with tarfile.open(self.bundle,'r:gz') as src,tarfile.open(bad,'w:gz') as dst:
   for member in src.getmembers():
    data=src.extractfile(member).read()
    if member.name=='payload/personal-access.py':data=b'x'*len(data)
    dst.addfile(member,io.BytesIO(data))
  with self.assertRaisesRegex(ValueError,'SHA'):self.engine.deploy('local.target',bad)
  self.assertEqual(self.host.events,[])
 def backend(self):
  file=self.root/'compose.yaml';file.write_text('services: {app: {image: fixed}}')
  target={'composeFiles':[str(file)],'composeSha256':{str(file):module.sha(file)},'project':'owned-project','service':'app','container':'owned-backend','ownedServices':['app'],'memory':'2g','cpus':2,'healthUrl':'http://127.0.0.1:8789/api/health'}
  self.apps['local.target']['backends']={'app':target}
  calls=[];image='sha256:'+'b'*64;old='sha256:'+'c'*64
  active={'image':old}
  self.host.docker_identity=lambda name:{'id':'backend-old','image':active['image']}
  self.host.backend_ready=lambda target:True
  def run(args,**kwargs):
   calls.append(args)
   if args[:3]==['docker','image','inspect']:return image
   if args[:2]==['docker','inspect']:return 'config-hash'
   if '--hash' in args:return 'app config-hash'
   if '--services' in args:return 'app'
   if 'up' in args:
    override=[args[i+1] for i,x in enumerate(args[:-1]) if x=='-f'][-1]
    active['image']=json.loads(Path(override).read_text())['services']['app']['image']
   return ''
  self.host.run=run
  return target,calls,image
 def test_backend_update_selects_one_service_without_dependencies_build_or_pull(self):
  _,calls,image=self.backend()
  result=self.engine.image_update('local.target','app',image)
  self.assertEqual(result['status'],'deployed')
  updates=[c for c in calls if 'up' in c]
  self.assertEqual(len(updates),1)
  self.assertEqual(updates[0][-1],'app')
  for flag in ['--no-deps','--no-build','--pull']:self.assertIn(flag,updates[0])
  for forbidden in ['down','prune','restart','--remove-orphans']:self.assertNotIn(forbidden,updates[0])
 def test_backend_compose_hash_change_rejects_before_update(self):
  target,calls,image=self.backend();Path(target['composeFiles'][0]).write_text('changed')
  with self.assertRaises(ValueError):self.engine.image_update('local.target','app',image)
  self.assertEqual(calls,[])
 def test_backend_resolved_environment_mismatch_rejects_before_update(self):
  _,calls,image=self.backend();original=self.host.run
  self.host.run=lambda args,**kwargs:'app different' if '--hash' in args else original(args,**kwargs)
  with self.assertRaisesRegex(ValueError,'运行实例'):self.engine.image_update('local.target','app',image)
  self.assertFalse(any('up' in args for args in calls))
 def test_backend_failure_rolls_back_only_same_service(self):
  _,calls,image=self.backend();states=iter([False,True]);self.host.backend_ready=lambda target:next(states)
  with self.assertRaisesRegex(RuntimeError,'新后端'):self.engine.image_update('local.target','app',image)
  updates=[c for c in calls if 'up' in c];self.assertEqual(len(updates),2)
  self.assertTrue(all(c[-1]=='app' for c in updates))
 def test_health_listener_must_belong_to_expected_process(self):
  host=module.Host(self.registry)
  with socket.socket() as listener:
   listener.bind(('127.0.0.1',0));listener.listen()
   port=listener.getsockname()[1]
   self.assertTrue(host.owns_port(os.getpid(),port))
   self.assertFalse(host.owns_port(99999999,port))
 def test_first_install_does_not_stop_an_existing_peer_and_can_remove_only_itself(self):
  host=module.Host(self.registry);calls=[];units={}
  host.docker_identity=lambda name:units.get(name)
  host.start_container=lambda app,name,release,config:units.update({name:{'id':'new-only','running':True}})
  host.run=lambda args,**kwargs:calls.append(args) or ''
  app=dict(self.apps['local.target'],driver='docker',_firstInstall=True)
  record=host.cutover(app,self.root,self.root/'config','fixture')
  self.assertIsNone(record['oldId']);self.assertEqual(calls,[])
  host.restore(app,record,'fixture')
  self.assertEqual(calls,[['docker','rm','-f','tray-personal-target']])
 def test_low_disk_space_is_rejected_before_staging(self):
  with patch.object(module.shutil,'disk_usage',return_value=SimpleNamespace(free=1024)):
   with self.assertRaisesRegex(ValueError,'余量不足'):REAL_HEADROOM(self.root)
 def test_upload_slot_is_inside_only_target_app_and_has_private_permissions(self):
  path=module.upload_slot(self.registry,'local.target',100)
  self.assertTrue(path.is_relative_to(Path(self.apps['local.target']['root'])/'incoming'))
  self.assertEqual(path.stat().st_mode&0o777,0o600)
  with self.assertRaises(ValueError):module.upload_slot(self.registry,'local.target',600*1024**2)

if __name__=='__main__':unittest.main()
