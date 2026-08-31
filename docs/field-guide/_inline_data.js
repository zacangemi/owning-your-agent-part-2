// One-off build-time helper (kept in workspace for audit):
// 1) inline artifact/data.json into the __CAMPAIGN_DATA__ placeholder in index.html
// 2) verify the computed full-context uplifts match the frozen endpoint_uplift_vs_parent_percent
const fs = require("fs");
const path = require("path");
const root = __dirname;
const htmlPath = path.join(root, "index.html");
const data = JSON.parse(fs.readFileSync(path.join(root, "data.json"), "utf8"));

let html = fs.readFileSync(htmlPath, "utf8");
if (!html.includes("__CAMPAIGN_DATA__")) {
  console.log("placeholder already replaced; skipping inline");
} else {
  const inline = JSON.stringify(data);
  if (html.includes(inline.slice(0, 40))) { /* already present? guard not needed for single use */ }
  html = html.replace("__CAMPAIGN_DATA__", inline);
  fs.writeFileSync(htmlPath, html);
  console.log("inlined data.json into index.html (" + inline.length + " chars)");
}

const V = data.variants;
for (const key of ["mtp1", "mtp2", "mtp3"]) {
  const va = V.parent.decode_tokens_per_second.full_context;
  const vb = V[key].decode_tokens_per_second.full_context;
  const computed = ((vb - va) / va) * 100;
  const frozen = V[key].endpoint_uplift_vs_parent_percent;
  const diff = Math.abs(computed - frozen);
  console.log(
    key,
    "computed uplift " + computed.toFixed(9) + "%",
    "frozen " + frozen + "%",
    "diff " + diff.toExponential(2) +
      (diff < 1e-4 ? "  OK(<1e-4)" : "  MISMATCH")
  );
}

// also re-validate the frozen JSON parses (it does, we just parsed it)
console.log("data.json parses OK; variants:", Object.keys(V).join(","));
