import {summarize,groupDeployments,repositoryURL,launchURL,environmentLabels,modeLabels,recordLabels} from './catalog.mjs';

const cards = [...document.querySelectorAll('[data-app]')];
const names = Object.fromEntries(cards.map(card => [card.dataset.app,card.querySelector('h2').textContent]));
const views = document.getElementById('view-switch');
const overview = document.getElementById('deployment-groups');
const infoMessage = document.getElementById('information-message');
let loading=false;
const stateLabels = {online:'可访问',offline:'未连接',restricted:'需要授权',error:'服务异常',checking:'检测中',unknown:'未确认'};

function node(tag, text, className) {
  const value = document.createElement(tag);
  if (text !== undefined) value.textContent = text;
  if (className) value.className = className;
  return value;
}
function row(label, value) {
  const result = node('div',undefined,'information-row');
  result.append(node('dt',label),node('dd',value || '未记录'));
  return result;
}
function link(text, url) {
  const value = node('a',text,'information-link');
  value.href=url; value.rel='noreferrer';
  return value;
}
function dateLabel(value) {
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}) : '未记录';
}
function liveState(id, deployment) {
  const card = cards.find(card=>card.dataset.app===id);
  const result = node('span',undefined,'status deployment-status');
  // A Mac-native entrance is not evidence that a separate personal web entrance is online.
  if (launchURL(deployment.launch) === card?.href) {
    result.dataset.statusId=id;
    result.dataset.state=card.querySelector('.status').dataset.state;
  } else result.dataset.state='unknown';
  result.textContent=stateLabels[result.dataset.state] || stateLabels.unknown;
  return result;
}
function deploymentView(id, item) {
  const result=node('section',undefined,'deployment-item');
  const heading=node('div',undefined,'deployment-heading');
  heading.append(node('h4',item.name || '部署项'),liveState(id,item));
  result.append(heading);
  const route=node('p',undefined,'deployment-route');
  route.append(node('span',modeLabels[item.mode] || '范围未记录'),node('span','→','route-arrow'),node('strong',item.host || '未记录主机'));
  result.append(route);
  const definition=node('dl');
  definition.append(row('环境',environmentLabels[item.environment] || '环境未标记'),row('运行方式',item.runtime),
    row(item.component || '版本',item.version),row('部署提交',typeof item.sourceRevision==='string'?item.sourceRevision.slice(0,12):'未记录'),
    row('部署记录',recordLabels[item.recordState] || '未核实'));
  result.append(definition);
  const url=launchURL(item.launch);
  if (url && item.mode!=='local') result.append(link('打开此入口',url));
  else if (url) result.append(node('p','此入口需在 Mac 本机使用：'+url,'information-note'));
  else if (item.launch?.kind==='bundleID') result.append(node('p','Mac 原生应用 · '+item.launch.value,'information-note'));
  if (Array.isArray(item.dependencies)) result.append(node('p',item.dependencies.join(' · '),'information-note'));
  if (item.observedAt) result.append(node('p','部署资料核对：'+dateLabel(item.observedAt),'information-note'));
  return result;
}
function projectView(summary) {
  const result=node('section',undefined,'project-information');
  result.append(node('h3','项目与 Git'));
  const definition=node('dl');
  definition.append(row('开发状态',summary.label));
  const repo=summary.repository;
  if (repo) {
    definition.append(row('分支',repo.branch || (repo.revision ? '游离 HEAD' : '未读取')),
      row('提交',repo.revision ? repo.revision.slice(0,12) : '未记录'),
      row('本地修改',{clean:'无未提交修改',dirty:'有未提交修改',unavailable:'暂不可读取'}[repo.workingTree] || '未读取'));
  }
  result.append(definition);
  const url=repositoryURL(repo?.webURL);
  if (url) result.append(link('打开 Git 仓库 ↗',url));
  else result.append(node('p',repo ? '已关联本机仓库，目录仅在 Mac Tray 中显示。' : '尚未关联 Git 仓库。','information-note'));
  if (repo?.checkedAt) result.append(node('p','Git 快照：'+dateLabel(repo.checkedAt),'information-note'));
  result.append(node('p','开发状态由你标记；本地修改不等于线上正在运行开发版。','information-note'));
  return result;
}
function updateLiveStates() {
  for (const element of document.querySelectorAll('[data-status-id]')) {
    const card=cards.find(card=>card.dataset.app===element.dataset.statusId);
    const state=card?.querySelector('.status').dataset.state || 'unknown';
    if (element.dataset.state!==state) element.dataset.state=state;
    const text=stateLabels[state] || stateLabels.unknown;
    if (element.textContent!==text) element.textContent=text;
  }
}
function selectView() {
  const deployments=location.hash==='#deployments';
  document.getElementById('apps-view').hidden=deployments;
  document.getElementById('deployments-view').hidden=!deployments;
  for (const button of views.querySelectorAll('button')) button.setAttribute('aria-pressed',String((button.dataset.view==='deployments')===deployments));
}
async function load() {
  if (loading) return;
  loading=true;
  try {
    const response=await fetch('/app-information.json',{cache:'no-cache',credentials:'same-origin',signal:AbortSignal.timeout(8000)});
    if (!response.ok) throw new Error('catalog unavailable');
    const data=await response.json();
    if (data.schemaVersion!==1 || !data.apps || Array.isArray(data.apps)) throw new Error('invalid catalog');
    for (const card of cards) {
      const id=card.dataset.app;
      const info=summarize(data.apps[id]);
      const badge=document.querySelector(`[data-project-status="${id}"]`);
      badge.textContent='项目'+info.label; badge.dataset.projectState=info.state;
      const content=document.querySelector(`[data-app-information="${id}"]`);
      content.replaceChildren(projectView(info),node('h3','部署视图'));
      if (!info.deployments.length) content.append(node('p','尚未登记部署资料；应用入口仍可打开。','information-note'));
      else for (const item of info.deployments) content.append(deploymentView(id,item));
      content.append(node('p','Git 与部署资料为采集快照，线上提交未记录时不以本机 HEAD 代替。','information-note'));
    }
    overview.replaceChildren();
    for (const [host, deployments] of groupDeployments(data.apps,names)) {
      const section=node('section',undefined,'host-group');
      section.append(node('h3',host));
      for (const {id,name,deployment} of deployments) {
        const item=deploymentView(id,deployment);
        item.prepend(node('p',name+' · 项目'+summarize(data.apps[id]).label,'deployment-app-name'));
        section.append(item);
      }
      overview.append(section);
    }
    if (!overview.children.length) overview.append(node('p','部署资料尚未登记。','information-note'));
    infoMessage.textContent='开发状态与部署环境分开记录。Git 是 Mac 工作区快照；入口状态每 20 秒检测。';
    updateLiveStates();
  } catch {
    infoMessage.textContent='资料暂不可读取，应用入口仍可使用。';
    for (const badge of document.querySelectorAll('[data-project-status]')) {
      badge.dataset.projectState='unknown'; badge.textContent='项目状态未确认';
    }
    for (const element of document.querySelectorAll('[data-app-information]')) element.textContent='暂时无法读取资料，请刷新后重试。';
    overview.replaceChildren(node('p','部署资料暂不可读取，请刷新后重试。','information-note'));
  } finally { loading=false; }
}
views.hidden=false;
views.addEventListener('click',event=>{
  const button=event.target.closest('button[data-view]');
  if (button) location.hash=button.dataset.view==='deployments' ? 'deployments' : 'apps';
});
window.addEventListener('hashchange',selectView);
document.getElementById('refresh').addEventListener('click',()=>load());
selectView();
new MutationObserver(updateLiveStates).observe(document.getElementById('apps-view'),{subtree:true,attributes:true,attributeFilter:['data-state']});
load();
