"use strict";
const $ = id => document.getElementById(id);
const fields = ["start", "end", "device", "dailyStart", "dailyEnd", "threshold"];
let meta, current, currentParams, chartMetric = "temperature_c", queryVersion = 0, busyReport = false;
const metricNames = {temperature_c: ["溫度", "°C"], humidity_pct: ["相對濕度", "%RH"], illuminance_lux: ["亮度", "lx"]};
const format = (v, n = 1) => v === null || v === undefined ? "—" : Number(v).toLocaleString("zh-TW", {maximumFractionDigits:n,minimumFractionDigits:n});
function message(text = "") { $("notice").textContent = text; $("notice").hidden = !text; }
async function api(path, options = {}) {
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "操作失敗，請稍後重試");
  return result;
}
function post(path, data, raw = false) {
  return api(path, {method:"POST", headers:{"X-Gym-Request":"1", "Content-Type":raw ? "text/csv" : "application/json"}, body:raw ? data : JSON.stringify(data)});
}
function params() {
  return {start:$("start").value, end:$("end").value, device:$("device").value,
    daily_start:$("dailyStart").value, daily_end:$("dailyEnd").value, threshold:$("threshold").value};
}
function pending() {
  // 查詢進行中若再改條件，舊回應不得覆蓋新的選擇。
  queryVersion++;
  currentParams = null;
  $("reportDownloads").hidden = true;
  $("reportOutput").textContent = "查詢條件已變更，請先套用查詢。";
  $("reportStatus").textContent = "";
  ["downloadCsv", "downloadZip", "generateReport"].forEach(id => $(id).disabled = true);
}
function setMeta(data) {
  meta = data;
  $("sourceName").textContent = `${data.name} · ${data.count.toLocaleString()} 筆`;
  $("sourceBadge").textContent = data.simulated ? "模擬數據 DEMO" : "匯入資料";
  $("start").value = data.start.slice(0,16);
  const first = new Date(data.start);
  const oneDay = new Date(first.getTime() + 86400000);
  const endMs = Math.min(oneDay.getTime(), new Date(data.end).getTime());
  $("end").value = taipeiInput(endMs);
  $("device").replaceChildren(new Option("全部裝置", "all"), ...data.devices.map(d => new Option(d,d)));
  $("apiStatus").textContent = data.has_api_key ? `DeepSeek 已設定 · ${data.model}` : "DeepSeek 尚未設定金鑰；可先使用離線報告";
  $("dailyStart").value = $("dailyEnd").value = "";
}
function taipeiInput(ms) { return new Date(ms + 8 * 3600000).toISOString().slice(0,16); }
function drawChart() {
  const holder = $("chart");
  holder.replaceChildren();
  if (!current) return;
  const data = current.series, [name, unit] = metricNames[chartMetric];
  $("chartLegend").textContent = `${name} ${unit}`;
  const interval = (new Date(current.end_exclusive) - new Date(current.start)) <= 2*86400000 ? 15 : 60;
  $("chartHint").textContent = `每 ${interval} 分鐘平均 · 缺漏不補值`;
  const valid = data.filter(p => p[chartMetric] !== null);
  if (!valid.length) { holder.textContent = "此期間沒有有效數值"; return; }
  const W = 960, H = 235, left = 55, right = 15, top = 20, bottom = 37;
  const first = new Date(current.start).getTime(), end = new Date(current.end_exclusive).getTime();
  let min = Math.min(...valid.map(p => p[chartMetric])), max = Math.max(...valid.map(p => p[chartMetric]));
  const pad = Math.max((max-min)*.18, chartMetric === "illuminance_lux" ? 10 : .5);
  min = chartMetric === "illuminance_lux" ? Math.max(0,min-pad) : min-pad; max += pad;
  const x = t => left+(new Date(t).getTime()-first)/(end-first)*(W-left-right);
  const y = v => top+(max-v)/(max-min)*(H-top-bottom);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns,"svg");svg.setAttribute("viewBox",`0 0 ${W} ${H}`);svg.setAttribute("preserveAspectRatio","none");
  function el(tag, attrs, text) {const node = document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v));if(text!==undefined)node.textContent=text;svg.append(node);return node;}
  for(let i=0;i<=4;i++) {const v=min+(max-min)*i/4, py=y(v);el("line",{x1:left,x2:W-right,y1:py,y2:py,stroke:"#283441","stroke-dasharray":"3 5"});el("text",{x:left-12,y:py+4,fill:"#8f9eaf","font-size":11,"text-anchor":"end"},format(v,1));}
  for(let i=0;i<=4;i++) {const t=first+(end-first)*i/4;const text=taipeiInput(t);const label = end-first>2*86400000 ? text.slice(5,10) : text.slice(5,10)+" "+text.slice(11);el("text",{x:x(new Date(t)),y:H-8,fill:"#8f9eaf","font-size":11,"text-anchor":i===0?"start":i===4?"end":"middle"},label);}
  let segment = [], previousTime = null;
  function flush(){if(!segment.length)return;el("polyline",{points:segment.join(" "),fill:"none",stroke:"#a6e4ce","stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"});if(segment.length===1){const [cx,cy]=segment[0].split(",");el("circle",{cx,cy,r:3,fill:"#a6e4ce"});}segment=[];}
  data.forEach(p=>{const t=new Date(p.time).getTime();if(p[chartMetric]===null || (previousTime!==null && t-previousTime>interval*60000*1.1)){flush();}if(p[chartMetric]!==null){segment.push(`${Math.max(left,x(p.time))},${y(p[chartMetric])}`);}previousTime=t;});flush();
  holder.append(svg);
}
function display(result) {
  current = result.summary;
  const s = current;
  const mapping = [["temperature_c","temperatureValue","temperatureRange","°C"],["humidity_pct","humidityValue","humidityRange","%RH"],["illuminance_lux","lightValue","lightRange","lx"]];
  mapping.forEach(([name,valueId,rangeId,unit])=>{const m=s.metrics[name];$(valueId).replaceChildren(document.createTextNode(format(m.mean)));const small=document.createElement("small");small.textContent=unit;$(valueId).append(small);$(rangeId).textContent=`${format(m.min)} – ${format(m.max)} ${unit} · 缺漏 ${m.missing} 筆`;});
  $("coverageValue").textContent = `${format(s.coverage_pct)}%`;
  $("coverageDetail").textContent = `收到 ${s.observed_slots.toLocaleString()} / ${s.expected_slots.toLocaleString()} 個取樣格`;
  $("sampleLabel").textContent = `${s.sample_count.toLocaleString()} 筆紀錄 · ${s.devices.length} 台裝置`;
  $("missingLabel").textContent = `缺少 ${s.missing_slots.toLocaleString()} 個每分鐘取樣格`;
  $("periodLabel").textContent = `${s.start.slice(0,10)} → ${s.end_exclusive.slice(0,10)}`;
  $("brightValue").textContent = `${format(s.bright_pct)}%`;
  $("brightBar").style.width = `${s.bright_pct || 0}%`;
  $("brightDescription").textContent = `亮度 ≥ ${format(s.light_threshold_lux,0)} lx：${s.bright_samples.toLocaleString()} / ${s.valid_light_samples.toLocaleString()} 筆`;
  $("dataNote").textContent = `${s.source} · 環境變化可提供線索，實際使用情況仍需簽到紀錄核對。`;
  $("dataRows").replaceChildren(...result.preview.map(r=>{const tr=document.createElement("tr");[r.sampled_at.replace("T"," ").replace("+08:00",""),r.device_id,...["temperature_c","humidity_pct","illuminance_lux"].map(m=>format(r[m]))].forEach(value=>{const td=document.createElement("td");td.textContent=value;tr.append(td);});return tr;}));
  if(!s.sample_count){message("這個期間沒有資料，請調整查詢條件。");}
  $("reportOutput").textContent="這段期間已準備好。選擇報告模式後，按「生成使用報告」。";
  drawChart();
}
async function query(event) {
  if(event)event.preventDefault();
  pending();const version=++queryVersion;const p=params();message();$("queryButton").disabled=true;
  try {const result=await api("/api/query?"+new URLSearchParams(p));if(version!==queryVersion)return;currentParams=p;display(result);["downloadCsv","downloadZip","generateReport"].forEach(id=>$(id).disabled=!current.sample_count);const q=meta.quality;if(q.rejected_rows || q.duplicate_rows || q.invalid_cells){message(`匯入資料檢查：排除 ${q.rejected_rows} 列、重複 ${q.duplicate_rows} 列保留最後一筆、${q.invalid_cells} 個無效數值設為缺漏。`);}}
  catch(error){if(version===queryVersion)message(error.message);}
  finally{$("queryButton").disabled=false;}
}
fields.forEach(id=>$(id).addEventListener("input",pending));
$("queryForm").addEventListener("submit",query);
document.querySelectorAll("[data-range]").forEach(button=>button.addEventListener("click",()=>{const start=new Date(meta.start).getTime();const range=button.dataset.range;$("start").value=meta.start.slice(0,16);$("end").value=range==="all"?meta.end.slice(0,16):taipeiInput(Math.min(new Date(meta.end).getTime(),start+(range==="week"?7:1)*86400000));pending();query();}));
document.querySelectorAll("[data-metric]").forEach(button=>button.addEventListener("click",()=>{chartMetric=button.dataset.metric;document.querySelectorAll("[data-metric]").forEach(b=>b.classList.toggle("active",b===button));drawChart();}));
function download(path, extra={}) {if(!currentParams)return;const link=document.createElement("a");link.href=path+"?"+new URLSearchParams({...currentParams,...extra});link.download="";document.body.append(link);link.click();link.remove();}
$("downloadCsv").addEventListener("click",()=>download("/api/export.csv"));
$("downloadZip").addEventListener("click",()=>download("/api/partition.zip",{by:$("splitBy").value}));
$("generateReport").addEventListener("click",async()=>{
  if(!currentParams || busyReport)return;busyReport=true;const selected={...currentParams};const version=queryVersion;$("generateReport").disabled=true;$("reportDownloads").hidden=true;$("reportStatus").textContent="正在產生報告，DeepSeek 回應最多等待 60 秒…";message();
  try{const result=await post("/api/report",{...selected,use_ai:$("reportMode").value==="ai"});if(version!==queryVersion)return;$("reportOutput").textContent=result.markdown;$("reportStatus").textContent=`${result.mode==="deepseek"?"DeepSeek AI 報告":"離線規則報告"}${result.cached?" · 使用本次執行的快取":""} · ${result.generated_at}`;$("reportDownloads").hidden=false;$("downloadMd").href=`/api/reports/${result.id}.md`;$("downloadHtml").href=`/api/reports/${result.id}.html`;$("tokenUsage").textContent=result.usage.total_tokens?`本次 API 回傳用量：${result.usage.total_tokens} tokens`:"";if(result.warning)message(result.warning);}
  catch(error){message(error.message);$("reportStatus").textContent="報告產生失敗";}
  finally{busyReport=false;$("generateReport").disabled=!currentParams || !current?.sample_count;}
});
$("csvFile").addEventListener("change",async event=>{const file=event.target.files[0];if(!file)return;if(file.size>15*1024*1024){message("CSV 最大 15 MB");return;}pending();try{setMeta(await post("/api/upload",await file.arrayBuffer(),true));await query();}catch(error){message(error.message);}finally{event.target.value="";}});
$("resetDemo").addEventListener("click",async()=>{pending();try{setMeta(await post("/api/reset",{}));await query();}catch(error){message(error.message);}});
window.addEventListener("resize",drawChart);
(async()=>{pending();try{setMeta(await api("/api/meta"));await query();}catch(error){message(error.message);}})();
