"use strict";
const $ = id => document.getElementById(id);
const buttons = selector => Array.from(document.querySelectorAll(selector));
const names = {key:"按键", led:"指示灯", oled:"显示屏"};
const examples = {key:"按键按下去没反应", led:"指示灯为什么不亮？", oled:"屏幕时钟和数据线接反了吗？"};
const local = "本地规则";
let config, state, report, exportData, busy = false, provider = "local", sessionKey = "", timer;

function node(type, text, cls) {
  const el = document.createElement(type);
  if (cls) el.className = cls;
  if (text != null) el.textContent = text;
  return el;
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => $("toast").hidden = true, 4200);
}
async function request(path, data) {
  const res = await fetch("/api/" + path, data === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json", "X-PinCheck":"1"}, body:JSON.stringify(data)
  });
  const result = await res.json();
  if (!res.ok) throw Error(result.error || "请求被拒绝，请刷新工作台。");
  return result;
}
function populate(id, entries, current) {
  $(id).replaceChildren(...entries.map(([v, label]) => new Option(label, v)));
  if (![...$(id).options].some(o => o.value === current)) $(id).add(new Option(current, current));
  $(id).value = current;
}
const active = () => config.projects[state.project];
function setup(project, kind, target) {
  const p = config.projects[project];
  state = {project, kind:kind || p.kind, target:target ?? p.target, variant:""};
  sync();
}
function sync() {
  const p = active();
  $("project").value = state.project;
  populate("target", [["","未指定"], ...p.targets.map(t => [t,t])], state.target);
  populate("variant", [["","原始接线"], ...p.variants.map(v => [v,v])], state.variant);
  $("vlabel").hidden = !p.variants.length;
  $("source").textContent = [p.source, state.variant || p.board, p.keil, "STM32F103C8T6"].join("   /   ");
  for (const button of buttons("[data-kind]")) {
    const k = button.dataset.kind;
    button.setAttribute("aria-pressed", state.kind === k);
    button.replaceChildren(names[k], node("small",p.refs[k]));
  }
}
function setBusy(value) {
  busy = value;
  buttons("main button,main select,#archive,#trial,#online,#offline").forEach(b => b.disabled = busy);
  $("export").disabled = busy || !exportData;
  $("check").lastChild.nodeValue = busy ? "核对中…" : "复查";
}
function line(style) {
  const trace = node("div", null, "trace " + style);
  trace.append(node("i"));
  if (style === "bad") trace.append(node("b","×"),node("i"));
  return trace;
}
const gpios = events => [...new Set(events.map(u => u.gpio))];
function chip(label, value, style="") {
  const box = node("div", null, "node " + style);
  box.append(node("span", label), node("b", value));
  return box;
}
function drawRoute(s, compact) {
  const row = node("div",null,"signal");
  const route = node("div",null,"route" + (compact ? " compact" : ""));
  route.append(chip(s.role + " 接线", s.gpio));
  for (const [label, group] of [["初始化", s.initialization], [report.check === "key" ? "代码读取" : "代码写入", s.actions]]) {
    const pins = gpios(group);
    const style = !pins.length || s.status === "待确认" ? "empty" : !pins.includes(s.gpio) ? "bad" : "";
    route.append(line(style), chip(label,pins.join(" / ") || "—",style));
  }
  row.append(route, node("div",s.path,"wire"));
  return row;
}
function title(r) {
  if (!r.target && r.issues.some(i => i.includes("编译目标"))) return "请选择生效的编译目标";
  const label = names[r.check];
  if (r.status === "待确认") return label + "还缺少核对依据";
  if (r.status === "一致") return label + "接线与代码一致";
  if (r.check === "oled") return "显示屏信号与代码不符";
  const s = r.signals[0], pins = gpios(s.actions);
  if (pins.length !== 1 || pins[0] === s.gpio) return label + "初始化与接线不符";
  return label + "接在 " + s.gpio + "，代码" + (r.check === "key" ? "读了 " : "写了 ") + pins[0];
}
function draw(r) {
  report = r;
  const box = $("result");
  box.replaceChildren();
  box.dataset.status = r.status;
  const head = node("div", null, "heading");
  const badge = node("span", null, "badge");
  badge.append(node("i", null, "dot"),r.status);
  head.append(badge,node("h1", title(r)));
  box.append(head);
  const map = node("div");
  map.id = "map";
  for (const s of r.signals) map.append(drawRoute(s, r.signals.length > 1));
  if (r.signals.length) box.append(map);
  const evidence = node("div");
  evidence.id = "evidence";
  const definitions = new Set(), seen = new Set();
  const more = node("details");
  const ops = {init:"初始化",read:"读取",write:"写入"};
  // 两线共用初始化时，让每种角色的首次写入都直接可见。
  for (const rest of [false,true]) {
    for (const s of r.signals) {
      const group = rest ? s.actions.slice(1) : [...s.initialization, ...s.actions.slice(0,1)];
      for (const u of group) {
        u.definitions.forEach(d => definitions.add(d));
        const id = [u.file, u.line, u.expression].join("/");
        if (seen.has(id)) continue;
        seen.add(id);
        const row = node("div", null, "evidence");
        const loc = node("div",null,"location");
        loc.append(node("strong",(r.signals.length > 1 && u.operation !== "init" ? s.role + " " : "") + ops[u.operation]),
                   node("b",u.file + ":" + u.line, u.operation !== "init" && s.status === "不一致" ? "diff" : ""));
        if (u.caller) loc.append(node("span", u.caller));
        row.append(loc, node("code", u.expression));
        (rest ? more : evidence).append(row);
      }
    }
  }
  if (seen.size) {
    evidence.prepend(node("h3","代码证据"));
    if (more.childElementCount) {
      more.prepend(node("summary","其余 " + more.childElementCount + " 处调用"));
      evidence.append(more);
    }
    if (definitions.size) {
      const detail = node("details");
      detail.id = "definitions";
      detail.append(node("summary","展开引脚定义（" + definitions.size + "）"),node("pre",[...definitions].join("\n")));
      detail.ontoggle = () => detail.firstChild.textContent = (detail.open ? "收起" : "展开") + "引脚定义（" + definitions.size + "）";
      evidence.append(detail);
    }
  }
  const issues = [...r.issues, ...r.signals.flatMap(s => s.issues)];
  if (seen.size || issues.length) box.append(evidence);
  if (issues.length && r.status === "待确认") box.append(node("div",issues.join("　"),"notice"));
  if (!r.target && active().targets.length) {
    for (const target of active().targets) {
      const b = node("button","检查 " + target,"plain border");
      b.onclick = () => changeTarget(target);
      evidence.append(b," ");
    }
  }
}
function post(text, mine=false, by="", trace=[]) {
  const row = node("div");
  if (by) row.append(node("div",by,"by"));
  if (trace.length) row.append(node("div", trace.join("  ›  "), "step"));
  row.append(node("div",text,mine ? "bubble mine" : "bubble"));
  $("chat").append(row);
  while ($("chat").children.length > 30) $("chat").firstChild.remove();
  $("chat").scrollTop = $("chat").scrollHeight;
  return row;
}
function quick(which) {
  $("quick").replaceChildren();
  const items = !which ? Object.values(examples) : [examples[state.kind], "证据在哪一行？", "下一步查什么？"];
  for (const prompt of items) {
    const b = node("button", prompt);
    b.onclick = () => run(prompt);
    $("quick").append(b);
  }
}
async function run(question="", reset=false) {
  if (busy) return;
  if (reset) $("chat").replaceChildren();
  if (question) post(question,true);
  const cloud = !!question && provider === "deepseek";
  const waiting = post(cloud ? "正在请求 DeepSeek 选择检查工具…" : "正在核对工程…");
  setBusy(true);
  try {
    const payload = {...state, question, provider:cloud ? "deepseek" : "local"};
    if (cloud) payload.key = sessionKey;
    const data = await request("check",payload);
    waiting.remove();
    state = data.state;
    sync();
    const by = [data.model,active().name,state.target || "未指定目标"].join(" · ");
    if (data.report) {
      exportData = {...data, source:active().source, board:state.variant || active().board, keil:active().keil};
      draw(data.report);
    }
    post(data.answer,false,by,data.trace);
    quick(data.report);
  } catch (err) {
    waiting.remove();
    if (!question) {
      report = exportData = null;
      $("result").replaceChildren(node("div","未能读取当前工程，请复查。","heading"));
    }
    post(err.message + (cloud ? " 可切回本地规则继续。" : ""),false,"本次检查未完成");
  } finally {
    setBusy(false);
  }
}
function changeTarget(target) {
  state.target = target;
  sync();
  return run();
}
function dialog(section) {
  for (const name of ["story","modes","guide"]) $(name).hidden = section !== name;
  $("modal").showModal();
}
function switchMode(cloud) {
  sessionKey = cloud ? $("secret").value || sessionKey : "";
  $("secret").value = "";
  provider = cloud ? "deepseek" : "local";
  $("mode").textContent = (cloud ? "DeepSeek" : local) + " ﹀";
  $("privacy").textContent = cloud ? "提问会发送关键词和引脚摘要，API 按量计费" : "当前仅在本机核对，不调用云端模型";
  $("modal").close();
}
function hasKey() {
  if (config.configured || sessionKey || $("secret").value) return true;
  $("trialResult").textContent = "尚未配置密钥。输入后可选择验证，或继续使用本地规则。";
  $("secret").focus();
  return false;
}
$("mode").onclick = () => {
  $("trialResult").textContent = "";
  $("modelLabel").textContent = "DeepSeek · " + config.model;
  $("secret").placeholder = sessionKey || config.configured ? "已配置，留空沿用当前密钥" : "在本机输入 DeepSeek API Key";
  dialog("modes");
};
$("offline").onclick = () => switchMode(false);
$("online").onclick = () => { if (hasKey()) switchMode(true); };
$("trial").onclick = async () => {
  if (!hasKey() || busy) return;
  setBusy(true);
  $("trialResult").textContent = "验证中，请等待三组调用完成…";
  try {
    const result = await request("trial",{key:$("secret").value || sessionKey});
    $("trialResult").textContent = result.cases.map(c => c.case + (c.passed ? " 通过" : " 未通过")).join("，") + "。已保存到 out/" + result.file;
  } catch (e) {
    $("trialResult").textContent = e.message;
  } finally {
    setBusy(false);
  }
};
$("modal").onclose = () => $("secret").value = "";
$("close").onclick = () => $("modal").close();
$("help").onclick = () => dialog("guide");
$("archive").onclick = async () => {
  const list = $("records");
  list.replaceChildren();
  try {
    const rows = await request("archive");
    rows.forEach((r,i) => {
      const b = node("button");
      b.append(node("span","K" + (i+1) + "  " + (r.target || "未指定")),
               node("span",r.status),node("span",r.signals[0].actions[0]?.gpio || "追问目标"));
      b.onclick = () => {
        $("modal").close();
        setup("key","key",r.target || "");
        run("",true);
      };
      list.append(b);
    });
    dialog("story");
  } catch (err) { toast("无法读取本地模型实测记录。"); }
};
$("export").onclick = () => {
  if (!exportData) return;
  const file = new Blob([JSON.stringify(exportData,null,2)],{type:"application/json"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = "PinCheck-" + state.project + "-" + state.kind + "-" + report.status + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),3000);
  toast("已导出本次检查的 JSON 报告");
};
$("project").onchange = e => {setup(e.target.value); run("",true);};
$("target").onchange = e => changeTarget(e.target.value);
$("variant").onchange = e => {state.variant=e.target.value; run();};
$("check").onclick = () => run();
$("clear").onclick = () => { $("chat").replaceChildren(); $("question").value=""; $("question").focus(); };
buttons("[data-kind]").forEach(b => b.onclick = () => {
  const kind = b.dataset.kind;
  if (state.project in names && state.project !== kind) setup(kind);
  else {state.kind=kind; sync();}
  run("",true);
});
$("form").onsubmit = e => {
  e.preventDefault();
  const text = $("question").value.trim();
  if (busy || !text) return;
  $("question").value = "";
  run(text);
};
$("question").onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("form").requestSubmit();
  }
};
async function start() {
  setBusy(true);
  try {
    config = await request("config");
    const keys = Object.keys(config.projects);
    populate("project", keys.map(k=>[k,config.projects[k].name]),keys[0]);
    setup(keys[0]);
    setBusy(false);
    await run();
  } catch (err) { toast("本机服务不可用，请重新启动 PinCheck。"); }
}
start();
