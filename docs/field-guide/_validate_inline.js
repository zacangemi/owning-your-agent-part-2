// One-off validation (kept in workspace for audit): re-parses the inlined
// data block from index.html and checks a few values against data.json.
const fs = require("fs");
const path = require("path");
const root = __dirname;

const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const m = html.match(/<script type="application\/json" id="campaign-data">([\s\S]*?)<\/script>/);
if (!m) {
  console.error("FAIL: no inlined data block found in index.html");
  process.exit(1);
}
const inlined = JSON.parse(m[1]);
const disk = JSON.parse(fs.readFileSync(path.join(root, "data.json"), "utf8"));

const checks = [
  ["variants count", Object.keys(inlined.variants).length === 4],
  ["deep-equal disk", JSON.stringify(inlined) === JSON.stringify(disk)],
  ["mtp2 full 56.5746016", inlined.variants.mtp2.decode_tokens_per_second.full_context === 56.5746016],
  ["mtp2 uplift 31.7624877", inlined.variants.mtp2.endpoint_uplift_vs_parent_percent === 31.7624877],
  ["parent near 48.2682447", inlined.variants.parent.decode_tokens_per_second.near_empty === 48.2682447],
  ["kv pool 257960", inlined.deployment.reported_kv_pool_tokens === 257960],
  ["compaction 0.80", inlined.deployment.hermes_compaction_threshold === 0.8]
];
let ok = true;
for (const [name, pass] of checks) {
  console.log((pass ? "PASS" : "FAIL") + "  " + name);
  if (!pass) ok = false;
}
process.exit(ok ? 0 : 1);
