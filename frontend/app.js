let CURRENT_DATA = null;
let CURRENT_STATE = {};

const fmtInt = (n) => Number(n || 0).toLocaleString("en-IN");
const fmtINR = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

async function postJson(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.json();
}

function renderStateStrip(state) {
  const bar = document.getElementById("activeStateBar");
  const tags = [
    `Budget: ${fmtINR(state.budget_inr)}`,
    `Niche: ${state.target_niche}`,
    `Risk λ: ${state.risk_aversion}`,
    `Cap: ${Math.round((state.max_budget_share || 0.4) * 100)}%`,
  ];
  if (state.min_trust > 0) tags.push(`Min Trust ≥ ${state.min_trust}`);
  if (state.exclude_ad_fatigue) tags.push("No Ad Fatigue");
  if (state.avoid_fading) tags.push("No Fading");
  if ((state.force_include || []).length) tags.push(`Forced: ${state.force_include.join(",")}`);
  if ((state.exclude || []).length) tags.push(`Excluded: ${state.exclude.join(",")}`);
  bar.innerHTML = tags.map((t) => `<span class="tag">${t}</span>`).join("");
  document.getElementById("compilerPill").textContent = state.compiler_mode || "Engine Active";
}

function renderKPIs(data) {
  const plan = data.plan;
  const mc = data.monte_carlo || {};
  document.getElementById("kpiQ50").textContent = fmtInt(plan.expected_views_q50);
  document.getElementById("kpiBand").textContent = `80% CQR: ${fmtInt(plan.expected_views_low80)} – ${fmtInt(plan.expected_views_high80)}`;
  document.getElementById("kpiVar95").textContent = fmtInt(mc.var_95_floor);
  document.getElementById("kpiProb").textContent = `${mc.target_hit_prob_pct ?? "—"}%`;
  document.getElementById("kpiTarget").textContent = `Target: ${fmtInt(mc.target_views)} views`;
  document.getElementById("kpiSpend").textContent = `${fmtINR(plan.spent_inr)} / ${fmtINR(plan.budget_inr)}`;
  document.getElementById("kpiSolve").textContent = `MILP solve: ${data.solve_ms} ms`;
}

function renderPareto(frontier, activeRisk) {
  const svg = document.getElementById("paretoSvg");
  if (!frontier || !frontier.length) {
    svg.innerHTML = "";
    return;
  }
  const w = 520, h = 220, padL = 54, padR = 24, padT = 22, padB = 34;
  const xs = frontier.map((d) => d.expected_views_low80);
  const ys = frontier.map((d) => d.expected_views_q50);
  const minX = Math.min(...xs) * 0.92, maxX = Math.max(...xs) * 1.05 || 1;
  const minY = Math.min(...ys) * 0.92, maxY = Math.max(...ys) * 1.05 || 1;

  const sx = (v) => padL + ((v - minX) / Math.max(maxX - minX, 1)) * (w - padL - padR);
  const sy = (v) => h - padB - ((v - minY) / Math.max(maxY - minY, 1)) * (h - padT - padB);

  const pts = frontier.map((d) => `${sx(d.expected_views_low80).toFixed(1)},${sy(d.expected_views_q50).toFixed(1)}`).join(" ");
  let html = `<polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${pts}" />`;

  frontier.forEach((d) => {
    const cx = sx(d.expected_views_low80);
    const cy = sy(d.expected_views_q50);
    const isSel = Math.abs(d.risk_aversion - activeRisk) < 0.04;
    html += `<circle cx="${cx}" cy="${cy}" r="${isSel ? 7 : 5}" fill="${isSel ? "#22c55e" : "#38bdf8"}" stroke="#090d16" stroke-width="2" style="cursor:pointer" data-lam="${d.risk_aversion}"><title>${d.label} (λ=${d.risk_aversion}): Floor ${fmtInt(d.expected_views_low80)}, Q50 ${fmtInt(d.expected_views_q50)}</title></circle>`;
  });
  html += `<text x="${w / 2}" y="${h - 8}" fill="#8fa2bf" font-size="11" text-anchor="middle">Estimated 80% CQR Lower Bound (Low80) →</text>`;
  svg.innerHTML = html;

  svg.querySelectorAll("circle[data-lam]").forEach((el) => {
    el.addEventListener("click", async () => {
      const lam = parseFloat(el.getAttribute("data-lam"));
      const resp = await postJson("/api/plan", { ...CURRENT_STATE, use_goal_parser: false, risk_aversion: lam });
      if (!resp.error) applyResponse(resp);
    });
  });

  const cur = frontier.find((d) => Math.abs(d.risk_aversion - activeRisk) < 0.04) || frontier[0];
  document.getElementById("paretoLegend").textContent = `Selected: ${cur.label} (λ=${cur.risk_aversion}) · Floor ${fmtInt(cur.expected_views_low80)} · Q50 ${fmtInt(cur.expected_views_q50)}`;
}

function renderHistogram(mc) {
  const box = document.getElementById("mcBars");
  const hist = (mc && mc.histogram) || [];
  if (!hist.length) {
    box.innerHTML = "";
    return;
  }
  const maxC = Math.max(...hist.map((b) => b.count), 1);
  box.innerHTML = hist
    .map((b) => {
      const pct = Math.max(6, Math.round((b.count / maxC) * 100));
      return `<div class="hist-bar" style="height:${pct}%" title="${fmtInt(b.from_views)} – ${fmtInt(b.to_views)}: ${b.count} runs"></div>`;
    })
    .join("");
}

function renderPicks(plan) {
  const picks = plan.picks || [];
  document.getElementById("picksMeta").textContent = `${picks.length} creators · ${plan.total_posts} posts · Sim CPM ${fmtINR(plan.effective_cpm_inr_simulated)}`;
  document.getElementById("picksBody").innerHTML = picks
    .map(
      (p) => `<tr>
        <td><strong>${p.creator_id}</strong><br><span class="muted">${p.subscriber_tier}</span></td>
        <td>${p.primary_niche}</td>
        <td>${p.posts}${p.pilot_capped ? " <span class='tag'>Pilot 1</span>" : ""}</td>
        <td>${fmtINR(p.total_cost_inr)}<br><span class="muted">${p.budget_share_pct}%</span></td>
        <td>${fmtInt(p.pred_views_q50)}</td>
        <td>${fmtInt(p.pred_views_low80)} – ${fmtInt(p.pred_views_high80)}</td>
        <td>${p.trust_factor.toFixed(2)}</td>
        <td class="muted">${p.trend_stage} (${p.trend_multiplier}x) · ${p.conflict_resolution}</td>
      </tr>`
    )
    .join("");
}

function renderChips(chips) {
  const row = document.getElementById("chipRow");
  row.innerHTML = (chips || [])
    .map((c) => `<button type="button" class="chip" data-q="${c}">${c}</button>`)
    .join("");
  row.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("pushInput").value = btn.getAttribute("data-q");
      document.getElementById("pushForm").requestSubmit();
    });
  });
}

function applyResponse(data) {
  CURRENT_DATA = data;
  CURRENT_STATE = data.state || {};
  renderStateStrip(CURRENT_STATE);
  renderKPIs(data);
  renderPareto(data.pareto_frontier, CURRENT_STATE.risk_aversion ?? 0.35);
  renderHistogram(data.monte_carlo);
  renderPicks(data.plan);
  renderChips(data.suggested_pushbacks);
}

function renderAudit(boot) {
  const threeBox = document.getElementById("threeWayBox");
  threeBox.innerHTML = `<p class="muted" style="margin-bottom:8px">Source: <code>eval/v4_part2_results.json</code> &amp; <code>eval/v4_part3_results.json</code> (v4 locked blind holdout 2026-10-29 to 2026-12-23, 402 creators, 7 niches, cap=40%, simulated prices).</p>
    <table>
      <thead><tr><th>Comparison (21 runs)</th><th>W / T / L</th><th>Median Ratio [95% CI]</th><th>p10</th><th>Worst Case</th></tr></thead>
      <tbody>
        <tr><td>Full vs Most-Followed</td><td>21 / 0 / 0</td><td>4.024x [2.133, 5.980]</td><td>1.566x</td><td>1.275x</td></tr>
        <tr><td>Full vs Greedy Med Views/Price</td><td>17 / 0 / 4</td><td>1.059x [1.023, 1.166]</td><td>0.977x</td><td>0.724x</td></tr>
        <tr><td>ML+MILP (no A2/A3) vs Greedy</td><td>17 / 0 / 4</td><td>1.096x [1.052, 1.246]</td><td>0.879x</td><td>0.648x</td></tr>
        <tr><td>Full vs ML+MILP (no A2/A3)</td><td>7 / 3 / 11</td><td>0.982x [0.933, 1.021]</td><td>0.911x</td><td>0.858x</td></tr>
        <tr><td>Greedy Med VPP vs Most-Followed</td><td>20 / 0 / 1</td><td>2.380x [2.013, 5.128]</td><td>1.694x</td><td>0.866x</td></tr>
      </tbody>
    </table>
    <p class="muted" style="margin-top:8px">Full blind holdout (n=12,073, 371 active creators): Log-MAE <strong>0.8632</strong> vs Recent Median <strong>0.9192</strong> (bootstrap -0.0560 [-0.0747, -0.0378]), MdAPE <strong>60.04%</strong>, Within 2x <strong>53.42%</strong>, 80% coverage <strong>77.57%</strong> (Gate 3 FAIL; target 78%–82%), median H/L width <strong>13.21x</strong> (vs v2 13.95x). Matched Gemini baseline (<code>gemini-3.5-flash-lite</code>, n=1,000, 0 failed): Model Log-MAE <strong>0.8424</strong> vs Gemini <strong>0.9115</strong> (CI [-0.0972, -0.0418]), 80% coverage <strong>78.80%</strong> vs <strong>68.20%</strong>. Auditor synthetic fraud stress test (32 injected): 100.00% precision, 28.12% recall (spike 72.73%, bot 0.00%, gradual 10.00%). Trend Scout: 42/44 (95.45%) pairwise Growing &gt; Fading.</p>`;
  document.getElementById("boundaryList").innerHTML = (boot.reality_boundary || []).map((x) => `<li>${x}</li>`).join("");
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.getAttribute("data-tab")).classList.add("active");
  });
});

document.getElementById("goalForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const goal = document.getElementById("goalInput").value;
  const resp = await postJson("/api/plan", { goal, use_goal_parser: true });
  if (resp.error) alert(resp.error);
  else applyResponse(resp);
});

document.getElementById("resetBtn").addEventListener("click", async () => {
  document.getElementById("goalInput").value = "10L skincare launch, balanced risk";
  const resp = await postJson("/api/plan", { budget_inr: 1000000, target_niche: "all", risk_aversion: 0.35, max_budget_share: 0.4, use_goal_parser: false });
  if (!resp.error) applyResponse(resp);
});

document.getElementById("pushForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = document.getElementById("pushInput").value.trim();
  if (!message) return;
  const resp = await postJson("/api/pushback", { message, state: CURRENT_STATE });
  const out = document.getElementById("pushOutput");
  if (resp.error) {
    out.innerHTML = `<p style="color:#ef4444">${resp.error}</p>`;
    return;
  }
  if (resp.action === "counterfactual") {
    const cf = resp.counterfactual;
    const neg = resp.negotiation;
    out.innerHTML = `
      <p><strong>Counterfactual (${resp.solve_ms} ms):</strong> ${cf.verdict || cf.message}</p>
      <p><strong>CFO Negotiation Target:</strong> ${neg.note}</p>`;
  } else {
    const d = resp.diff;
    out.innerHTML = `
      <p><strong>${d.note}</strong> (${resp.solve_ms} ms)</p>
      <p class="muted">Reach: ${fmtInt(d.views_before)} → ${fmtInt(d.views_after)} (${d.reach_retained_pct}% retained) · Dropped: ${d.dropped.join(", ") || "None"} · Added: ${d.added.join(", ") || "None"}</p>`;
    applyResponse(resp);
  }
});

document.getElementById("revealFutureBtn").addEventListener("click", async () => {
  if (!CURRENT_DATA || !CURRENT_DATA.plan) return;
  const resp = await postJson("/api/reveal-future", {
    picks: CURRENT_DATA.plan.picks,
    budget_inr: CURRENT_STATE.budget_inr,
    max_budget_share: CURRENT_STATE.max_budget_share,
  });
  const banner = document.getElementById("futureBanner");
  banner.classList.remove("hidden");
  banner.innerHTML = `
    <div class="card-head">
      <h2>Time-Machine Future Reveal (${resp.window})</h2>
      <span class="badge-rank">${resp.advantage_vs_most_followed ?? "—"}x vs Most-Followed (simulated)</span>
    </div>
    <p class="muted">Predicted Q50: <strong>${fmtInt(resp.total_pred_q50)}</strong> (80% Band: ${fmtInt(resp.total_pred_low80)}–${fmtInt(resp.total_pred_high80)}) · Actual Unseen Views: <strong>${fmtInt(resp.total_actual_unseen_views)}</strong> · Same-Budget Most-Followed Actual: <strong>${fmtInt(resp.same_budget_most_followed_actual)}</strong> · Within 80% Band: <strong>${resp.portfolio_within_80_band ? "YES" : "NO"}</strong></p>`;
});

(async function init() {
  const boot = await (await fetch("/api/bootstrap")).json();
  renderAudit(boot);
  const first = await postJson("/api/plan", { goal: document.getElementById("goalInput").value, use_goal_parser: true });
  if (!first.error) applyResponse(first);
})();
