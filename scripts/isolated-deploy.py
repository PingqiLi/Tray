#!/usr/bin/env python3
"""Single-app releases. No shell hooks, fleet restart, prune, or Serve edits.

pack/check are offline. deploy/rollback are explicit target-only operations.
Registry and runtime config are private host files, never supplied by a bundle.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import tarfile
import tempfile
import time
from uuid import uuid4


def encoded(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for data in iter(lambda:stream.read(1024*1024),b''):h.update(data)
    return h.hexdigest()


def atomic(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.publish-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(value);stream.flush();os.fsync(stream.fileno())
        os.chmod(name,0o600);os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def relative(name):
    p=PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '.' in p.parts or str(p)!=name or '\\' in name:
        raise ValueError('发布路径无效')
    if any(part.startswith('.') or part in {'storage','private','node_modules','__pycache__'} for part in p.parts):
        raise ValueError('发布包不能含私有或运行目录')
    return p


def pack(app_id, source, output, version):
    if not re.fullmatch(r'[a-z0-9]+([.-][a-z0-9]+)*',app_id):raise ValueError('appId无效')
    if not version or len(version)>100:raise ValueError('发布版本无效')
    source=Path(source).resolve();output=Path(output).absolute()
    if output.exists() or output.is_relative_to(source):raise ValueError('输出必须是新的外部文件')
    records=[]
    for file in sorted(source.rglob('*')):
        if file.is_symlink():raise ValueError('发布包不允许链接')
        if file.is_file():
            if file.name.startswith('._') or file.name=='.DS_Store' or '__pycache__' in file.relative_to(source).parts:continue
            name=file.relative_to(source).as_posix();relative(name)
            if file.suffix.lower() in {'.pem','.key','.sqlite','.sqlite3','.db','.log'}:raise ValueError('发布包含私有资料')
            records.append({'file':name,'size':file.stat().st_size,'sha256':sha(file)})
    if not records or len(records)>20000 or sum(r['size'] for r in records)>512*1024*1024:
        raise ValueError('发布资源为空或超过限额')
    manifest={'schemaVersion':1,'appId':app_id,'version':version,'files':records}
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tray-pack-') as temp:
        metadata=Path(temp)/'deployment.json';metadata.write_bytes(encoded(manifest))
        with tarfile.open(output,'x:gz') as archive:
            archive.add(metadata,arcname='deployment.json')
            for record in records:archive.add(source/record['file'],arcname='payload/'+record['file'])
    return manifest


def unpack(bundle, destination, app_id):
    """Validate every member before extracting, including undeclared files."""
    with tarfile.open(bundle,'r:gz') as archive:
        members=[];archive_bytes=0
        for member in archive:
            archive_bytes+=member.size
            if len(members)>=20001 or not member.isfile() or member.size<0 or archive_bytes>516*1024*1024:
                raise ValueError('发布包类型或大小不允许')
            members.append(member)
        names=[m.name for m in members]
        if len(names)!=len(set(names)) or 'deployment.json' not in names:raise ValueError('发布清单缺失或重复路径')
        if len(names)>20001 or any(not m.isfile() or m.size>512*1024*1024 for m in members):raise ValueError('发布包类型或大小不允许')
        metadata=archive.getmember('deployment.json')
        if metadata.size>4*1024*1024:raise ValueError('清单过大')
        manifest=json.load(archive.extractfile(metadata))
        if type(manifest.get('schemaVersion')) is not int or manifest['schemaVersion']!=1 or manifest.get('appId')!=app_id or set(manifest)!={'schemaVersion','appId','version','files'}:
            raise ValueError('发布包不属于目标app或含未知部署指令')
        if not isinstance(manifest['version'],str) or not 0<len(manifest['version'])<=100:raise ValueError('发布版本无效')
        records=manifest['files']
        if not isinstance(records,list) or not records:raise ValueError('发布文件清单无效')
        declared={'deployment.json'}
        total=0
        for record in records:
            if set(record)!={'file','size','sha256'}:raise ValueError('发布记录无效')
            relative(record['file']);name='payload/'+record['file']
            if name in declared:raise ValueError('清单文件重复')
            declared.add(name)
            if type(record['size']) is not int or record['size']<0 or not re.fullmatch(r'[a-f0-9]{64}',record['sha256']):raise ValueError('SHA或大小无效')
            total+=record['size']
        if set(names)!=declared or total>512*1024*1024:raise ValueError('存在未声明文件或发布包过大')
        for record in records:
            member=archive.getmember('payload/'+record['file'])
            if member.size!=record['size']:raise ValueError('发布大小不符')
            target=Path(destination)/record['file'];target.parent.mkdir(parents=True,exist_ok=True)
            with archive.extractfile(member) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
            if sha(target)!=record['sha256']:raise ValueError('发布SHA不符')
        return manifest


def registry_check(registry):
    if registry.get('schemaVersion')!=1 or not registry.get('apps'):raise ValueError('主机注册表版本无效')
    roots=[];services=set();ports=set()
    for app_id,app in registry['apps'].items():
        if not re.fullmatch(r'[a-z0-9]+([.-][a-z0-9]+)*',app_id):raise ValueError('appId无效')
        root=Path(app['root'])
        if not root.is_absolute() or root.is_symlink():raise ValueError('部署根必须是独立绝对目录')
        resolved=root.resolve()
        if any(resolved==r or resolved.is_relative_to(r) or r.is_relative_to(resolved) for r in roots):raise ValueError('应用部署根重叠')
        roots.append(resolved)
        for port in [app['port'],app['candidatePort']]:
            if type(port) is not int or not 1024<=port<=65535 or port in ports:raise ValueError('端口冲突')
            ports.add(port)
        driver=app['driver'];service=app['service']
        if driver not in {'docker','gateway','launchd'} or service in services or not re.fullmatch(r'[A-Za-z0-9.-]+',service):raise ValueError('服务归属冲突')
        services.add(service)
        if driver in {'docker','gateway'} and (not service.startswith('tray-personal-') or not re.fullmatch(r'sha256:[a-f0-9]{64}',app['image'])):raise ValueError('必须固定容器身份与镜像ID')
        if driver=='gateway':
            infra=registry.get('gateway',{})
            if (not re.fullmatch(r'tray-access-[a-z0-9-]+',infra.get('service',''))
                    or type(app.get('gatewayUID')) is not int or app['gatewayUID']<1000
                    or infra.get('image')!=app['image']
                    or not all(Path(infra.get(k,'')).is_absolute() for k in ['controlRoot','stateRoot'])):
                raise ValueError('共享入口缺少固定基础设施与独立用户')
            if any(other.get('driver')=='gateway' and other is not app and other.get('gatewayUID')==app['gatewayUID'] for other in registry['apps'].values()):raise ValueError('入口用户不能共用')
            for key in ['controlRoot','stateRoot']:
                control=Path(infra[key]).resolve()
                if control==resolved or control.is_relative_to(resolved):raise ValueError('基础设施控制目录不能位于app发布根内')
        for argument in app['command']:
            if not isinstance(argument,str) or any(c in argument for c in '\n\r\0'):raise ValueError('服务命令参数无效')
        if not any('{release}/' in argument for argument in app['command']):raise ValueError('服务必须来自本app发布目录')
        if app['kind'] not in {'proxy','static','pool'}:raise ValueError('运行类型无效')
    return registry


def headroom(root, extra=0, memory=False):
    if shutil.disk_usage(root).free < 2*1024**3+extra:raise ValueError('部署磁盘余量不足，保留空间给其他应用')
    info=Path('/proc/meminfo')
    if memory and info.is_file():
        available=next((int(row.split()[1])*1024 for row in info.read_text().splitlines() if row.startswith('MemAvailable:')),0)
        if available<512*1024**2:raise ValueError('可用内存不足，拒绝启动候选以保护其他应用')


def upload_slot(registry,app_id,size):
    if type(size) is not int or not 0<size<=544*1024**2:raise ValueError('上传大小超出单app发布限额')
    root=Path(registry['apps'][app_id]['root']);root.mkdir(parents=True,exist_ok=True)
    headroom(root,size)
    inbox=root/'incoming';inbox.mkdir(exist_ok=True,mode=0o700)
    if inbox.is_symlink():raise ValueError('上传目录不能是链接')
    path=inbox/(uuid4().hex+'.tgz')
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    return path


class Host:
    def __init__(self,registry):self.registry=registry
    def run(self,args,**kwargs):
        kwargs.setdefault('timeout',30)
        return subprocess.run(args,check=True,capture_output=True,**kwargs).stdout.decode().strip()
    def exists(self,name):
        return subprocess.run(['docker','inspect',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    def docker_identity(self,name):
        template='{"id":{{json .Id}},"pid":{{json .State.Pid}},"started":{{json .State.StartedAt}},"running":{{json .State.Running}},"restarts":{{json .RestartCount}},"image":{{json .Image}}}'
        try:return json.loads(self.run(['docker','inspect','--format',template,name]))
        except subprocess.CalledProcessError:return None
    def launch_identity(self,label):
        for line in self.run(['launchctl','list']).splitlines():
            parts=line.split()
            if len(parts)==3 and parts[2]==label:return {'pid':parts[0],'status':parts[1]}
        return None
    def gateway_paths(self,app):
        app_id=next(key for key,value in self.registry['apps'].items() if value['service']==app['service'])
        infra=self.registry['gateway']
        return Path(infra['controlRoot'])/(app_id+'.json'),Path(infra['stateRoot'])/(app_id+'.json')
    def gateway_identity(self,app):
        _,status=self.gateway_paths(app)
        try:
            data=json.loads(status.read_text())
            rows=self.run(['docker','top',self.registry['gateway']['service'],'-eo','pid,comm']).splitlines()[1:]
            pids=[int(row.split()[0]) for row in rows if row.split()[-1]==data['name']]
            pid=pids[0] if len(pids)==1 else None
            # Status alone is not sufficient: prove this is the worker's actual UID.
            if pid is not None and Path('/proc/'+str(pid)).stat().st_uid!=app['gatewayUID']:pid=None
            return {'id':data['generation'],'pid':pid,'running':bool(data['running'] and pid),
                    'release':data['release'],'config':data['config'],'uid':data['uid'],'image':app['image']}
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):return None
    def gateway_replace(self,app,value):
        control,_=self.gateway_paths(app)
        atomic(control,encoded(value));control.chmod(0o600)
        for _ in range(100):
            identity=self.gateway_identity(app)
            if identity and identity['id']==value['generation'] and identity['running']:return identity
            time.sleep(.2)
        raise RuntimeError('本app入口进程未启动；没有重启共享入口或其他app')
    def fingerprint(self,exclude=None):
        result={}
        for app_id,app in self.registry['apps'].items():
            if app_id==exclude:continue
            result[app_id]=(self.docker_identity(app['service']) if app['driver']=='docker' else
                            self.gateway_identity(app) if app['driver']=='gateway' else self.launch_identity(app['service']))
        if self.registry.get('gateway'):result['gateway-infrastructure']=self.docker_identity(self.registry['gateway']['service'])
        for name in self.registry.get('protectedDocker',[]):result['protected:'+name]=self.docker_identity(name)
        for label in self.registry.get('protectedLaunchd',[]):result['protected-launchd:'+label]=self.launch_identity(label)
        wanted=set(self.registry.get('protectedProcesses',[]))
        if wanted:
            processes={name:[] for name in wanted}
            for line in self.run(['ps','-axo','pid=,comm=']).splitlines():
                fields=line.strip().split(None,1)
                if len(fields)==2 and Path(fields[1]).name in wanted:processes[Path(fields[1]).name].append(fields[0])
            result['protected-processes']={name:sorted(pids) for name,pids in processes.items()}
        binary=self.registry.get('tailscale')
        if binary:
            result['serve']=json.loads(self.run([binary,'serve','status','--json']))
        remote=self.registry.get('peerRegistry')
        if remote:
            import shlex
            command=['python3',remote['tool'],'fingerprint','--registry',remote['path']]
            result['peerHost']=json.loads(self.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10',remote['ssh'],shlex.join(command)],timeout=20))
        return result
    def probes(self):
        values={}
        for probe in self.registry.get('probes',[]):
            args=['curl','--noproxy','*','--connect-timeout','2','--max-time','5','-sS','-o','/dev/null','-w','%{http_code}']
            if probe.get('resolve'):args+=['--resolve',probe['resolve']]
            args.append(probe['url'])
            result=subprocess.run(args,capture_output=True,text=True)
            values[probe['appId']]=result.stdout.strip() if result.returncode==0 else 'unreachable'
        return values
    def ready(self,port,attempts=30):
        for attempt in range(attempts):
            try:
                c=http.client.HTTPConnection('127.0.0.1',port,timeout=1)
                c.request('GET','/__tray/health');r=c.getresponse();body=json.loads(r.read());c.close()
                if r.status==200 and body.get('ok') is True:return True
            except (OSError,ValueError,http.client.HTTPException):pass
            time.sleep(.2)
        return False
    def backend_ready(self,target):
        for _ in range(30):
            result=subprocess.run(['curl','--noproxy','*','--max-time','2','-sS','-o','/dev/null','-w','%{http_code}',target['healthUrl']],capture_output=True,text=True)
            if result.returncode==0 and result.stdout in target.get('healthStatus',['200']):return True
            time.sleep(.2)
        return False
    def command(self,app,release,config):
        return [v.replace('{release}',str(release)).replace('{config}',str(config)) for v in app['command']]
    def start_container(self,app,name,release,config):
        root=Path(app['root']).resolve()
        if not Path(release).resolve().is_relative_to(root) or not Path(config).resolve().is_relative_to(root):raise ValueError('不能挂载其他app目录')
        # Bind only this app's private deployment root; no Docker socket, fleet
        # root, shared source tree, compose operation or mutable image tag.
        args=['docker','run','-d','--name',name,'--restart','unless-stopped','--network','host','--user','99:100',
              '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','256m','--cpus','0.5','--pids-limit','64',
              '--log-opt','max-size=2m','--log-opt','max-file=2','-v',str(root)+':'+str(root)+':ro','--pull','never',app['image']]
        self.run(args+self.command(app,release,config))
    def candidate(self,app,release,config,name):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            probe.bind(('127.0.0.1',app['candidatePort']))
        if app['driver'] in {'docker','gateway'}:
            try:self.start_container(app,name,release,config)
            except BaseException:
                if self.exists(name):self.run(['docker','rm','-f',name])
                raise
            return name
        log=Path(app['root'])/'logs';log.mkdir(exist_ok=True)
        with (log/'candidate.log').open('ab') as stream:
            return subprocess.Popen(self.command(app,release,config),stdout=stream,stderr=stream,start_new_session=True)
    def candidate_alive(self,app,candidate):
        if app['driver'] in {'docker','gateway'}:
            identity=self.docker_identity(candidate) or {}
            return bool(identity.get('running')) and self.owns_port(identity.get('pid'),app['candidatePort'])
        return candidate.poll() is None and self.owns_port(candidate.pid,app['candidatePort'])
    def active(self,app):
        if app['driver']=='gateway':
            identity=self.gateway_identity(app) or {}
            return bool(identity.get('running')) and self.owns_port(identity.get('pid'),app['port'])
        if app['driver']=='docker':
            identity=self.docker_identity(app['service']) or {}
            return bool(identity.get('running')) and self.owns_port(identity.get('pid'),app['port'])
        pid=(self.launch_identity(app['service']) or {}).get('pid','-')
        return pid!='-' and self.owns_port(pid,app['port'])
    def owns_port(self,pid,port):
        """Do not mistake another app's healthy listener for this candidate."""
        if not pid or not str(pid).isdigit():return False
        if Path('/proc/net/tcp').is_file():
            sockets=set()
            for table in ['/proc/net/tcp','/proc/net/tcp6']:
                if not Path(table).is_file():continue
                for row in Path(table).read_text().splitlines()[1:]:
                    fields=row.split()
                    if len(fields)>9 and fields[3]=='0A' and int(fields[1].split(':')[1],16)==port:sockets.add(fields[9])
            folder=Path('/proc/'+str(pid)+'/fd')
            if not folder.is_dir():return False
            for fd in folder.iterdir():
                try:
                    value=os.readlink(fd)
                    if value.startswith('socket:[') and value[8:-1] in sockets:return True
                except FileNotFoundError:pass
            return False
        result=subprocess.run(['lsof','-a','-p',str(pid),'-nP','-iTCP:'+str(port),'-sTCP:LISTEN','-t'],capture_output=True,text=True,timeout=5)
        return str(pid) in result.stdout.splitlines()
    def discard_candidate(self,app,candidate):
        if app['driver'] in {'docker','gateway'}:
            if self.exists(candidate):self.run(['docker','rm','-f',candidate])
        elif candidate.poll() is None:
            candidate.terminate()
            try:candidate.wait(timeout=5)
            except subprocess.TimeoutExpired:candidate.kill();candidate.wait()
    def cutover(self,app,release,config,transaction):
        if app['driver']=='gateway':
            control,_=self.gateway_paths(app)
            old=json.loads(control.read_text());before=self.gateway_identity(app)
            if not before:raise ValueError('未登记的入口进程；不能借更新执行基础设施迁移')
            value={'generation':transaction,'release':str(release),'config':str(config)}
            try:after=self.gateway_replace(app,value)
            except BaseException:
                self.gateway_replace(app,old);raise
            return {'driver':'gateway','oldDesired':old,'oldId':before['id'],'newId':after['id'],
                    'oldRelease':old['release'],'rollbackIsolated':True}
        if app['driver']=='docker':
            service=app['service'];backup=service+'-rollback-'+transaction
            before=self.docker_identity(service)
            if before is None:
                if not app.get('_firstInstall'):raise ValueError('目标服务不存在；首次登记需显式install')
                self.start_container(app,service,release,config)
                return {'driver':'docker','service':service,'backup':None,'oldId':None,'oldRelease':None,'rollbackIsolated':True,'newId':self.docker_identity(service)['id']}
            if app.get('_firstInstall'):raise ValueError('服务已存在，install拒绝覆盖')
            record={'driver':'docker','service':service,'backup':backup,'oldId':before['id']}
            binds=json.loads(self.run(['docker','inspect','--format','{{json .HostConfig.Binds}}',service]))
            record['rollbackIsolated']=binds==[app['root']+':'+app['root']+':ro']
            old_command=json.loads(self.run(['docker','inspect','--format','{{json .Config.Cmd}}',service]))
            record['oldRelease']=self.command_release(app,old_command)
            try:
                self.run(['docker','stop','--time','5',service])
                self.run(['docker','rename',service,backup])
                self.start_container(app,service,release,config)
                record['newId']=self.docker_identity(service)['id']
            except BaseException:
                if self.exists(backup):
                    if self.exists(service):self.run(['docker','rm','-f',service])
                    self.run(['docker','rename',backup,service])
                self.run(['docker','start',service]);raise
            return record
        path=Path(app['plist']);old=path.read_bytes();value=plistlib.loads(old)
        if value['Label']!=app['service']:raise ValueError('launchd身份不一致')
        updated=dict(value);updated['ProgramArguments']=self.command(app,release,config)
        updated.update(LowPriorityIO=True,Nice=10,SoftResourceLimits={'NumberOfFiles':512})
        old_release=self.command_release(app,value['ProgramArguments'])
        record={'driver':'launchd','oldPlist':old.decode(),'plist':str(path),'oldRelease':old_release,
                'rollbackIsolated':bool(old_release and Path(old_release).is_relative_to(Path(app['root'])))}
        self.launch_replace(app,plistlib.dumps(updated))
        return record
    def command_release(self,app,command):
        suffix=next(v.split('{release}',1)[1] for v in app['command'] if '{release}/' in v)
        return next((v[:-len(suffix)] for v in command if v.endswith(suffix)),None)
    def launch_replace(self,app,data):
        domain='gui/'+str(os.getuid());label=domain+'/'+app['service']
        self.run(['launchctl','bootout',label])
        for _ in range(30):
            if not self.launch_identity(app['service']):break
            time.sleep(.2)
        path=Path(app['plist']);old=path.read_bytes();atomic(path,data)
        for _ in range(30):
            result=subprocess.run(['launchctl','bootstrap',domain,str(path)],capture_output=True)
            if result.returncode==0:return
            time.sleep(.2)
        atomic(path,old)
        subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
        raise RuntimeError('手机服务注册失败，已尝试恢复原配置')
    def restore(self,app,record,transaction):
        if record['driver']=='gateway':
            control,_=self.gateway_paths(app)
            if json.loads(control.read_text())['generation']!=record['newId']:raise RuntimeError('入口已被其他部署修改，拒绝错误回退')
            self.gateway_replace(app,record['oldDesired'])
        elif record['driver']=='docker':
            service=app['service']
            current=self.docker_identity(service)
            if record['oldId'] is None:
                if not current or current['id']!=record['newId']:raise RuntimeError('首次安装实例身份变化')
                self.run(['docker','rm','-f',service]);return
            backup=self.docker_identity(record['backup'])
            if not current or not backup or current['id']!=record['newId'] or backup['id']!=record['oldId']:
                raise RuntimeError('服务已被其他部署修改，拒绝错误回退')
            self.run(['docker','stop','--time','5',service])
            self.run(['docker','rename',service,service+'-retired-'+transaction])
            self.run(['docker','rename',record['backup'],service]);self.run(['docker','start',service])
        else:self.launch_replace(app,record['oldPlist'].encode())


class Engine:
    def __init__(self,registry,host=None):
        self.registry=registry_check(registry);self.host=host or Host(registry)
    @contextmanager
    def lock(self):
        root=Path(self.registry['lockRoot']);root.mkdir(parents=True,exist_ok=True)
        with (root/'publish.lock').open('a') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            yield
    def unchanged(self,app_id,before,probes):
        if self.host.fingerprint(exclude=app_id)!=before:raise RuntimeError('其他应用/Tray/Serve的运行身份变化，发布未验收')
        now=self.host.probes()
        for peer,status in probes.items():
            if peer!=app_id and status=='200' and now.get(peer)!='200':raise RuntimeError('其他应用/Tray的访问检查失败')
        if probes.get(app_id)=='200' and now.get(app_id)!='200':raise RuntimeError('目标应用外部入口检查失败')
    def deploy(self,app_id,bundle,first_install=False):
        app=dict(self.registry['apps'][app_id],_firstInstall=first_install)
        if first_install and app['driver']!='docker':raise ValueError('launchd首次登记沿用单app安装器')
        root=Path(app['root']);root.mkdir(parents=True,exist_ok=True)
        if root.is_symlink():raise ValueError('部署根不能是链接')
        headroom(root)
        transaction=uuid4().hex[:12]
        releases=root/'releases';releases.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.candidate-',dir=releases) as temp:
            manifest=unpack(bundle,temp,app_id)
            release_id=hashlib.sha256(encoded(manifest)).hexdigest()[:24]
            release=releases/release_id
            if release.exists():
                for item in manifest['files']:
                    if sha(release/item['file'])!=item['sha256']:raise ValueError('已有发布内容被改写')
            else:shutil.copytree(temp,release)
        config=json.loads(Path(app['configTemplate']).read_text())
        if config.get('kind')!=app['kind'] or config['port']!=app['port']:raise ValueError('项目与主机配置不一致')
        if app['kind']=='static':config['root']=str(release/app.get('webRoot','web'))
        if app['kind']=='pool':config['assets']=str(release/app.get('webRoot','web'))
        configs=root/'configs';configs.mkdir(exist_ok=True)
        normal=configs/(release_id+'-'+transaction+'.json');atomic(normal,encoded(config))
        candidate_config=dict(config,port=app['candidatePort'])
        staging=configs/(release_id+'-'+transaction+'-candidate.json');atomic(staging,encoded(candidate_config))
        if app['driver'] in {'docker','gateway'}:
            for path in [root,*root.rglob('*')]:
                os.chown(path,99,app.get('gatewayUID',100))
                if path.is_dir():path.chmod(0o750)
                elif path in {normal,staging}:path.chmod(0o640)
        receipt={'schemaVersion':1,'appId':app_id,'version':manifest['version'],'release':str(release),'status':'staged','transaction':transaction}
        candidate=None;record=None
        with self.lock():
            before=self.host.fingerprint(exclude=app_id);probes=self.host.probes()
            try:
                headroom(root,memory=True)
                candidate=self.host.candidate(app,release,staging,app['service']+'-candidate-'+transaction)
                if not self.host.ready(app['candidatePort']) or not self.host.candidate_alive(app,candidate):raise RuntimeError('候选服务健康检查失败，原服务未切换')
                self.unchanged(app_id,before,probes)
                self.host.discard_candidate(app,candidate);candidate=None
                record=self.host.cutover(app,release,normal,transaction)
                previous=root/'current.json'
                if previous.is_file():
                    prior=json.loads(previous.read_text())
                    if prior.get('release')==record.get('oldRelease'):record['oldVersion']=prior.get('version')
                if not self.host.ready(app['port']) or not self.host.active(app):raise RuntimeError('切换后健康检查失败')
                self.unchanged(app_id,before,probes)
                receipt.update(status='deployed',rollback=record,peerIdentitiesUnchanged=True,peerAvailabilityPreserved=True)
                atomic(root/'current.json',encoded(receipt))
            except BaseException as error:
                if candidate is not None:self.host.discard_candidate(app,candidate)
                if record is not None:
                    self.host.restore(app,record,transaction)
                    if record.get('oldId','existing') is not None and not self.host.ready(app['port']):raise RuntimeError('目标服务自动回退未恢复，需人工处理') from error
                receipt.update(status='rejected' if record is None else 'rolled-back',error=type(error).__name__)
                atomic(root/('last-failure.json'),encoded(receipt))
                raise
        atomic(root/'history'/(transaction+'.json'),encoded(receipt))
        return receipt
    def rollback(self,app_id):
        app=self.registry['apps'][app_id];root=Path(app['root'])
        receipt=json.loads((root/'current.json').read_text())
        if receipt['appId']!=app_id or receipt['status']!='deployed':raise ValueError('没有可回退的发布')
        if receipt['rollback'].get('rollbackIsolated') is not True:raise ValueError('旧实例未通过独立挂载检查；请将旧版本重新打包为本app独立发布，不能恢复共享运行目录')
        transaction=uuid4().hex[:12]
        with self.lock():
            before=self.host.fingerprint(exclude=app_id);probes=self.host.probes()
            self.host.restore(app,receipt['rollback'],transaction)
            if receipt['rollback'].get('oldId','existing') is not None and not self.host.ready(app['port']):raise RuntimeError('目标回退健康检查失败')
            if receipt['rollback'].get('oldId','existing') is None:probes.pop(app_id,None)
            self.unchanged(app_id,before,probes)
            receipt.update(status='rolled-back',rollbackTransaction=transaction)
            receipt['attemptedRelease']=receipt['release'];receipt['release']=receipt['rollback'].get('oldRelease')
            receipt['version']=receipt['rollback'].get('oldVersion') or 'previous'
            atomic(root/'current.json',encoded(receipt))
        return receipt
    def image_update(self,app_id,component,image):
        """Existing app-owned Compose service only; never run compose down.

        Compose reads its existing private env internally. This tool never
        reads/prints env or credentials, and only emits a fixed image override.
        """
        app=self.registry['apps'][app_id]
        target=app.get('backends',{}).get(component)
        if not target or not re.fullmatch(r'sha256:[a-f0-9]{64}',image):raise ValueError('未登记的后端或镜像不是不可变ID')
        for path,expected in target['composeSha256'].items():
            if sha(path)!=expected:raise ValueError('Compose配置发生变化，先审查并更新本app登记')
        files=[]
        for path in target['composeFiles']:files+=['-f',path]
        base=['docker','compose','--project-name',target['project'],*files]
        # Abort if the resolved existing Compose configuration differs from the
        # running service. This catches missing private env-file/exports without
        # inspecting or printing any credentials.
        prior=Path(app['root'])/('backend-current-'+component+'.json')
        if prior.is_file():base+=['-f',json.loads(prior.read_text())['override']]
        running_hash=self.host.run(['docker','inspect','--format','{{index .Config.Labels "com.docker.compose.config-hash"}}',target['container']])
        resolved_hash=self.host.run(base+['config','--hash',target['service']]).split()[-1]
        if not running_hash or running_hash!=resolved_hash:raise ValueError('现行Compose配置与运行实例不一致，拒绝推测环境或覆盖部署')
        services=set(self.host.run(base+['config','--services']).splitlines())
        if not services or not services.issubset(set(target['ownedServices'])) or target['service'] not in services:
            raise ValueError('Compose含未登记或其他app的服务')
        if self.host.run(['docker','image','inspect','--format','{{.Id}}',image])!=image:raise ValueError('需要先在独立构建环境准备镜像')
        old=self.host.docker_identity(target['container'])
        if not old:raise ValueError('后端当前实例不存在')
        transaction=uuid4().hex[:12];root=Path(app['root'])/'backend-updates'/transaction;root.mkdir(parents=True)
        def replace(version):
            override=root/(version.split(':')[1]+'.json')
            atomic(override,encoded({'services':{target['service']:{'image':version,'pull_policy':'never',
                      'mem_limit':target['memory'],'cpus':target['cpus'],'pids_limit':target.get('pids',512)}}}))
            # Exact service selection + no-deps is intentional. No build, pull,
            # project-wide stop/restart, remove-orphans, volume or image prune.
            self.host.run(base+['-f',str(override),'up','-d','--no-deps','--no-build','--pull','never',target['service']])
            return override
        def peers():
            value=self.host.fingerprint();value.pop('protected:'+target['container'],None);return value
        record={'appId':app_id,'component':component,'oldImage':old['image'],'newImage':image,'status':'prepared'}
        with self.lock():
            before=peers();probes=self.host.probes()
            try:
                applied_override=replace(image)
                if (self.host.docker_identity(target['container']) or {}).get('image')!=image:raise RuntimeError('目标镜像未实际生效')
                if not self.host.backend_ready(target):raise RuntimeError('新后端健康检查失败')
                if peers()!=before:raise RuntimeError('其他组件身份变化')
                current_probes=self.host.probes()
                for peer,status in probes.items():
                    if peer!=app_id and status=='200' and current_probes.get(peer)!='200':raise RuntimeError('其他应用访问失败')
                record.update(status='deployed',peerIdentitiesUnchanged=True)
            except BaseException:
                restored_override=replace(old['image'])
                restored=(self.host.docker_identity(target['container']) or {}).get('image')==old['image'] and self.host.backend_ready(target)
                record['status']='rolled-back' if restored else 'rollback-failed'
                atomic(Path(app['root'])/('backend-current-'+component+'.json'),encoded({'override':str(restored_override),'image':old['image']}))
                atomic(root/'receipt.json',encoded(record))
                if not restored:raise RuntimeError('后端回退未恢复，其他应用没有被操作')
                raise
        atomic(Path(app['root'])/('backend-current-'+component+'.json'),encoded({'override':str(applied_override),'image':image}))
        atomic(root/'receipt.json',encoded(record));return record


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['pack','check','install','deploy','rollback','fingerprint','image-update','upload-slot'])
    parser.add_argument('--app');parser.add_argument('--source');parser.add_argument('--bundle');parser.add_argument('--version');parser.add_argument('--registry')
    parser.add_argument('--component');parser.add_argument('--image')
    parser.add_argument('--bytes',type=int)
    args=parser.parse_args()
    if args.command=='pack' and not all([args.app,args.source,args.bundle,args.version]):parser.error('pack需要--app/--source/--bundle/--version')
    if args.command in {'check','install','deploy'} and not all([args.app,args.bundle]):parser.error('需要--app与--bundle')
    if args.command not in {'pack','check'} and not args.registry:parser.error('需要--registry')
    if args.command=='pack':
        pack(args.app,args.source,args.bundle,args.version);print('已准备单app发布包；未部署');return
    if args.command=='check':
        with tempfile.TemporaryDirectory() as temp:unpack(args.bundle,temp,args.app)
        print('单app发布包SHA与范围检查通过');return
    registry=json.loads(Path(args.registry).read_text());registry_check(registry)
    if args.command=='upload-slot':print(json.dumps({'path':str(upload_slot(registry,args.app,args.bytes))}));return
    if args.command=='fingerprint':print(json.dumps(Host(registry).fingerprint(),sort_keys=True));return
    os.nice(5)
    engine=Engine(registry)
    if args.command=='image-update':receipt=engine.image_update(args.app,args.component,args.image)
    else:receipt=engine.deploy(args.app,args.bundle,args.command=='install') if args.command in {'install','deploy'} else engine.rollback(args.app)
    print(json.dumps({k:receipt[k] for k in ['appId','status','version','component'] if k in receipt},ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,RuntimeError,subprocess.SubprocessError) as error:
        raise SystemExit('隔离发布失败：'+str(error))
