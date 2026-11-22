export const projectLabels = Object.freeze({unknown:'未标记',development:'开发中',maintenance:'维护中',paused:'已暂停'});
export const environmentLabels = Object.freeze({unknown:'环境未标记',development:'开发环境',staging:'预发布环境',production:'正式环境'});
export const modeLabels = Object.freeze({local:'本机',personal:'个人设备',public:'公开入口'});
export const recordLabels = Object.freeze({unknown:'未核实',deployed:'已部署',running:'进程运行中',stopped:'进程已停止'});

export function repositoryURL(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash ? url.href : null;
  } catch { return null; }
}

export function launchURL(launch) {
  try {
    if (launch?.kind !== 'url') return null;
    const url = new URL(launch.value);
    return ['https:','http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

export function summarize(info) {
  const state = Object.hasOwn(projectLabels, info?.project?.state) ? info.project.state : 'unknown';
  const deployments = Array.isArray(info?.deployments) ? info.deployments.slice(0,16) : [];
  return {state,label:projectLabels[state],repository:info?.project?.repository ?? null,deployments,collectedAt:info?.collectedAt};
}

export function groupDeployments(apps, names) {
  const hosts = new Map();
  for (const [id, info] of Object.entries(apps)) {
    if (!Object.hasOwn(names,id)) continue;
    for (const deployment of summarize(info).deployments) {
      const host = typeof deployment.host === 'string' ? deployment.host : '未记录主机';
      if (!hosts.has(host)) hosts.set(host, []);
      hosts.get(host).push({id,name:names[id],deployment});
    }
  }
  return [...hosts].sort(([a],[b]) => a.localeCompare(b));
}
