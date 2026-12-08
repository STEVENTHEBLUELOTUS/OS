"""Build the deep-training learning-curve page (self-contained HTML + inline SVG, hover, table view).

usage: python3 learning_curve_html.py OUT.html RUN1_DIR RUN2_DIR
Reference values (v4, E2, the teacher-gap floor) are read from each run's full_tests.json and the
V9.2.5 quality report path given by --e2 (mean of the two E2 seeds).
"""
import json, sys
from pathlib import Path

out, runs = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:4]]
e2 = json.loads(Path(sys.argv[sys.argv.index("--e2") + 1]).read_text()) if "--e2" in sys.argv else None
series = []
for r in runs:
    pts = [json.loads(l) for l in open(r / "curve.jsonl")]
    series.append({"name": "Seed " + r.name.split("_s")[-1],
                   "step": [p["step"] for p in pts],
                   "teacher": [round(p["teacher_euler_mse"] * 1e4, 5) for p in pts],
                   "fk": [round(p["mean_action_fk_rms_m"] * 100, 4) for p in pts],
                   "held": [round(p["held_out_fk_rms_m"] * 1000, 3) for p in pts]})
full = json.loads((runs[0] / "full_tests.json").read_text())
base = full["baseline"]["record"]
ref = {"v4": {"teacher": base["v92_gate"]["teacher_euler_mse"] * 1e4, "fk": base["per_action"]["_mean_fk_rms_m"] * 100,
              "held": base["v92_gate"]["held_out_performer_fk_rms_m"] * 1000},
       "floor": base["salsa_decomposition"]["teacher_gap_fk_rms_m"] * 1000}
if e2:
    ks = [k for k in e2["checkpoints"] if "E2_" in k]
    ref["E2"] = {"teacher": sum(e2["checkpoints"][k]["v92_gate"]["teacher_euler_mse"] for k in ks) / len(ks) * 1e4,
                 "fk": sum(e2["checkpoints"][k]["per_action"]["_mean_fk_rms_m"] for k in ks) / len(ks) * 100}
data = json.dumps({"series": series, "ref": ref})

html = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ENMD deep training: 50,000 steps, tested every 100</title>
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;--grid:#e9e9e9;
 --series-1:#257de0;--series-2:#f47230;--ref:#8a8a8a;font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
 background:var(--surface-1);color:var(--text-primary);max-width:980px;margin:0 auto;padding:24px}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#2c2c2c;--series-1:#338ced;--series-2:#e76624;--ref:#8a8a8a}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;
 --grid:#2c2c2c;--series-1:#338ced;--series-2:#e76624;--ref:#8a8a8a}
body{margin:0;background:var(--surface-1)}
h1{font-size:20px;margin:0 0 4px}p.sub{color:var(--text-secondary);margin:0 0 16px}
.legend{display:flex;gap:20px;margin:0 0 8px;color:var(--text-secondary)}.key{display:inline-flex;align-items:center;gap:8px}
.key i{display:inline-block;width:18px;height:2px;border-radius:1px}
.chart{position:relative;margin:4px 0 22px}.chart h2{font-size:15px;margin:0 0 2px}.chart .note{color:var(--text-secondary);margin:0 0 4px;font-size:13px}
svg{display:block;width:100%;height:auto;overflow:visible}
.axis text{fill:var(--text-secondary);font-size:12px}.grid line{stroke:var(--grid);stroke-width:1}
.reflab{fill:var(--text-secondary);font-size:12px}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--grid);
 border-radius:6px;padding:6px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.12);display:none;white-space:nowrap}
.tip b{font-weight:600}.tip .sw{display:inline-block;width:8px;height:8px;border-radius:4px;margin-right:6px}
details{margin-top:8px}table{border-collapse:collapse;font-size:12px;margin-top:8px}
th,td{padding:4px 10px;text-align:right;border-bottom:1px solid var(--grid)}th{color:var(--text-secondary);font-weight:500}
</style></head><body><div class="viz-root">
<h1>ENMD deep training: 50,000 steps, tested every 100</h1>
<p class="sub">Two seeds of the V9.2.6 deep run (E2 loss, cosine learning rate), warm-started from the default v4 checkpoint.
Each point is a test on fixed sets the network never trains on; step 0 is v4.</p>
<div class="legend"><span class="key"><i style="background:var(--series-1)"></i>Seed 926001</span>
<span class="key"><i style="background:var(--series-2)"></i>Seed 926002</span>
<span class="key"><i style="background:var(--ref);height:0;border-top:1px dashed var(--ref)"></i>Reference</span></div>
<div id="charts"></div>
<details><summary>Table view (every 2,500 steps)</summary><div id="table"></div></details>
</div>
<script>
const D = __DATA__;
const charts = [
 {key:"teacher", title:"Teacher error (Euler MSE, ×10⁻⁴)", note:"Lower is better. Fidelity to the motion teacher on 2,560 fixed rows.", unit:"×10⁻⁴", dec:3,
  refs:[["v4",D.ref.v4.teacher],["E2",D.ref.E2 && D.ref.E2.teacher]]},
 {key:"fk", title:"Mean joint-position error across the ten actions (cm)", note:"Lower is better. World-space error through the 65-joint template.", unit:"cm", dec:3,
  refs:[["v4",D.ref.v4.fk],["E2",D.ref.E2 && D.ref.E2.fk]]},
 {key:"held", title:"Held-out salsa dancers (mm)", note:"The training data itself sits at the floor; a perfect fit converges there.", unit:"mm", dec:2,
  refs:[["v4",D.ref.v4.held],["floor",D.ref.floor]]}];
const W=920,H=230,M={l:58,r:96,t:10,b:30};
function el(t,a,p){const e=document.createElementNS("http://www.w3.org/2000/svg",t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function nice(lo,hi,n){const s=(hi-lo)/n,m=Math.pow(10,Math.floor(Math.log10(s))),f=s/m,st=(f<1.5?1:f<3?2:f<7?5:10)*m;const a=[];for(let v=Math.ceil(lo/st)*st;v<=hi+1e-12;v+=st)a.push(+v.toFixed(10));return a}
const root=document.getElementById("charts");
charts.forEach(c=>{
 const box=document.createElement("div");box.className="chart";box.innerHTML=`<h2>${c.title}</h2><p class="note">${c.note}</p>`;root.appendChild(box);
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":c.title},box);
 const vals=D.series.flatMap(s=>s[c.key]).concat(c.refs.filter(r=>r[1]!=null).map(r=>r[1]));
 let lo=Math.min(...vals),hi=Math.max(...vals);const pad=(hi-lo)*0.06;lo-=pad;hi+=pad;
 const xmax=D.series[0].step[D.series[0].step.length-1];
 const X=v=>M.l+(v/xmax)*(W-M.l-M.r),Y=v=>M.t+(1-(v-lo)/(hi-lo))*(H-M.t-M.b);
 const g=el("g",{class:"grid"},svg),ax=el("g",{class:"axis"},svg);
 nice(lo,hi,4).forEach(v=>{el("line",{x1:M.l,x2:W-M.r,y1:Y(v),y2:Y(v)},g);const t=el("text",{x:M.l-8,y:Y(v)+4,"text-anchor":"end"},ax);t.textContent=v});
 [0,10000,20000,30000,40000,50000].forEach(v=>{const t=el("text",{x:X(v),y:H-8,"text-anchor":"middle"},ax);t.textContent=v===0?"0":(v/1000)+"k"});
 c.refs.forEach(([n,v])=>{if(v==null)return;el("line",{x1:M.l,x2:W-M.r,y1:Y(v),y2:Y(v),stroke:"var(--ref)","stroke-width":1,"stroke-dasharray":"4 4"},svg);
  const t=el("text",{x:W-M.r+6,y:Y(v)+4,class:"reflab"},svg);t.textContent=`${n} ${v.toFixed(c.dec)}`});
 D.series.forEach((s,i)=>{el("path",{d:s.step.map((x,j)=>(j?"L":"M")+X(x).toFixed(1)+","+Y(s[c.key][j]).toFixed(1)).join(""),fill:"none",
  stroke:`var(--series-${i+1})`,"stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"},svg)});
 const cross=el("line",{y1:M.t,y2:H-M.b,stroke:"var(--text-secondary)","stroke-width":1,visibility:"hidden"},svg);
 const dots=D.series.map((s,i)=>el("circle",{r:4,fill:`var(--series-${i+1})`,stroke:"var(--surface-1)","stroke-width":2,visibility:"hidden"},svg));
 const tip=document.createElement("div");tip.className="tip";box.appendChild(tip);
 const hit=el("rect",{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:"transparent"},svg);
 hit.addEventListener("mousemove",ev=>{const r=svg.getBoundingClientRect(),sx=(ev.clientX-r.left)*W/r.width;
  const st=Math.max(0,Math.min(xmax,(sx-M.l)/(W-M.l-M.r)*xmax));const j=Math.round(st/100);const x=X(D.series[0].step[j]);
  cross.setAttribute("x1",x);cross.setAttribute("x2",x);cross.setAttribute("visibility","visible");
  dots.forEach((d,i)=>{d.setAttribute("cx",x);d.setAttribute("cy",Y(D.series[i][c.key][j]));d.setAttribute("visibility","visible")});
  tip.innerHTML=`<b>Step ${D.series[0].step[j].toLocaleString()}</b><br>`+D.series.map((s,i)=>`<span class="sw" style="background:var(--series-${i+1})"></span>${s.name}: ${s[c.key][j].toFixed(c.dec)} ${c.unit}`).join("<br>");
  tip.style.display="block";const px=x*r.width/W;tip.style.left=Math.min(px+12,r.width-tip.offsetWidth-4)+"px";tip.style.top="70px"});
 hit.addEventListener("mouseleave",()=>{tip.style.display="none";cross.setAttribute("visibility","hidden");dots.forEach(d=>d.setAttribute("visibility","hidden"))});
});
const rows=D.series[0].step.map((s,j)=>[s,j]).filter(([s])=>s%2500===0);
let h="<table><tr><th>Step</th>"+D.series.map(s=>`<th>${s.name} teacher ×10⁻⁴</th><th>${s.name} action cm</th><th>${s.name} held-out mm</th>`).join("")+"</tr>";
rows.forEach(([s,j])=>{h+=`<tr><td>${s.toLocaleString()}</td>`+D.series.map(x=>`<td>${x.teacher[j].toFixed(3)}</td><td>${x.fk[j].toFixed(3)}</td><td>${x.held[j].toFixed(2)}</td>`).join("")+"</tr>"});
document.getElementById("table").innerHTML=h+"</table>";
</script></body></html>"""
out.write_text(html.replace("__DATA__", data))
print("wrote", out, len(series[0]["step"]), "points per series")
