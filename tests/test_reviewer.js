'use strict';
// Runs with Node, or a V8 harness supplying VIEWER_SOURCE. Exercise the actual
// browser handlers with fake storage/API/DOM; never read real annotation files.
async function reviewerIdentityTests() {
  const source=typeof require==='function' ? require('fs').readFileSync(__dirname+'/../viewer.js','utf8') : VIEWER_SOURCE;
  const helpers=source.slice(source.indexOf('function loadReviewerPreference()'),source.indexOf('let catalog, batch, items'));
  const loader=source.slice(source.indexOf('async function loadBatch('),source.indexOf("$('batch').onchange="));
  const input=source.split('\n').find(line=>line.startsWith("$('reviewer').oninput="));
  const marker=source.slice(source.indexOf("$('mark').onclick="),source.indexOf("$('retry').onclick="));
  const run=new Function(helpers+loader+`
    const storage=new Map();const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)};
    let catalog={batches:{a:[{clip_id:'clip'}],b:[{clip_id:'clip'}],c:[{clip_id:'clip'}]}};
    let batch,items,states={},reviewer=loadReviewerPreference(),revision,current,active,generation,savedGeneration,conflict;\n    let dirtyClips={},clipBases={},blockedClips=new Set(),retryTimer,workId;const pageId='test';
    const fields={reviewer:{},batch:{},main:{},mark:{},retry:{}};function $(id){return fields[id];}
    const records={a:{reviewer:'Previous annotator'},b:{reviewer:''},c:{reviewer:'Someone else'}};
    async function api(path){return {states:{clip:{reviewed_by:'Original reviewer'}},revision:1,...records[path.split('/').pop()]};}
    function updateBatchProgress(){}function render(){}function tell(){}function changed(){}async function save(){}function saveIndicator(){}function localRecoveries(){return [];}function refreshRecoveryCount(){}function writeCheckpoint(){return true;}
    function state(){return states.clip;}function item(){return items[0];}function referenceChoices(){return [];}
    function completionProblem(){return '';}function ensureWholeItemSelection(){}function syncSelectionFlags(){}
    function check(value,message){if(!value)throw Error(message);}
  `+input+marker+`
    return (async()=>{
      await loadBatch('a');check(reviewer==='' && fields.reviewer.value==='','Must not adopt another reviewer from saved batch');
      fields.reviewer.oninput({target:{value:'Current annotator'}});
      check(loadReviewerPreference()==='Current annotator','Name preference must survive reload');
      await loadBatch('b');check(reviewer==='Current annotator' && fields.reviewer.value===reviewer,'Empty/search destination batch must not clear name');
      await loadBatch('c','clip');check(reviewer==='Current annotator','Another batch editor must not replace active identity');
      check(states.clip.reviewed_by==='Original reviewer','Loading must preserve original per-clip attribution');
      fields.mark.onclick();check(reviewer==='Current annotator' && states.clip.reviewed_by==='Current annotator','Mark reviewed must use active name without clearing it');
      fields.reviewer.oninput({target:{value:''}});await loadBatch('a');check(reviewer==='' && loadReviewerPreference()==='','Explicitly clearing name must remain possible');
      return 'PASS: active reviewer survives search/batch navigation, reload and marking reviewed; saved attribution preserved';
    })();
  `);
  return await run();
}
if(typeof module!=='undefined' && module.exports){
  reviewerIdentityTests().then(console.log).catch(error=>{console.error(error);process.exitCode=1;});
}
