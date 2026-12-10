// Exports tests/bruno (the Bruno collection, one .bru file per request) as ONE JSON file in
// Bruno's own collection format, for docs/bruno/. The tests/ folder stays the source of truth
// (the Bruno app opens it directly); this is the export the hand-in asks for.
//
//   cd "$(mktemp -d)" && npm install @usebruno/filestore@<same version as the Bruno CLI, see README>
//   NODE_PATH=$PWD/node_modules node tools/export_bruno.js   (run from the repo root, use its full path)
const fs = require("fs");
const path = require("path");
const { parseRequest, parseEnvironment, parseFolder } = require("@usebruno/filestore");

const root = path.join(process.cwd(), "tests", "bruno");
const read = (p) => fs.readFileSync(p, "utf8");

function folderItems(dir) {
  const items = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "environments" || entry.name === "node_modules") continue;
      const meta = fs.existsSync(path.join(full, "folder.bru"))
        ? parseFolder(read(path.join(full, "folder.bru")), { format: "bru" }) : { meta: { name: entry.name, seq: 99 } };
      items.push({ type: "folder", name: meta.meta.name, seq: meta.meta.seq, items: folderItems(full) });
    } else if (entry.name.endsWith(".bru") && entry.name !== "folder.bru" && entry.name !== "collection.bru") {
      items.push(parseRequest(read(full), { format: "bru" }));
    }
  }
  return items.sort((a, b) => (a.seq || 0) - (b.seq || 0));
}

const environments = fs.readdirSync(path.join(root, "environments")).filter((f) => f.endsWith(".bru")).sort()
  .map((f) => ({ name: f.replace(/\.bru$/, ""), ...parseEnvironment(read(path.join(root, "environments", f)), { format: "bru" }) }));

const collection = {
  name: "Monster Tamer",
  version: "1",
  items: folderItems(root),
  environments,
  brunoConfig: JSON.parse(read(path.join(root, "bruno.json"))),
};
fs.writeFileSync(path.join(process.cwd(), "docs", "bruno", "monster-tamer.bruno.json"), JSON.stringify(collection, null, 2) + "\n");
console.log("requests:", JSON.stringify(collection).split('"type":"http-request"').length - 1);
