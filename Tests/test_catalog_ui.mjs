import {test} from 'node:test';
import assert from 'node:assert/strict';
import {groupDeployments,summarize,repositoryURL,launchURL} from '../assets/personal/portal/catalog.mjs';

test('project lifecycle never follows dirty Git or deployment environment',()=>{
  const info=summarize({project:{state:'maintenance',repository:{workingTree:'dirty'}},deployments:[{environment:'development'}]});
  assert.equal(info.label,'维护中');
  assert.equal(summarize({project:{state:'development'},deployments:[{environment:'production'}]}).label,'开发中');
  assert.equal(summarize({project:{repository:{workingTree:'dirty'}}}).label,'未标记');
});
test('Git links cannot execute scripts or leak URL credentials',()=>{
  for(const value of ['javascript:alert(1)','http://example.test/repo','https://token@example.test/repo','https://example.test/repo?token=secret','https://example.test/repo#token']) assert.equal(repositoryURL(value),null);
  assert.equal(repositoryURL('https://github.com/owner/repo'),'https://github.com/owner/repo');
  assert.equal(launchURL({kind:'bundleID',value:'local.native'}),null);
  assert.equal(launchURL({kind:'url',value:'javascript:alert(1)'}),null);
});
test('deployment view groups actual records by host without inventing instances',()=>{
  const grouped=groupDeployments({'local.a':{deployments:[{host:'Ray'},{host:'Mac'}]},'local.b':{deployments:[{host:'Ray'}]},'unregistered':{deployments:[{host:'Unknown'}]}},{'local.a':'A','local.b':'B'});
  assert.deepEqual(grouped.map(([host,rows])=>[host,rows.length]),[['Mac',1],['Ray',2]]);
  assert.equal(summarize({}).deployments.length,0);
});
