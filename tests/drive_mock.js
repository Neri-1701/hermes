// Concatenate after the built adapter. No Google credentials or remote actions.
const fs = require("fs");
const crypto = require("crypto");
function blob(bytes, name) {
  return {
    bytes, getName:()=>name, getBytes:()=>bytes, getBlob:()=>blob(bytes,name),
    setName:n=>blob(bytes,n), getDataAsString:()=>bytes.toString()
  };
}
const DriveApp = {
  getFileById:id=>blob(fs.readFileSync(id),id.split("/").pop()),
  getFolderById:()=>({createFile:z=>({getId:()=>z})})
};
const Utilities = {
  DigestAlgorithm:{SHA_256:"sha256"},
  computeDigest:(kind,bytes)=>[...crypto.createHash(kind).update(bytes).digest()],
  newBlob:(s,t,n)=>blob(Buffer.from(s),n),
  zip:(blobs,name)=>{
    const paths = blobs.map(b=>b.getName());
    if (!paths.includes("tools/Hermes_Portable_"+hermesVersion+".zip") ||
        !paths.includes("manifest.json") || paths.filter(n=>n.startsWith("data/")).length!==5)
      throw Error("Wrong ZIP layout");
    return name;
  }
};
const SpreadsheetApp = {getUi:()=>({alert:s=>JSON.parse(s)})};
const folder = "hermes-argos/examples/data";
const tool = "one/hermes-argos.zip";
const exportInfo = buildArgos(tool,shaHermes(DriveApp.getFileById(tool)),
  fs.readdirSync(folder).map(n=>folder+"/"+n),"2026-12-15",{},"demo");
const preview = importHermesPreview("results/result.json",{...exportInfo.manifest,source:"demo"});
if(preview.length!==2 || preview[1].shortage!==1) throw Error("Invalid preview");
