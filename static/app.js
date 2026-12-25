const $ = s => document.querySelector(s);
const money = n => "₹" + n.toLocaleString("en-IN", {maximumFractionDigits: 2});
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const colors = ["#2f5bea", "#14a38b", "#f2a63b", "#e5566d", "#8b6cf0", "#59a5d8"];
const charts = {};
let data;

for (const sel of document.querySelectorAll(".cats"))
  for (const c of ["Food", "Travel", "Shopping", "Bills", "Other"]) sel.add(new Option(c, c));

async function call(url, method = "GET", body) {
  const options = {method};
  if (body instanceof FormData) options.body = body;
  else if (body) { options.body = JSON.stringify(body); options.headers = {"Content-Type": "application/json"}; }
  const res = await fetch(url, options);
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof json.detail === "string" ? json.detail : "Check the values and try again.");
  return json;
}
async function run(action = async () => {}) {
  $("#msg").textContent = "";
  try {
    const r = await action();
    data = await call("/api/summary?month=" + $("#month").value);
    render();
    if (r?.duplicates) $("#msg").textContent = `Added ${r.added}. Skipped ${r.duplicates} duplicate(s).`;
  } catch (e) { $("#msg").textContent = e.message; }
}
function chart(id, type, labels, datasets, options) {
  if (!window.Chart) return;
  charts[id]?.destroy();
  charts[id] = new Chart($("#" + id), {type, data: {labels, datasets}, options});
}
function ring(id, parts, value, palette = colors) {
  const labels = Object.keys(parts), values = Object.values(parts);
  const empty = !values.some(v => v > 0);
  $("#" + id + "v").textContent = money(value);
  chart(id, "doughnut", empty ? ["No data"] : labels,
    [{data: empty ? [1] : values, backgroundColor: empty ? ["#e6e9ef"] : palette}],
    {cutout: "72%", plugins: {legend: {display: false}, tooltip: {enabled: !empty}}});
}
function fill(id, rows, emptyText) {
  const table = $(id); table.replaceChildren();
  for (const cells of rows.length ? rows : [[emptyText]]) {
    const tr = table.insertRow();
    for (const c of cells) tr.insertCell().append(c);
  }
}
function remove(text, url) {
  const b = document.createElement("button");
  b.textContent = text;
  b.className = "danger";
  b.onclick = () => confirm(text + " this item?") && run(() => call(url, "DELETE"));
  return b;
}
function render() {
  const d = data, sources = {};
  for (const t of d.transactions)
    if (t.kind === "income") sources[t.description] = (sources[t.description] || 0) + t.amount;
  const balance = d.total_income - d.total_expense - d.total_saved;
  const kinds = {};
  for (const v of d.savings) kinds[v.kind] = (kinds[v.kind] || 0) + v.amount;
  ring("sv", kinds, d.total_saved);
  fill("#emis", d.emis.map(e => [e.name, money(e.amount),
    e.months_left ? "Next: " + e.next_due : "Completed", e.months_left + " months left",
    remove("Remove", "/api/emis/" + e.id)]), "No EMIs yet. Add one above.");
  fill("#saved", d.savings.map(v => [v.date, v.kind, v.name, money(v.amount),
    remove("Remove", "/api/savings/" + v.id)]), "No savings yet. Add one above.");
  ring("cr", sources, d.income);
  ring("dr", d.by_category, d.expense);
  ring("bal", {Available: Math.max(balance, 0), Spent: d.total_expense, Saved: d.total_saved}, balance,
    ["#14a38b", "#e5566d", "#2f5bea"]);
  const f = d.forecast;
  const p = d.plan;
  $("#next").textContent = money(p.total);
  $("#fixed").textContent = `Budget limits: ${money(p.budgets)}\nSubscriptions per month: ${money(p.subscriptions)}\nEMIs per month: ${money(p.emi)}\nMonthly SIP saving: ${money(p.sip)}`;
  $("#trend").textContent = f ? "Forecast of everyday spending from past months: " + money(f.linear ?? f.average_3_month) : "";
  $("#alerts").textContent = d.alerts.join("\n");
  chart("bars", "bar", d.trend.map(t => t.month), [
    {label: "Income", data: d.trend.map(t => t.income), backgroundColor: "#14a38b"},
    {label: "Expense", data: d.trend.map(t => t.expense), backgroundColor: "#e5566d"}]);
  $("#subtotal").textContent = money(d.subscriptions.reduce(
    (sum, p) => sum + p.amount / (p.cycle === "yearly" ? 12 : 1), 0));
  fill("#plans", d.subscriptions.map(p => [p.name, `${money(p.amount)} ${p.cycle}`,
    "Next: " + p.next_due, remove("Remove", "/api/subscriptions/" + p.id)]), "No subscriptions yet. Add one above.");
  fill("#list", d.transactions.map(t => [t.date, t.description, t.category, t.mode,
    (t.kind === "income" ? "+" : "−") + money(t.amount), remove("Delete", "/api/transactions/" + t.id)]),
    "No entries for this month.");
  fill("#budgets", d.budgets.map(b => {
    const bar = document.createElement("progress");
    bar.max = b.budget; bar.value = Math.min(b.spent, b.budget);
    bar.className = b.spent > b.budget ? "over" : "";
    const edit = document.createElement("button");
    edit.textContent = "Change limit";
    edit.onclick = () => {
      const form = $("#budget");
      form.category.value = b.category; form.amount.value = b.budget; form.amount.select();
    };
    return [b.category, `${money(b.spent)} of ${money(b.budget)}`, bar, edit,
      remove("Remove", "/api/budgets/" + b.category)];
  }), "No budgets yet.");
}

for (const b of document.querySelectorAll("nav button"))
  b.onclick = () => {
    for (const x of document.querySelectorAll("nav button")) {
      x.classList.toggle("on", x === b);
      $("#" + x.dataset.tab).hidden = x !== b;
    }
    if (data) render();
  };
$("#start").onclick = () => { $("#home").hidden = true; $("#app").hidden = false; run(); };
$("#month").value = today.slice(0, 7);
$("#month").onchange = () => run();
$("#add").date.value = today;
$("#plan").next_due.value = $("#plan").next_due.min = today;

function submit(id, url, method) {
  $(id).onsubmit = e => {
    e.preventDefault();
    const form = e.target;
    run(async () => {
      const r = await call(url, method, Object.fromEntries(new FormData(form)));
      for (const input of form.querySelectorAll("input:not([type=date])")) input.value = "";
      return r;
    });
  };
}
submit("#add", "/api/transactions", "POST");
submit("#plan", "/api/subscriptions", "POST");
submit("#budget", "/api/budgets", "PUT");
submit("#loan", "/api/emis", "POST");
submit("#invest", "/api/savings", "POST");
$("#loan").next_due.value = $("#loan").next_due.min = today;
$("#invest").date.value = $("#invest").date.max = today;
$("#stmt").start.value = today.slice(0, 8) + "01";
$("#stmt").end.value = today;
$("#file").onchange = e => {
  const body = new FormData();
  body.append("file", e.target.files[0]);
  run(() => call("/api/import", "POST", body));
  e.target.value = "";
};
