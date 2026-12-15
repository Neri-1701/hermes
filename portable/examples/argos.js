// Apps Script V8. Use the copy in the built ZIP. No production writes.
const hermesVersion = "@VERSION@";

function assertHermes(ok, message) {
  if (!ok) throw new Error(message);
}

function shaHermes(blob) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, blob.getBytes())
    .map(x => (x & 255).toString(16).padStart(2, "0")).join("");
}

function validateArgos(m) {
  assertHermes(m.schema === "argos/1.0" && m.source &&
    /^\d{4}-\d{2}-\d{2}$/.test(m.cutoff) &&
    new Date(m.cutoff).toISOString().slice(0,10) === m.cutoff &&
    Array.isArray(m.warnings) && Array.isArray(m.missing) && !m.missing.length,
    "Invalid manifest");
  const names = Object.keys(m.files);
  for (let i=1; i<=5; i++) {
    assertHermes(names.some(n => n.startsWith("data/0" + i + "_")), "Missing CSV " + i);
  }
  for (const n of names) {
    assertHermes(/^data\/0[1-5]_[A-Za-z0-9_.-]+\.csv$/.test(n) &&
      /^[a-f0-9]{64}$/.test(m.files[n]), "Invalid data entry");
  }
}

function buildArgos(toolId, trustedSha, csvIds, cutoff, contracts, folderId) {
  const tool = DriveApp.getFileById(toolId).getBlob();
  assertHermes(shaHermes(tool) === trustedSha, "Untrusted engine");
  const packagedTool = tool.setName("tools/Hermes_Portable_" + hermesVersion + ".zip");
  const m = {schema:"argos/1.0", source:"ARGOS", cutoff, contracts,
             warnings:[], missing:[], files:{}};
  const blobs = csvIds.map(id => {
    const file = DriveApp.getFileById(id);
    const name = "data/" + file.getName();
    assertHermes(!Object.keys(m.files).some(k => k.toLowerCase() === name.toLowerCase()), "Duplicate CSV");
    const blob = file.getBlob().setName(name);
    m.files[name] = shaHermes(blob);
    return blob;
  });
  validateArgos(m);
  blobs.push(Utilities.newBlob(JSON.stringify(m),"application/json","manifest.json"), packagedTool);
  const zip = Utilities.zip(blobs,"ARGOS_Export_IA.zip");
  const folder = DriveApp.getFolderById(folderId);
  return {fileId:folder.createFile(zip).getId(), manifest:m};
}

function previewHermes(m, r) {
  validateArgos(m);
  assertHermes(r.schema === "athena/1.0" && r.version === hermesVersion &&
    r.parameters.command === "simulate" && r.cutoff === m.cutoff &&
    r.source === m.source && r.audit.status === "passed" &&
    Array.isArray(r.confirmed) && r.confirmed.length === 0 &&
    r.substitutes.every(x => x.status === "pending_engineering") &&
    r.reassignments.every(x => x.status === "pending_authorization"), "Incompatible result");
  assertHermes(Object.keys(r.hashes).filter(n=>n.startsWith("data/")).length === Object.keys(m.files).length, "Unexpected inputs");
  for (const n in m.files) assertHermes(m.files[n] === r.hashes[n], "Changed snapshot");
  const seen = new Set();
  const release = new Set(r.movements.filter(x=>x.requires_pep_release).map(x=>x.item_id));
  return r.demand.map(d => {
    assertHermes(/^[a-f0-9]{64}$/.test(d.item_id) && !seen.has(d.item_id) &&
      d.activity_ids.length && d.um && [d.qty,d.full,d.left,d.alt].every(v => Number.isFinite(v) && v>=0) &&
      Math.abs(d.qty-d.full-d.left)<1e-6 && d.alt<=d.left &&
      (!d.block || !d.full), "Invalid line");
    seen.add(d.item_id);
    return {item:d.item_id,activities:d.activity_ids,sap:d.mat,unit:d.um,
            simulated:d.full,requiresPepRelease:release.has(d.item_id),shortage:d.left,pendingEngineering:d.alt,block:d.block};
  });
}

function importHermesPreview(resultId, manifest) {
  const r = JSON.parse(DriveApp.getFileById(resultId).getBlob().getDataAsString("UTF-8"));
  const rows = previewHermes(manifest, r);
  const text = JSON.stringify({run:r.run_id,warnings:r.warnings,count:rows.length,sample:rows.slice(0,10)},null,2);
  SpreadsheetApp.getUi().alert(text);
  return rows;
}
