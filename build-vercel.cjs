// Only static, public assets go to the output directory. Never copy the workspace.
const fs = require("node:fs");
fs.mkdirSync("public", { recursive:true });
for (const file of ["app.js","hosted.js","style.css"]) {
  fs.copyFileSync("web/"+file,"public/"+file);
}
const html = fs.readFileSync("web/index.html","utf8");
fs.writeFileSync("public/index.html",html.replace('<script defer src="/app.js">',
  '<script defer src="/hosted.js"></script>\n  <script defer src="/app.js">'));
for (const [id,folder] of [["dallas","ambiguous"],["bangalore","clear"]]) {
  for (const ext of ["md","json"]) {
    fs.copyFileSync("samples/"+folder+"/brief."+ext,"public/"+id+"."+ext);
  }
}
