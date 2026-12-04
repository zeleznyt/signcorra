'use strict';
// Run with `node test_viewer.js`; no packages. The preparation V8 harness can
// supply VIEWER_SOURCE directly when Node is unavailable.
const source = typeof require === 'function' ? require('fs').readFileSync(__dirname+'/../viewer.js','utf8') : VIEWER_SOURCE;
new Function(source); // Parse the complete browser script, without a DOM.
const core = source.split('// Browser application.')[0];
const {parseNumbers, referenceChoices, completionProblem} = new Function(core+';return {parseNumbers,referenceChoices,completionProblem};')();
function check(condition, message) { if (!condition) throw Error(message); }
const catalog = {reference_bank:{cat:[{clip_id:'cat1'},{clip_id:'cat2'}],dog:[{clip_id:'dog1'}],pig:[{clip_id:'pig1'}]}};
const item = {candidate_labels:['cat','dog','pig'],translation_raw:['dog','cat','pig']};
const refs = referenceChoices(catalog,item);
check(refs.length===4 && refs[2].clip_id==='dog1' && refs[3].number===4,'All alternatives and exact numbering');
check(JSON.stringify(parseNumbers('1, 3-4 3',4))==='[1,3,4]','Ranges and deduplication');
for (const invalid of ['0','5','3-1','1.5','1-999999999']) {
  let rejected=false;try {parseNumbers(invalid,4);} catch (_) {rejected=true;} check(rejected,'Invalid number accepted: '+invalid);
}
check(!completionProblem(item,{matches:{1:'1-2'},flags:[]},refs,'Tester'),'Ordinary alternative match needs no judgement');
check(!completionProblem(item,{matches:{0:'1-2',1:'1-2'},flags:[]},refs,'Tester'),'Several equivalents can share the same references');
check(!!completionProblem(item,{matches:{},flags:[]},refs,'Tester'),'Empty match needs flag');
check(!completionProblem(item,{matches:{},flags:['no_match']},refs,'Tester'),'Flagged empty match');
check(!!completionProblem(item,{matches:{1:'1'},flags:[]},refs,'Tester'),'Partial group needs flag');
check(!completionProblem(item,{matches:{1:'1'},flags:['partial_group']},refs,'Tester'),'Flagged partial group');
check(!!completionProblem(item,{matches:{1:'1-3'},flags:[]},refs,'Tester'),'Multiple labels need flag');
check(!completionProblem(item,{matches:{1:'1-3'},flags:['multiple_labels']},refs,'Tester'),'Flagged multiple labels');
check(!!completionProblem(item,{matches:{1:'1-2'},flags:['no_match']},refs,'Tester'),'Contradictory no-match flag');
if (typeof console !== 'undefined') console.log('PASS: viewer syntax, alternatives, numbers/ranges and completion checks');

check(!completionProblem(item,{matches:{0:'1'},partial_matches:'2',flags:[]},refs,'Tester'),'Full/partial signer coverage needs no redundant group flag');
check(!completionProblem(item,{matches:{},partial_matches:'1-2',flags:[]},refs,'Tester'),'Partial-only review is allowed');
check(!!completionProblem(item,{matches:{0:'1'},partial_matches:'1',flags:[]},refs,'Tester'),'Full and partial evidence must be disjoint');
check(!!completionProblem(item,{matches:{},partial_matches:'1',flags:['no_match']},refs,'Tester'),'No-match conflicts with partial evidence');

const feedback = new Function(core+';return {warningDuration,conflictMessage};')();
check(feedback.warningDuration('Enter reviewer name.')===1500,'Short warning duration');
check(feedback.warningDuration(feedback.conflictMessage())>=8000,'Conflict instructions need reading time');
check(feedback.warningDuration('long '.repeat(1000))===30000,'Long warning duration is bounded');
check(feedback.conflictMessage().includes('Download batch backup before refreshing'),'Conflict message must protect pending edits');

const outcomePolicy = new Function(core+';return reviewStatus;')();
check(outcomePolicy({reviewed:true,flags:['partial_group'],matches:{0:'1'}})==='matched','Confirmed signer subset is an accepted outcome');
check(outcomePolicy({reviewed:true,flags:['partial_group'],partial_matches:'2'})==='flagged','Partial video still needs expert review');
check(outcomePolicy({reviewed:true,flags:['partial_group','uncertain']})==='flagged','Other unresolved flags still need expert review');
check(outcomePolicy({reviewed:false,flags:['partial_group']})==='pending','Draft outcome is not complete');

const badges = new Function(core+';return {reviewStatus,reviewMarker,needsExpertReview};')();
const mixed={reviewed:true,matches:{0:'1'},partial_matches:'2',flags:[]};
check(badges.reviewStatus(mixed)==='matched' && badges.reviewMarker(mixed)==='~','A full match keeps a mixed clip green with tilde');
check(badges.needsExpertReview(mixed),'Green mixed clip still counts toward expert review');
check(badges.reviewMarker({reviewed:true,matches:{0:'1'},flags:[]})==='✓','Straightforward full match keeps check');
check(badges.reviewMarker({reviewed:true,matches:{0:'1'},flags:['partial_group']})==='~','Confirmed subset is green with tilde');
check(!badges.needsExpertReview({reviewed:true,matches:{0:'1'},flags:['partial_group']}),'Confirmed subset needs no expert');

const autoFlags = new Function(core+';return synchronizeSelectionFlags;')();
const autoRefs=[{number:1,label:'alpha'},{number:2,label:'alpha'},{number:3,label:'beta'}];
const autoState={matches:{0:'1'},flags:['uncertain','unusable','other','no_match']};
autoFlags(autoState,autoRefs,autoRefs);
check(autoState.flags.includes('partial_group') && !autoState.flags.includes('no_match'),'Subset ticks existing outcome and positive clears conflicting no-match');
check(['uncertain','unusable','other'].every(f=>autoState.flags.includes(f)),'Manual expert issues are preserved');
autoState.matches={0:'1-2'};autoFlags(autoState,autoRefs,autoRefs);
check(!autoState.flags.includes('partial_group'),'All signers selected clears subset outcome');
autoState.matches={0:'1-3'};autoFlags(autoState,autoRefs,autoRefs);
check(autoState.flags.includes('multiple_labels'),'Several full-match classes ticks existing issue');
autoState.matches={0:'1'};autoState.partial_matches='2';autoFlags(autoState,autoRefs,autoRefs);
check(!autoState.flags.includes('partial_group') && !autoState.flags.includes('multiple_labels'),'Partial-covered signer and one full class clear stale automatic boxes');
autoState.matches={};autoState.partial_matches='';autoFlags(autoState,autoRefs,autoRefs);
check(!autoState.flags.includes('no_match'),'Empty draft never becomes an automatic negative');
