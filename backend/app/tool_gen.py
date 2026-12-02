"""« Créer un outil de contrôle »: a standalone HTML page that runs a check entirely in the browser.

The page shell (file loading for CSV and Excel, results table, CSV export, HR Path look, no network) is fixed code.
The model only writes the body of `runCheck(datasets, helpers)` from the description and the column NAMES, never data.
The generated code is screened, and the page itself carries a Content-Security-Policy that blocks every network request."""
from __future__ import annotations

import html
import re

FORBIDDEN = re.compile(
    r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|Worker|SharedWorker|eval|Function|"
    r"localStorage|sessionStorage|indexedDB|document|window|globalThis|navigator|postMessage|require)\b"
    r"|\bimport\s*\(|\bimport\s+[\w{*]|</script|<!--"
)


class ToolError(ValueError):
    pass


def prompt(description: str, columns: str, previous: str = "", modification: str = "") -> str:
    base = (
        "Tu écris le contrôle d'un outil web autonome qui tourne dans le navigateur d'un consultant SIRH. "
        "Tu ne vois AUCUNE donnée : seulement la description et les noms de colonnes.\n"
        "Écris UNIQUEMENT la fonction JavaScript `runCheck(datasets, helpers)` (ES2019, sans DOM, sans réseau).\n"
        "- `datasets` : tableau de 1 ou 2 fichiers chargés par l'utilisateur ; datasets[0] est le premier fichier, datasets[1] le second (peut être absent). "
        "Chaque élément : {name, headers, rows}. `rows` est un tableau d'objets {nomColonne: valeurTexte}; chaque objet a aussi `__ligne` (numéro de ligne dans le fichier, en-tête = 1).\n"
        "- `helpers.col(ds, 'Nom1', 'Nom2'…)` renvoie le nom réel de la colonne (insensible à la casse et aux accents) ou null ; "
        "`helpers.parseDate(v)` renvoie un objet Date ou null (formats jj/mm/aaaa, aaaa-mm-jj, numéros de série Excel) ; "
        "`helpers.isEmpty(v)` ; `helpers.norm(s)` (minuscules sans accents ni espaces).\n"
        "- `helpers.need(ds, 'libellé lisible', 'Nom1', 'Nom2'…)` fait comme `col` mais lance une erreur claire (avec les colonnes détectées) si la colonne est introuvable : utilise-le pour TOUTE colonne indispensable.\n"
        "- PREMIÈRE LIGNE OBLIGATOIRE de la fonction : vérifier le nombre de fichiers nécessaires, par ex. `if (!datasets || datasets.length < 1) throw new Error(\"Choisissez d'abord un fichier\");` "
        "(ou `< 2` avec le message « Choisissez d'abord les deux fichiers » si le contrôle compare deux fichiers).\n"
        "- Retourne `{ controlled: <nombre de lignes contrôlées>, anomalies: [ { Fichier: ds.name, Ligne: row.__ligne, Anomalie: 'texte clair', ...autres colonnes utiles } ] }`.\n"
        "- INTERDIT : fetch, XMLHttpRequest, WebSocket, eval, Function, import, require, document, window, localStorage, setTimeout. Aucun commentaire superflu.\n"
        "Réponds exactement dans ce format :\n"
        "TITRE: <titre court du contrôle, en français>\n```js\nfunction runCheck(datasets, helpers) { ... }\n```\n\n"
        f"CONTRÔLE DEMANDÉ : {description.strip()}\n"
        f"NOMS DES COLONNES DES FICHIERS (noms seulement) : {columns.strip() or 'non précisés : détecte-les avec helpers.col en essayant plusieurs variantes de noms'}\n"
    )
    if previous:
        base += f"\nVERSION ACTUELLE DE LA FONCTION :\n```js\n{previous}\n```\nAJUSTEMENT DEMANDÉ : {modification.strip()}\nRéécris la fonction complète en appliquant l'ajustement.\n"
    return base


def parse_answer(text: str) -> tuple[str, str]:
    m = re.search(r"```(?:js|javascript)?\s*(function\s+runCheck[\s\S]*?)```", text)
    code = m.group(1).strip() if m else ""
    if not code:
        m2 = re.search(r"(function\s+runCheck[\s\S]*\})", text)
        code = m2.group(1).strip() if m2 else ""
    t = re.search(r"TITRE\s*:\s*(.+)", text)
    title = (t.group(1).strip().strip("*« »\"'") if t else "")[:120]
    return title, code


def validate(code: str) -> None:
    if not code.startswith("function runCheck"):
        raise ToolError("Le modèle n'a pas produit la fonction attendue.")
    if len(code) > 20000:
        raise ToolError("Le code généré est trop long.")
    bad = FORBIDDEN.search(code)
    if bad:
        raise ToolError(f"Le code généré utilise un élément interdit ({bad.group(0).strip()}).")


def build_html(title: str, code: str) -> str:
    validate(code)
    safe_title = html.escape(title or "Outil de contrôle")
    return SHELL.replace("__TITLE__", safe_title).replace("__CHECK__", code)


# ── Fictitious sample files (consistent with the first suggestion) ─────────

# (matricule, nom, prénom, établissement, date d'entrée, statut, matricule manager)
_SAMPLE_SOURCE = [
    (10001, "Durand", "Camille", "Paris", "2019-03-04", "Actif", 10002), (10002, "Moreau", "Julien", "Paris", "2017-09-18", "Sorti", 10009),
    (10003, "Petit", "Nadia", "Lyon", "2021-01-11", "Actif", 10012), (10004, "Martin", "Claire", "Lyon", "2020-06-01", "Actif", 10012),
    (10005, "Garcia", "Lucas", "Nantes", "2022-02-14", "Actif", 10012), (10006, "Roux", "Emma", "Paris", "2018-11-05", "Actif", 10002),
    (10007, "Dubois", "Karim", "Lille", "2023-04-03", "Actif", 10008), (10008, "Fournier", "Léa", "Lille", "2016-10-17", "Actif", 10009),
    (10009, "Girard", "Paul", "Nantes", "2015-05-25", "Actif", ""), (10010, "Bonnet", "Inès", "Paris", "2024-01-08", "Actif", 99999),
    (10011, "Lefebvre", "Hugo", "Lyon", "2021-09-20", "Actif", 10012), (10012, "Leroy", "Julie", "Nantes", "2019-12-02", "Actif", 10009),
]


def sample_csv(which: str) -> bytes:
    """Source export: 12 employees; the manager column has an inactive manager (10002), an unknown one (99999) and a blank.
    Target export: 3 employees missing (10004, 10009, 10011) and 10003 listed twice."""
    head = "Matricule;Nom;Prénom;Établissement;Date d'entrée;Statut;Matricule manager\n"
    if which == "source":
        rows = _SAMPLE_SOURCE
    else:
        missing = {10004, 10009, 10011}
        rows = [r for r in _SAMPLE_SOURCE if r[0] not in missing] + [_SAMPLE_SOURCE[2]]
    return ("\ufeff" + head + "".join(";".join(str(x) for x in r) + "\n" for r in rows)).encode("utf-8")


SHELL = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--v:#6D13EC;--v2:#4609BB;--navy:#141A3A;--bg:#F4F4F8;--line:#D9DBE8;--grey:#5B6080}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--navy);font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;font-size:15px;line-height:1.5}
header{background:linear-gradient(90deg,var(--v2),var(--v));color:#fff;padding:22px 28px}
header h1{margin:0 0 6px;font-size:24px}.badge{display:inline-block;background:rgba(255,255,255,.18);border-radius:100px;padding:3px 12px;font-size:13px}
main{max-width:1100px;margin:0 auto;padding:24px 28px 60px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:18px}
.files{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
label.f{display:block;font-weight:700;margin-bottom:6px}input[type=file]{width:100%;padding:10px;border:1.5px dashed var(--line);border-radius:10px;background:#FAF7FF}
small{color:var(--grey)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:14px}
button{min-height:44px;padding:0 20px;border-radius:10px;border:0;background:var(--v);color:#fff;font:inherit;font-weight:700;cursor:pointer}
button.sec{background:#fff;color:var(--v2);border:1.5px solid var(--v)}button:disabled{opacity:.45;cursor:not-allowed}button:focus-visible,input:focus-visible{outline:3px solid #AE80F4;outline-offset:2px}
.sum{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px}.stat{background:#F4EEFF;border-radius:12px;padding:10px 16px}.stat b{font-size:22px;display:block}.stat.bad{background:#FDE8E8}.stat.ok{background:#E6F6EC}
table{width:100%;border-collapse:collapse;font-size:14px}th{background:var(--v);color:#fff;text-align:left;padding:8px 10px;position:sticky;top:0}td{padding:8px 10px;border-top:1px solid var(--line);vertical-align:top}
.wrap{overflow:auto;max-height:520px;border:1px solid var(--line);border-radius:10px}.err{color:#B3261E;font-weight:700}
</style>
</head>
<body>
<header><h1>__TITLE__</h1><span class="badge">Traitement local · aucune donnée transmise</span></header>
<main>
<section class="card">
<div class="files">
<div><label class="f" for="f1">Fichier 1 (CSV ou Excel)</label><input id="f1" type="file" accept=".csv,.txt,.xlsx"></div>
<div><label class="f" for="f2">Fichier 2 (facultatif)</label><input id="f2" type="file" accept=".csv,.txt,.xlsx"></div>
</div>
<div class="row"><button id="run" type="button">Lancer le contrôle</button><small>Les fichiers restent dans votre navigateur. Format Excel : .xlsx.</small></div>
<p id="msg" class="err" role="alert"></p>
</section>
<section id="out" class="card" hidden>
<div class="sum"><div class="stat"><b id="n-ctrl">0</b>lignes contrôlées</div><div class="stat" id="box-an"><b id="n-an">0</b>anomalies</div></div>
<div class="row" style="margin:0 0 12px"><button id="exp" class="sec" type="button">Exporter en CSV</button></div>
<div class="wrap"><table><thead id="thead"></thead><tbody id="tbody"></tbody></table></div>
</section>
</main>
<script>
"use strict";
var NORM=function(s){return String(s==null?"":s).normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"")};
function parseCSV(text){
  if(text.charCodeAt(0)===0xFEFF)text=text.slice(1);
  var first=text.split(/\r?\n/)[0]||"",best=";",bc=-1;
  [";",",","\t"].forEach(function(d){var c=first.split(d).length;if(c>bc){bc=c;best=d}});
  var rows=[],row=[],cur="",q=false,i=0;
  for(;i<text.length;i++){var ch=text[i];
    if(q){if(ch==='"'){if(text[i+1]==='"'){cur+='"';i++}else q=false}else cur+=ch}
    else if(ch==='"')q=true;
    else if(ch===best){row.push(cur);cur=""}
    else if(ch==="\n"||ch==="\r"){if(ch==="\r"&&text[i+1]==="\n")i++;row.push(cur);rows.push(row);row=[];cur=""}
    else cur+=ch}
  if(cur!==""||row.length){row.push(cur);rows.push(row)}
  return rows}
function toDataset(name,rows){
  var headers=(rows[0]||[]).map(function(h){return String(h).trim()});
  var out=[];
  for(var i=1;i<rows.length;i++){var r=rows[i];
    if(!r.some(function(c){return String(c==null?"":c).trim()!==""}))continue;
    var o={};headers.forEach(function(h,j){o[h]=r[j]==null?"":String(r[j]).trim()});
    Object.defineProperty(o,"__ligne",{value:i+1,enumerable:false});out.push(o)}
  return{name:name,headers:headers,rows:out}}
function u16(d,o){return d[o]|d[o+1]<<8}function u32(d,o){return(d[o]|d[o+1]<<8|d[o+2]<<16|d[o+3]<<24)>>>0}
async function unzip(buf){
  var d=new Uint8Array(buf),e=-1,i;
  for(i=d.length-22;i>=0;i--){if(u32(d,i)===0x06054b50){e=i;break}}
  if(e<0)throw new Error("Fichier Excel illisible (format .xlsx attendu).");
  var n=u16(d,e+10),p=u32(d,e+16),files={},dec=new TextDecoder();
  for(i=0;i<n;i++){
    var method=u16(d,p+10),csize=u32(d,p+20),nl=u16(d,p+28),el=u16(d,p+30),cl=u16(d,p+32),lo=u32(d,p+42);
    var name=dec.decode(d.subarray(p+46,p+46+nl));p+=46+nl+el+cl;
    var ls=lo+30+u16(d,lo+26)+u16(d,lo+28),raw=d.subarray(ls,ls+csize);
    if(method===0)files[name]=raw;
    else if(method===8){var ds=new DecompressionStream("deflate-raw");
      files[name]=new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(ds)).arrayBuffer())}}
  return files}
async function readXlsx(buf){
  var f=await unzip(buf),dec=new TextDecoder(),dp=new DOMParser();
  var X=function(n){return f[n]?dp.parseFromString(dec.decode(f[n]),"application/xml"):null};
  var ss=[],sst=X("xl/sharedStrings.xml");
  if(sst)Array.prototype.forEach.call(sst.getElementsByTagName("si"),function(si){ss.push(Array.prototype.map.call(si.getElementsByTagName("t"),function(t){return t.textContent}).join(""))});
  var dates={},st=X("xl/styles.xml");
  if(st){var custom={};Array.prototype.forEach.call(st.getElementsByTagName("numFmt"),function(n){custom[n.getAttribute("numFmtId")]=(n.getAttribute("formatCode")||"").toLowerCase()});
    var xfs=st.getElementsByTagName("cellXfs")[0];
    if(xfs)Array.prototype.forEach.call(xfs.getElementsByTagName("xf"),function(x,k){var id=+x.getAttribute("numFmtId"),c=custom[id]||"";
      if((id>=14&&id<=22)||(c&&/[dy]/.test(c.replace(/"[^"]*"|\[[^\]]*\]/g,""))&&c.indexOf("%")<0))dates[k]=1})}
  var path="xl/worksheets/sheet1.xml",wb=X("xl/workbook.xml"),rl=X("xl/_rels/workbook.xml.rels");
  if(wb&&rl){var sh=wb.getElementsByTagName("sheet")[0];
    if(sh){var rid=sh.getAttribute("r:id")||sh.getAttributeNS("http://schemas.openxmlformats.org/officeDocument/2006/relationships","id");
      Array.prototype.forEach.call(rl.getElementsByTagName("Relationship"),function(r){if(r.getAttribute("Id")===rid){var t=r.getAttribute("Target").replace(/^\//,"");path=t.indexOf("xl/")===0?t:"xl/"+t}})}}
  var sheet=X(path);if(!sheet)throw new Error("Aucune feuille lisible dans ce classeur.");
  var rows=[];
  Array.prototype.forEach.call(sheet.getElementsByTagName("row"),function(r){var cells=[];
    Array.prototype.forEach.call(r.getElementsByTagName("c"),function(c){
      var ref=c.getAttribute("r")||"A1",col=0,m=ref.match(/^[A-Z]+/)[0];for(var k=0;k<m.length;k++)col=col*26+m.charCodeAt(k)-64;col--;
      var t=c.getAttribute("t"),v=c.getElementsByTagName("v")[0],val="";
      if(t==="inlineStr")val=Array.prototype.map.call(c.getElementsByTagName("t"),function(x){return x.textContent}).join("");
      else if(v){val=v.textContent;
        if(t==="s")val=ss[+val]||"";
        else if(t!=="str"&&t!=="e"&&t!=="b"&&dates[c.getAttribute("s")||0]&&isFinite(val)){var dd=new Date(Math.round((+val-25569)*86400000));
          val=("0"+dd.getUTCDate()).slice(-2)+"/"+("0"+(dd.getUTCMonth()+1)).slice(-2)+"/"+dd.getUTCFullYear()}}
      cells[col]=val});
    var out=[];for(var j=0;j<cells.length;j++)out.push(cells[j]==null?"":cells[j]);rows.push(out)});
  return rows}
async function loadFile(file){
  if(/\.xlsx$/i.test(file.name))return toDataset(file.name,await readXlsx(await file.arrayBuffer()));
  if(/\.xls$/i.test(file.name))throw new Error("Le format .xls n'est pas lu : enregistrez le fichier en .xlsx ou en CSV.");
  return toDataset(file.name,parseCSV(await file.text()))}
var helpers={
  norm:NORM,
  isEmpty:function(v){return v==null||String(v).trim()===""},
  col:function(ds){var names=Array.prototype.slice.call(arguments,1).map(NORM),h=ds.headers;
    for(var i=0;i<h.length;i++)if(names.indexOf(NORM(h[i]))>=0)return h[i];
    for(var j=0;j<h.length;j++)for(var k=0;k<names.length;k++)if(names[k]&&NORM(h[j]).indexOf(names[k])>=0)return h[j];
    return null},
  need:function(ds,label){var args=Array.prototype.slice.call(arguments,2),c=helpers.col.apply(null,[ds].concat(args));
    if(c)return c;
    throw new Error("Colonne « "+label+" » introuvable dans « "+ds.name+" ». Colonnes détectées : "+(ds.headers.join(", ")||"aucune")+".")},
  parseDate:function(v){if(v==null)return null;var s=String(v).trim(),m;
    if(!s)return null;
    if((m=s.match(/^(\d{4})-(\d{2})-(\d{2})/)))return new Date(+m[1],+m[2]-1,+m[3]);
    if((m=s.match(/^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})$/))){var y=+m[3];if(y<100)y+=2000;return new Date(y,+m[2]-1,+m[1])}
    if(/^\d{5}$/.test(s))return new Date(Math.round((+s-25569)*86400000));
    return null}};
/* ===== Contrôle généré ===== */
__CHECK__
/* ===== Fin du contrôle généré ===== */
var $=function(id){return document.getElementById(id)},last=null,pending={};
function show(r){
  var an=r.anomalies||[];last=an;
  $("out").hidden=false;$("n-ctrl").textContent=r.controlled;$("n-an").textContent=an.length;
  $("box-an").className="stat "+(an.length?"bad":"ok");
  var cols=[];an.forEach(function(a){Object.keys(a).forEach(function(k){if(k.indexOf("__")!==0&&cols.indexOf(k)<0)cols.push(k)})});
  var th=$("thead"),tb=$("tbody");th.textContent="";tb.textContent="";
  var hr=document.createElement("tr");cols.forEach(function(c){var t=document.createElement("th");t.textContent=c;hr.appendChild(t)});th.appendChild(hr);
  if(!an.length){var tr=document.createElement("tr"),td=document.createElement("td");td.textContent="Aucune anomalie trouvée.";td.colSpan=Math.max(cols.length,1);tr.appendChild(td);tb.appendChild(tr)}
  an.forEach(function(a){var tr=document.createElement("tr");cols.forEach(function(c){var td=document.createElement("td");td.textContent=a[c]==null?"":String(a[c]);tr.appendChild(td)});tb.appendChild(tr)})}
async function run(){
  $("msg").textContent="";var loaded=[];
  try{
    var ds=[];
    for(var i=1;i<=2;i++){var f=$("f"+i).files[0];
      if(f)ds.push(await loadFile(f));else if(pending[i])ds.push(pending[i])}
    if(!ds.length)throw new Error("Choisissez d'abord un fichier");
    loaded=ds;show(runCheck(ds,helpers))
  }catch(e){$("out").hidden=true;var m=e&&e.message?e.message:"Le contrôle a échoué.";
    if(/introuvable/i.test(m)&&m.indexOf("Colonnes détectées")<0&&loaded.length)
      m+=" Colonnes détectées : "+loaded.map(function(d){return d.name+" ("+(d.headers.join(", ")||"aucune")+")"}).join(" ; ")+".";
    $("msg").textContent=m}}
function csvCell(v){var s=v==null?"":String(v);if(/^[=+\-@\t\r]/.test(s))s="'"+s;return /[";\n\r]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s}
$("run").addEventListener("click",run);
$("exp").addEventListener("click",function(){
  if(!last)return;var cols=[];last.forEach(function(a){Object.keys(a).forEach(function(k){if(k.indexOf("__")!==0&&cols.indexOf(k)<0)cols.push(k)})});
  var lines=[cols.map(csvCell).join(";")].concat(last.map(function(a){return cols.map(function(c){return csvCell(a[c])}).join(";")}));
  var url=URL.createObjectURL(new Blob(["﻿"+lines.join("\r\n")],{type:"text/csv;charset=utf-8"})),a=document.createElement("a");
  a.href=url;a.download="anomalies.csv";document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url)},1000)});
window.addEventListener("message",function(e){var d=e.data;
  if(d&&d.type==="hr-load-samples"&&Array.isArray(d.files)){
    d.files.slice(0,2).forEach(function(f,i){pending[i+1]=toDataset(String(f.name),parseCSV(String(f.text)))});
    $("f1").value="";$("f2").value="";run()}});
</script>
</body>
</html>
"""
