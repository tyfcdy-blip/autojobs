// 隔离真实中台：账号页面、个人任务归属和MCP权限；不记录密码、令牌或trace。
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');
const {chromium, expect} = createRequire(path.resolve(__dirname, '../../apps/frontend/package.json'))('@playwright/test');

async function main() {
  const runtime = JSON.parse(fs.readFileSync(process.env.AUTOJOBS_ACCOUNT_UI_RUNTIME, 'utf8'));
  const browser = await chromium.launch({headless:true, channel:'msedge'});
  const origin = new URL(runtime.url).origin;
  const checks = [];
  const errors = [];
  async function login(username, password) {
    const context = await browser.newContext({ignoreHTTPSErrors:true, viewport:{width:1440,height:1000}});
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.name));
    await page.goto(runtime.url);
    await page.getByLabel('账号', {exact:true}).fill(username);
    await page.getByLabel('密码', {exact:true}).fill(password);
    await page.getByRole('button', {name:'登录',exact:true}).click();
    await expect(page.getByRole('button', {name:'退出登录',exact:true})).toBeVisible();
    return page;
  }
  async function api(page, method, suffix, body, expected=200) {
    const session = await page.request.get(runtime.url+'api/auth/session');
    const sessionBody = await session.json();
    const response = await page.request.fetch(runtime.url+'api/'+suffix, {
      method, headers:{Origin:origin, 'X-CSRF-Token':sessionBody.csrf_token},
      ...(body === undefined ? {} : {data:body}),
    });
    if (response.status() !== expected) throw new Error(`API ${method} ${suffix} HTTP ${response.status()}`);
    return expected === 204 ? null : response.json();
  }
  async function rpc(page, secret, name, args={}, denied=false) {
    const response=await page.request.post(runtime.url+'api/mcp/', {
      headers:{Origin:origin,Authorization:'Bearer '+secret,Accept:'application/json, text/event-stream','MCP-Protocol-Version':'2025-06-18'},
      data:{jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'autojobs_'+name,arguments:args}},
    });
    if (response.status()!==200) throw new Error('MCP_HTTP_'+response.status());
    const result=(await response.json()).result;
    if (Boolean(result.isError)!==denied) throw new Error('MCP_TOOL_OUTCOME_'+name);
    return result.structuredContent;
  }
  async function createAccount(page, username) {
    await page.getByRole('button',{name:'新增账号',exact:true}).click();
    const dialog=page.getByRole('dialog');
    await dialog.getByLabel('账号',{exact:true}).fill(username);
    await dialog.getByLabel('初始密码',{exact:true}).fill(runtime.password);
    await dialog.getByLabel('确认初始密码',{exact:true}).fill(runtime.password);
    await dialog.getByLabel('账号角色',{exact:true}).selectOption('member');
    await dialog.getByRole('button',{name:'创建账号',exact:true}).click();
    await expect(page.getByRole('row').filter({hasText:username})).toBeVisible();
  }
  async function browserToken(page, profile='operator') {
    await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:/MCP 接入/}).click();
    await page.getByRole('button',{name:'生成令牌',exact:true}).click();
    const dialog=page.getByRole('dialog');
    await dialog.getByLabel('名称 / 用途').fill('隔离账号验收');
    await dialog.getByLabel('操作权限').selectOption(profile);
    if(profile==='operator') await expect(dialog.locator('option[value="admin"]')).toHaveCount(0);
    await dialog.getByRole('button',{name:'生成令牌',exact:true}).click();
    await expect(page.locator('#mcp-secret')).toHaveAttribute('type','password');
    const secret=await page.locator('#mcp-secret').inputValue();
    await page.getByRole('button',{name:'已保存，关闭'}).click();
    return secret;
  }
  try {
    const admin=await login(runtime.username,runtime.password);
    await admin.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:/账号管理/}).click();
    await createAccount(admin,'scope_alice');
    await createAccount(admin,'scope_bob');
    checks.push('管理员网页新增两个成员');
    const accounts=(await api(admin,'GET','accounts?page_size=100')).items;
    const alice=accounts.find(x=>x.username==='scope_alice');
    const bob=accounts.find(x=>x.username==='scope_bob');
    const paired=await api(admin,'POST','devices/pairing-codes',{name:'隔离归属执行电脑'},201);
    const registered=await admin.request.post(runtime.url+'api/agent/register',{headers:{Origin:origin},data:{pairing_code:paired.code,machine:{hostname:'isolated-scope',os_version:'Windows 11',python_version:'3.12.7',agent_version:'1.1.0'}}});
    if(registered.status()!==201 && registered.status()!==200) throw new Error('PAIR_FAILED');
    const device=(await registered.json()).device_id;
    const configuration=name=>({name,device_id:device,python:'C:\\Python312\\python.exe',queue_timeout_seconds:120});
    const a=await login('scope_alice',runtime.password);
    const b=await login('scope_bob',runtime.password);
    await expect(a.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:/账号管理/})).toHaveCount(0);
    await expect(a.getByRole('button',{name:'添加执行电脑',exact:true})).toHaveCount(0);
    const manual=await api(a,'POST','tasks',configuration('Alice网页任务'),201);
    const other=await api(b,'POST','tasks',configuration('Bob网页任务'),201);
    expect(manual.created_by).toBe(alice.id);
    expect(other.created_by).toBe(bob.id);
    const personal=await browserToken(a);
    const deployed=await rpc(a,personal,'create_task',{configuration:configuration('Alice令牌任务')});
    expect(deployed.created_by).toBe(alice.id);
    expect((await rpc(a,personal,'list_tasks')).total).toBe(2);
    await rpc(a,personal,'get_task',{task_id:other.id},true);
    const replacement=await api(a,'POST','mcp-tokens',{name:'同账号第二枚',profile:'operator'},201);
    expect((await rpc(a,replacement.token,'get_task',{task_id:manual.id})).created_by).toBe(alice.id);
    const ownRead=await api(a,'POST','mcp-tokens',{name:'个人只读',profile:'readonly'},201);
    expect((await rpc(a,ownRead.token,'list_tasks')).total).toBe(2);
    await rpc(a,ownRead.token,'create_task',{configuration:configuration('不能创建')},true);
    checks.push('网页与MCP同账号归属、多令牌继承、跨账号拒绝及只读拒写');
    await a.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:/任务管理/}).click();
    await expect(a.getByRole('row').filter({hasText:'Alice网页任务'})).toBeVisible();
    await expect(a.getByRole('row').filter({hasText:'Alice令牌任务'})).toBeVisible();
    await expect(a.getByRole('row').filter({hasText:'Bob网页任务'})).toHaveCount(0);
    await a.screenshot({path:path.join(runtime.evidence,'member-tasks.png'),fullPage:true});
    const adminPersonal=await api(admin,'POST','mcp-tokens',{name:'管理员个人',profile:'operator'},201);
    await rpc(admin,adminPersonal.token,'get_task',{task_id:other.id},true);
    const platformRead=await api(admin,'POST','mcp-tokens',{name:'平台只读',profile:'readonly',data_scope:'platform'},201);
    expect((await rpc(admin,platformRead.token,'list_tasks')).total).toBe(3);
    await rpc(admin,platformRead.token,'create_task',{configuration:configuration('平台只读不能创建')},true);
    const platform=await api(admin,'POST','mcp-tokens',{name:'平台管理员',profile:'admin'},201);
    expect((await rpc(admin,platform.token,'get_task',{task_id:other.id})).created_by).toBe(bob.id);
    checks.push('管理员个人范围不越权、平台只读与平台管理区分');
    await admin.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:/账号管理/}).click();
    await admin.getByRole('row').filter({hasText:'scope_alice'}).getByRole('button',{name:'重置密码',exact:true}).click();
    const newPassword=runtime.password+'-reset';
    await admin.getByRole('dialog').getByLabel('新密码',{exact:true}).fill(newPassword);
    await admin.getByRole('dialog').getByLabel('确认新密码',{exact:true}).fill(newPassword);
    await admin.getByRole('dialog').getByRole('button',{name:'确认重置密码',exact:true}).click();
    await expect(admin.getByRole('dialog')).toHaveCount(0);
    expect((await a.request.get(runtime.url+'api/auth/session')).status()).toBe(401);
    const tokenAfterReset=await a.request.post(runtime.url+'api/mcp/',{headers:{Authorization:'Bearer '+personal,Accept:'application/json, text/event-stream'},data:{jsonrpc:'2.0',id:1,method:'tools/list',params:{}}});
    expect(tokenAfterReset.status()).toBe(401);
    const aNew=await login('scope_alice',newPassword);
    expect((await api(aNew,'GET','tasks')).total).toBe(2);
    checks.push('网页重置密码撤销会话令牌且保留任务');
    await admin.getByRole('row').filter({hasText:'scope_bob'}).getByRole('button',{name:'编辑权限',exact:true}).click();
    await admin.getByRole('dialog').getByLabel('账号状态',{exact:true}).selectOption('false');
    await admin.getByRole('dialog').getByRole('button',{name:'确认保存',exact:true}).click();
    await expect(admin.getByRole('row').filter({hasText:'scope_bob'})).toContainText('停用');
    expect((await b.request.get(runtime.url+'api/auth/session')).status()).toBe(401);
    expect((await api(admin,'GET','tasks')).total).toBe(3);
    checks.push('网页停用账号撤销会话且不删除任务');
    await admin.screenshot({path:path.join(runtime.evidence,'account-management.png'),fullPage:true});
    await admin.setViewportSize({width:390,height:844});
    if(await admin.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)) throw new Error('ACCOUNT_MOBILE_OVERFLOW');
    await admin.screenshot({path:path.join(runtime.evidence,'account-management-mobile.png'),fullPage:true});
    expect(errors).toEqual([]);
    console.log(JSON.stringify({passed:true,checks,page_errors:errors,browser:'headless Edge',real_http:true}));
  } finally { await browser.close(); }
}
main().catch(error=>{console.error('ACCOUNT_UI_FAILED:',String(error.message).replace(/ajm_[A-Za-z0-9_-]{43}/g,'[redacted]').slice(0,1600));process.exitCode=1;});
