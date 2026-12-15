"""The one-page demo: a text box, a button, and the model's answer."""

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ticket Triage AI</title>
<style>
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; background: #f4f5f7; color: #1d2330; }
  main { max-width: 760px; margin: 0 auto; padding: 24px 16px 48px; }
  h1 { font-size: 1.6rem; margin: 0 0 4px; }
  p.lead { margin: 0 0 20px; color: #4a5568; }
  .card { background: #fff; border: 1px solid #dde2ea; border-radius: 10px; padding: 16px; margin-bottom: 16px; }
  textarea { width: 100%; box-sizing: border-box; min-height: 110px; font: inherit; padding: 10px; border: 1px solid #c3cad6; border-radius: 8px; }
  button { font: inherit; padding: 9px 16px; border: 0; border-radius: 8px; background: #2b59c3; color: #fff; cursor: pointer; }
  button:disabled { opacity: 0.6; cursor: default; }
  .samples { margin: 10px 0; }
  .samples button { background: #e8ecf3; color: #1d2330; font-size: 0.85rem; margin: 0 6px 6px 0; padding: 6px 10px; }
  .row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.85rem; font-weight: 600; }
  .cat { background: #e3edff; color: #1c3f94; }
  .prio-urgent { background: #fde2e1; color: #9b1c1c; }
  .prio-high { background: #ffedd0; color: #8a4b00; }
  .prio-normal { background: #e6f4ea; color: #1e6b35; }
  .prio-low { background: #eef1f5; color: #4a5568; }
  .error { color: #9b1c1c; }
  .meta { color: #5c6675; font-size: 0.85rem; margin-top: 10px; }
  h2 { font-size: 1rem; margin: 14px 0 4px; }
  [hidden] { display: none !important; }
</style>
</head>
<body>
<main>
  <h1>Ticket Triage AI</h1>
  <p class="lead">Paste a customer message. A language model picks the category and the priority, writes a one-line summary, and drafts a short reply. Daily spend is capped.</p>
  <div class="card">
    <label for="ticket"><strong>Customer message</strong></label>
    <textarea id="ticket" maxlength="2000" placeholder="For example: I was charged twice for my November subscription."></textarea>
    <div class="samples">
      <button type="button" data-sample="I was charged twice for my November subscription. Please look at my invoice.">Billing sample</button>
      <button type="button" data-sample="Someone logged into my account from another country. I think it was hacked.">Urgent sample</button>
      <button type="button" data-sample="It would be nice to have a dark mode.">Feature sample</button>
    </div>
    <div class="row">
      <button id="go" type="button">Triage this ticket</button>
      <span id="status" class="meta"></span>
    </div>
  </div>
  <div id="error" class="card error" hidden></div>
  <div id="out" class="card" hidden>
    <div class="row">
      <span id="cat" class="badge cat"></span>
      <span id="prio" class="badge"></span>
    </div>
    <h2>Summary</h2>
    <div id="summary"></div>
    <h2>Draft reply</h2>
    <div id="reply" style="white-space: pre-wrap"></div>
    <div id="meta" class="meta"></div>
  </div>
  <p class="meta">Also an API: <code>POST /triage</code> with <code>{"text": "..."}</code>, <code>GET /usage</code>, and docs at <a href="/docs">/docs</a>.</p>
</main>
<script>
const $ = (id) => document.getElementById(id);
const go = $("go");
document.querySelectorAll("[data-sample]").forEach((b) => b.addEventListener("click", () => { $("ticket").value = b.dataset.sample; }));
go.addEventListener("click", async () => {
  const text = $("ticket").value.trim();
  $("error").hidden = true;
  if (!text) { $("status").textContent = "Write a message first."; return; }
  go.disabled = true;
  $("status").textContent = "Asking the model...";
  try {
    const res = await fetch("/triage", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || ("Request failed: HTTP " + res.status));
    $("cat").textContent = data.category;
    $("prio").textContent = data.priority;
    $("prio").className = "badge prio-" + data.priority;
    $("summary").textContent = data.summary;
    $("reply").textContent = data.draft_reply;
    const u = data.usage;
    $("meta").textContent = "Model " + u.model + " - " + u.prompt_tokens + " in / " + u.completion_tokens + " out tokens - cost $" + u.cost_usd.toFixed(6) + " - spent today $" + u.spent_today_usd.toFixed(4) + " of $" + u.daily_budget_usd.toFixed(2);
    $("out").hidden = false;
    $("status").textContent = "";
  } catch (err) {
    $("error").textContent = err.message;
    $("error").hidden = false;
    $("status").textContent = "";
  } finally {
    go.disabled = false;
  }
});
</script>
</body>
</html>
"""
