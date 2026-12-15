const get = id => document.getElementById(id);
const navButtons = [...document.querySelectorAll('button[data-action]')];
const defaults = JSON.parse(get('initial').textContent);
let current = defaults;
let busy = false;

function showReport(next) {
  current = next;
  const {plan, scenario} = next;
  get('report').innerHTML = next.html;
  get('volume').value = scenario.volume;
  get('cost').value = scenario.cost;
  get('margin').value = Number((scenario.margin * 100).toFixed(6));
  get('mail').value = plan.mail;
  get('mail').querySelector('option[value=both]').disabled = plan.action === 'audience';
  get('splitLabel').hidden = plan.action !== 'audience';
  get('split').value = plan.action === 'audience' ? plan.split : 'history';
  get('goal').value = plan.goal;
  get('goal').disabled = plan.action === 'funnel';
  const policy = plan.action === 'targeting';
  get('modelNote').hidden = !policy;
  get('coverage').value = scenario.coverage;
  get('coverageLabel').hidden = !policy;
  for (const id of ['volume', 'mail', 'goal']) get(id).closest('label').hidden = policy;
  for (const button of navButtons) {
    const active = button.dataset.action === plan.action;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }
  get('message').hidden = true;
  get('download').disabled = false;
}

function message(text) {
  get('message').textContent = text;
  get('message').hidden = false;
}

async function analyze(plan, question = '') {
  if (busy || !get('settings').reportValidity()) return;
  busy = true;
  const pendingChanges = get('download').disabled;
  const scenario = {
    volume: Number(get('volume').value),
    coverage: Number(get('coverage').value),
    cost: Number(get('cost').value),
    margin: Number(get('margin').value) / 100
  };
  for (const el of document.querySelectorAll('aside, #ask')) el.inert = true;
  get('report').setAttribute('aria-busy', 'true');
  get('download').disabled = true;
  message(plan.action === 'targeting' || /uplift|qini|选人|覆盖/i.test(question)
    ? '正在比较十档预算。首次需训练模型并做 5,000 轮配对重抽样，后续复用结果…'
    : get('glm').checked && question ? '正在请求 GLM 规划。超时后将由本地接管…' : '正在核对实验分组、计算增量和区间…');
  try {
    const resp = await fetch('/api/analyze', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({plan, question, scenario, glm: get('glm').checked})
    });
    const data = await resp.json();
    if (!resp.ok) {
      message(data.error + ' 下方保留上次结果。');
      get('download').disabled = pendingChanges;
      return;
    }
    showReport(data);
    get('question').value = '';
  } catch {
    message('无法连接本地分析服务，请确认服务已启动。下方保留上次结果。');
    get('download').disabled = pendingChanges;
  } finally {
    busy = false;
    for (const el of document.querySelectorAll('aside, #ask')) el.inert = false;
    get('report').removeAttribute('aria-busy');
  }
}

function selectedPlan(action) {
  if (action === 'targeting') return {action, mail: 'women', split: 'all', goal: 'buyers'};
  const audience = action === 'audience';
  const mail = audience && get('mail').value === 'both' ? 'women' : get('mail').value;
  const leavingFixed = ['funnel', 'targeting'].includes(current.plan.action);
  if (current.plan.action === 'targeting' && action === 'evaluate') {
    return {action, mail: 'both', split: 'all', goal: 'profit'};
  }
  const goal = action === 'funnel' ? 'buyers' : leavingFixed ? 'profit' : get('goal').value;
  return {action, mail, split: audience ? get('split').value : 'all', goal};
}

for (const button of navButtons) {
  button.onclick = () => analyze(selectedPlan(button.dataset.action));
}
get('settings').onsubmit = event => {
  event.preventDefault();
  analyze(selectedPlan(current.plan.action));
};
get('settings').oninput = () => {
  get('download').disabled = true;
  message('条件已修改，点击「重新测算」更新结果。');
};
get('reset').onclick = () => {
  showReport(defaults);
  get('question').value = '';
};
get('ask').onsubmit = event => {
  event.preventDefault();
  const text = get('question').value.trim();
  if (text) analyze(selectedPlan(current.plan.action), text);
};
for (const button of document.querySelectorAll('.examples button')) {
  button.onclick = () => {
    get('question').value = button.textContent;
    get('ask').requestSubmit();
  };
}
get('glm').onchange = () => { get('modeHint').hidden = !get('glm').checked; };
get('download').onclick = () => {
  const file = new Blob(['\uFEFF' + current.markdown], {type: 'text/markdown;charset=utf-8'});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(file);
  link.download = '投放分析_' + current.plan.action + '_' + current.plan.mail + '.md';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
showReport(defaults);
