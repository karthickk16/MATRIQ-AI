/* Day 4: source-backed human review. Imported values are always text nodes. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const n = (tag, cls = '', text) => { const item = document.createElement(tag); item.className = cls; if (text !== undefined) item.textContent = String(text); return item; };
  const named = (tag, id, cls = '', text) => { const item = n(tag, cls, text); item.id = id; return item; };
  const fmt = value => value === null || value === undefined ? 'Unavailable' : new Intl.NumberFormat().format(value);
  const time = value => value ? new Date(value).toLocaleString() : 'Unknown';
  const readable = value => String(value ?? 'Unknown').replaceAll('_', ' ');
  const types = { POTENTIAL_DUPLICATE: 'Potential duplicate', REVIEW_REQUIRED: 'Review required', SPECIFICATION_CONFLICT: 'Specification conflict', LOW_SIMILARITY: 'Low similarity' };
  const names = { approvals: 'Approval Queue', unified: 'Unified Materials', analytics: 'Analytics & Reports', audit: 'Audit History', exports: 'Export Center' };
  const views = Object.fromEntries(['approvals','unified','audit'].map(key => [key, { page:1, size:20, token:0, loaded:false, total:0 }]));
  let metrics = null, metricsToken = 0, drawerToken = 0, opener, detail = null, busy = false, workspaceBusy = false, matchingBusy = false, confirmation = null, retry = null;
  let exportBusy = false;
  const status = (id, message, error = false) => { const item = $(id); item.textContent = message; item.hidden = !message; item.className = error ? 'notice error' : 'notice success'; };
  function button(label, action, cls = 'secondary', id) { const item = n('button', `button ${cls}`, label); item.type='button'; if(id) item.id=id; item.addEventListener('click', action); return item; }
  function link(text, hash) { const item = n('a','text-link',text); item.href = `#${hash}`; return item; }
  async function api(path, options = {}, download = false) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), options.method === 'POST' ? 120000 : 45000);
    try {
      const response = await fetch(path, { ...options, signal:controller.signal });
      if (!response.ok) {
        const data = await response.json().catch(() => ({})), d = data.detail;
        const message = typeof d === 'string' ? d : Array.isArray(d) ? d.map(item => item.msg).join('; ') : d?.message || `Request failed (HTTP ${response.status}).`;
        const reasons = [...(d?.conflicting_attributes || []), ...(d?.missing_or_ambiguous_attributes || [])].map(item => `${readable(item.attribute)}: ${readable(item.reason)}`).join('; ');
        throw new Error(message + (reasons ? ` ${reasons}` : ''));
      }
      return download ? response : await response.json();
    } catch(error) {
      if (error.name === 'AbortError') throw new Error('Request timed out. A decision may have committed. Refresh before retrying; unchanged retries retain the same idempotency key.');
      if (error instanceof TypeError) throw new Error('Cannot reach the backend. Check the connection and refresh.');
      throw error;
    } finally { clearTimeout(timer); }
  }
  function select(label, id, options) {
    const wrap=n('label','',label), item=named('select',id);
    options.forEach(([value,text]) => item.add(new Option(text,value)));
    wrap.append(item); return wrap;
  }
  function input(label,id,type='search',max=200) {
    const wrap=n('label','',label), item=named('input',id); item.type=type; item.maxLength=max; wrap.append(item); return wrap;
  }
  function fillSelect(id, values, caption) {
    const item=$(id), before=item.value;
    item.replaceChildren(new Option(caption,''));
    [...new Set(values.filter(value => value !== null && value !== undefined && value !== ''))].sort().forEach(value => item.add(new Option(value,value)));
    if ([...item.options].some(option => option.value === before)) item.value=before;
  }
  function metricGrid(parent, prefix, items) {
    const grid=n('div','stats-grid governance-metrics');
    items.forEach(([id,label,scope]) => { const card=n('article','stat-card'); card.append(n('div','stat-top',label),named('div',`${prefix}-${id}`,'stat-value','—'),n('div','stat-foot',scope)); grid.append(card); });
    parent.append(grid);
  }
  function section(key, subtitle) {
    const page=named('section',`page-${key}`,'page governance-page'); page.hidden=true; page.setAttribute('aria-labelledby',`${key}-title`);
    const heading=n('div','page-heading'), text=n('div'); text.append(n('div','eyebrow','HARMONIZATION WORKSPACE'),named('h1',`${key}-title`,'',names[key]),n('p','',subtitle));
    heading.append(text,button('Refresh',() => refreshPage(key),'secondary',`${key}-refresh`));
    page.append(heading);
    const error=named('div',`${key}-error`,'notice error'); error.hidden=true; error.setAttribute('role','alert');
    const loading=named('div',`${key}-loading`,'loading-line','Loading database records…'); loading.hidden=true; loading.setAttribute('role','status');
    page.append(error,loading); $('main-content').append(page); return page;
  }
  function listPanel(page, key, headers) {
    const panel=n('article','panel'), toolbar=named('div',`${key}-toolbar`,'governance-toolbar');
    const table=n('table','governance-table'), head=n('thead'), tr=n('tr');
    headers.forEach(text => { const th=n('th','',text); th.scope='col'; tr.append(th); }); head.append(tr);
    table.append(n('caption','',`${names[key]} · actual stored records`),head,named('tbody',`${key}-body`));
    const scroll=n('div','table-scroll'); scroll.tabIndex=0; scroll.setAttribute('aria-label',`${names[key]} table, scroll horizontally for all columns`); scroll.append(table);
    const empty=named('div',`${key}-empty`,'empty-state','No records yet.'); empty.hidden=true;
    const paging=n('div','pagination'), info=named('span',`${key}-info`); info.setAttribute('aria-live','polite');
    const controls=n('div','pagination-controls'); controls.append(select('Rows per page',`${key}-size`,[['10','10'],['20','20'],['50','50']]),button('Previous',() => {views[key].page--;loadList(key);},'secondary',`${key}-previous`),button('Next',() => {views[key].page++;loadList(key);},'secondary',`${key}-next`));
    paging.append(info,controls); panel.append(toolbar,scroll,empty,paging); page.append(panel); $(`${key}-size`).value='20';
    $(`${key}-size`).addEventListener('change',() => { views[key].size=Number($(`${key}-size`).value);views[key].page=1;loadList(key); });
    return toolbar;
  }
  // Build only the new screens, leaving existing Day 1–3 markup intact.
  const nav=document.querySelector('nav[aria-label="Main navigation"]');
  for (const [key,icon] of [['unified','i-database'],['audit','i-clipboard'],['exports','i-file']]) {
    const item=n('a','nav-item'); item.href=`#${key}`; item.dataset.page=key;
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'); svg.classList.add('icon'); svg.setAttribute('aria-hidden','true');
    const use=document.createElementNS(svg.namespaceURI,'use'); use.setAttribute('href',`#${icon}`); svg.append(use); item.append(svg,n('span','',names[key]));
    if(key==='unified') document.querySelector('nav [data-page="analytics"]').before(item); else nav.append(item);
  }
  const approvalPage=section('approvals','Review source evidence before mapping materials. Similarity is not calibrated confidence.');
  metricGrid(approvalPage,'approval', [['pending','Pending','Candidate pairs · displayed run'],['approved','Approved','Candidate pairs · displayed run'],['rejected','Rejected','Candidate pairs · displayed run'],['deferred','Deferred','Candidate pairs · displayed run']]);
  approvalPage.append(named('div','approvals-scope','panel governance-scope','Loading matching scope…'));
  const toolbar=listPanel(approvalPage,'approvals',['Left source material','Right source material','Similarity / 100','Classification','Review status','Details']);
  toolbar.append(input('Search codes, descriptions or sources','approvals-search'),select('Decision status','approvals-status',[['','All statuses'],...['pending','approved','rejected','deferred'].map(s=>[s,readable(s)])]),select('Category','approvals-category',[['','All categories']]),select('CPSE source','approvals-source',[['','All sources']]),select('Sort','approvals-sort',[['score_desc','Highest similarity'],['score_asc','Lowest similarity'],['newest','Newest candidate'],['oldest','Oldest candidate'],['status','Review status']]));
  const unifiedPage=section('unified','Canonical descriptions and source mappings created only after human approval.');
  const unifiedToolbar=listPanel(unifiedPage,'unified',['Unified code','Canonical description','Category','Mapped records','CPSE coverage','Created','Details']);
  unifiedToolbar.append(input('Search codes or descriptions','unified-search'),select('Category','unified-category',[['','All categories']]),select('CPSE source','unified-source',[['','All sources']]));
  const analyticsPage=section('analytics','Record-level prototype metrics and run-scoped pair counts. No financial savings or industrial validation is implied.');
  metricGrid(analyticsPage,'analytics',[['coverage','Harmonization coverage','Mapped records / all source records'],['mapped','Mapped source records','Record count · persisted mappings'],['groups','Unified material groups','Group count'],['total','Imported source records','Record count · includes duplicates']]);
  analyticsPage.append(named('p','analytics-scope','panel governance-scope'));
  const charts=named('div','analytics-charts','governance-charts'); analyticsPage.append(charts);
  const links=n('div','governance-footer-links'); links.append(link('Open export center','exports'),link('Inspect audit history','audit')); analyticsPage.append(links);
  const auditPage=section('audit','Append-only decision history. Reviewer identifiers are demo attribution, not authenticated identities.');
  const auditToolbar=listPanel(auditPage,'audit',['Reviewer','Action','Decision reason','Candidate / sources','Unified code','UTC timestamp']);
  auditToolbar.append(input('Exact reviewer identifier','audit-reviewer','text'),select('Action','audit-action',[['','All actions'],...['approved','rejected','deferred'].map(s=>[s,readable(s)])]),input('Unified group ID (optional)','audit-unified_id','number'));
  $('audit-unified_id').min='1';
  const exportPage=section('exports','Download actual database snapshots. XLSX stores identifiers as text; import CSV code columns as Text to keep leading zeros.');
  const exportScope=n('div','panel governance-export-scope'); exportScope.append(named('p','exports-scope','','Latest completed matching run is used for pair exports.'));
  const exportCheck=input('Export the displayed completed matching run (otherwise latest completed)','exports-current-run','checkbox'); exportScope.append(exportCheck); exportPage.append(exportScope);
  const exportGrid=n('div','export-grid');
  for(const [dataset,title,copy] of [['materials','Original materials','Original codes, descriptions and import provenance.'],['normalized','Normalized materials','Original fields, derived descriptions, technical attributes and warnings.'],['matches','Matching results','Similarity components, classification and current review state.'],['conflicts','Specification conflicts','Conflicting specifications and source evidence.'],['unified','Unified material master','Canonical fields and their seed source provenance.'],['mappings','Source-to-unified-code mappings','Source records, stored approved interpretation and technical evidence.'],['audit','Approval audit history','Stored reviewer decisions, reasons, UTC times and validation evidence.']]) {
    const card=n('article','panel export-card'); card.append(n('h2','',title),n('p','',copy)); const actions=n('div','governance-actions');
    for(const format of ['csv','xlsx']) actions.append(button(`Download ${format.toUpperCase()}`,event => download(dataset,format,event.currentTarget),'secondary',`export-${dataset}-${format}`));
    card.append(actions); exportGrid.append(card);
  }
  const exportFeedback=named('p','exports-feedback'); exportFeedback.setAttribute('role','status'); exportPage.append(exportGrid,exportFeedback);
  const dashboard=n('div','governance-dashboard'); metricGrid(dashboard,'dashboard',[['approvals','Pending approvals','Pairs · latest completed run'],['unified','Unified materials','Persisted unified groups'],['coverage','Harmonization coverage','Mapped / total source records']]);
  dashboard.append(named('p','dashboard-governance-scope','governance-summary','Loading approval metrics…')); $('dashboard-matching-scope').after(dashboard);

  const dialog=named('dialog','governance-dialog','attributes-drawer governance-drawer'); dialog.setAttribute('aria-labelledby','governance-dialog-title');
  const dialogHeader=n('header','drawer-header'); dialogHeader.append(named('h2','governance-dialog-title','','Review material pair'),button('Close',() => {if(!busy)dialog.close();},'secondary','governance-close'));
  const dialogBody=n('div','drawer-body'); const dialogError=named('div','governance-dialog-error','notice error'); dialogError.hidden=true; dialogError.setAttribute('role','alert');
  dialogBody.append(dialogError,named('div','governance-detail')); dialog.append(dialogHeader,dialogBody); document.body.append(dialog);
  function rawJSON(title,value,parent) { const box=n('details'); box.append(n('summary','',title),n('pre','governance-json',JSON.stringify(value,null,2))); parent.append(box); }
  function badge(text) {return n('span',`state-badge ${text==='approved'?'normalized':text==='rejected'?'failed':text==='deferred'?'warning':'raw'}`,readable(text));}
  function sourceCell(record) { const cell=n('td','pair-material'); cell.append(n('strong','material-code',record.source_material_code),n('span','source-tag',record.source_cpse),n('p','',record.description));return cell; }
  function textCell(value) {return n('td','',value ?? 'Unknown');}
  function scope(run) { return !run ? 'No completed matching run. Normalize materials and run matching first.' : `Run #${run.id} · ${time(run.completed_at || run.created_at)} · algorithm ${run.algorithm_version}. ${run.stale ? 'STALE: source data or rules changed. Normalize and run matching again before approval.' : 'Snapshot is current at last refresh; the backend revalidates each approval.'}`; }

  async function loadMetrics() {
    const token=++metricsToken;
    $('analytics-loading').hidden=false;$('analytics-refresh').disabled=true;$('exports-refresh').disabled=true;
    try {
      const value=await api('/api/analytics'); if(token!==metricsToken)return; metrics=value;
      for(const key of ['pending','approved','rejected','deferred']) $(`approval-${key}`).textContent=fmt(value.decisions_current_run[key]);
      $('dashboard-approvals').textContent=fmt(value.decisions_current_run.pending); $('dashboard-unified').textContent=fmt(value.unified_material_groups);
      const coverage=value.harmonization_coverage_pct===null?'Not available':`${value.harmonization_coverage_pct.toFixed(1)}%`;
      $('dashboard-coverage').textContent=coverage; $('analytics-coverage').textContent=coverage;
      for(const [id,key] of [['mapped','mapped_source_records'],['groups','unified_material_groups'],['total','total_imported_source_records']]) $(`analytics-${id}`).textContent=fmt(value[key]);
      $('dashboard-governance-scope').textContent=`${scope(value.matching.run)} Coverage counts persisted assignments, including mappings that may need revalidation.`;
      $('approvals-scope').textContent=scope(value.matching.run); $('analytics-scope').textContent=scope(value.matching.run)+' Charts distinguish source records, candidate pairs and conflicting attribute occurrences. Coverage is persisted assignment coverage, not a validation score.';
      $('exports-scope').textContent=scope(value.matching.run)+' Pair exports retain run configuration and provenance; originals/normalized/master/mappings/audit use their current stored tables.';
      $('exports-current-run').disabled=!value.matching.run;
      const facets=value.matching.facets;
      fillSelect('approvals-category',facets.categories,'All categories'); fillSelect('approvals-source',facets.sources,'All sources');
      fillSelect('unified-category',value.unified_category_distribution.map(item=>item.normalized_category),'All categories');
      fillSelect('unified-source',value.cpse_source_distribution.map(item=>item.source_cpse),'All sources');
      renderCharts(value); status('analytics-error',''); status('exports-error','');
    } catch(error) {
      if(token!==metricsToken)return; metrics=null;
      for(const id of ['dashboard-approvals','dashboard-unified','dashboard-coverage','analytics-coverage','analytics-mapped','analytics-groups','analytics-total',...['pending','approved','rejected','deferred'].map(s=>`approval-${s}`)]) $(id).textContent='Unavailable';
      $('dashboard-governance-scope').textContent=error.message; $('analytics-charts').replaceChildren(); status('analytics-error',error.message,true); $('approvals-scope').textContent='Review metrics unavailable. Refresh to reconnect.';
      $('analytics-scope').textContent='Run scope is unavailable. Refresh to reconnect.';
      $('exports-scope').textContent='Matching run is unavailable. Refresh before exporting a pinned run.';
      $('exports-current-run').disabled=true;
      if(location.hash==='#exports')status('exports-error',error.message,true);
    } finally {if(token===metricsToken){$('analytics-loading').hidden=true;$('analytics-refresh').disabled=false;$('exports-refresh').disabled=false;}}
  }
  function renderCharts(value) {
    const container=$('analytics-charts'); container.replaceChildren();
    const datasets=[['Material category distribution','Source records',value.material_category_distribution.map(item=>[item.category || 'Uncategorized',item.source_records])],['CPSE source distribution','Source records',value.cpse_source_distribution.map(item=>[item.source_cpse,item.source_records])],['Matching classification distribution','Candidate pairs · displayed completed run',Object.entries(value.matching.classification_counts).map(([k,v])=>[types[k] || k,v])],['Approval status distribution','Candidate pairs · displayed completed run',Object.entries(value.decisions_current_run)],['Conflict attribute distribution','Conflicting attribute occurrences · a pair may contribute several',value.conflict_attribute_distribution.map(item=>[readable(item.attribute),item.conflicting_attribute_occurrences])]];
    datasets.forEach(([title,unit,rows]) => {
      const card=n('article','panel governance-chart'); card.append(n('h2','',title),n('p','',unit)); const list=n('ul','governance-bars'), max=Math.max(1,...rows.map(row=>row[1]));
      rows.forEach(([label,count])=>{const li=n('li'), summary=n('div','governance-bar-label'); summary.append(n('span','',readable(label)),n('strong','',fmt(count))); const track=n('div','governance-track'),fill=n('div','governance-fill'); track.setAttribute('aria-hidden','true'); fill.style.width=`${count/max*100}%`;track.append(fill);li.append(summary,track);li.title=`${label}: ${fmt(count)} ${unit}`;list.append(li);});
      if(!rows.length) card.append(n('p','','No stored data for this distribution.'));card.append(list);container.append(card);
    });
  }
  async function loadList(key) {
    const view=views[key], token=++view.token; $(`${key}-loading`).hidden=false; status(`${key}-error`,''); $(`${key}-previous`).disabled=true; $(`${key}-next`).disabled=true;
    const params=new URLSearchParams({limit:view.size,offset:(view.page-1)*view.size});
    const fields=key==='approvals'?['search','status','category','source','sort']:key==='unified'?['search','category','source']:['reviewer','action','unified_id'];
    fields.forEach(field=>{const value=$(`${key}-${field}`).value.trim();if(value)params.set(field,value);});
    try {
      const result=await api(`/api/${key==='unified'?'unified-materials':key==='audit'?'audit-log':'approvals'}?${params}`);if(token!==view.token)return;
      view.total=result.total; view.loaded=true;
      if(view.page>1 && (view.page-1)*view.size>=result.total) {view.page=1;return loadList(key);}
      if(key==='approvals') $('approvals-scope').textContent=scope(result.run);
      const rows=result.items.map(row=>renderRow(key,row)); $(`${key}-body`).replaceChildren(...rows);
      $(`${key}-empty`).hidden=rows.length>0; $(`${key}-empty`).textContent=key==='approvals'?'No candidate pairs for these filters. Normalize and run matching if no completed run exists.':key==='unified'?'No unified materials for these filters. The first approved compatible pair creates a real unified code.':'No stored audit events for these filters.';
      const pages=Math.max(1,Math.ceil(result.total/view.size)); $(`${key}-info`).textContent=`${fmt(result.total)} ${key==='approvals'?'candidate pairs':key==='unified'?'unified groups':'decision events'} · Page ${view.page} of ${pages}`;
      $(`${key}-previous`).disabled=view.page===1; $(`${key}-next`).disabled=view.page>=pages;
    } catch(error) {if(token!==view.token)return;view.loaded=false;$(`${key}-body`).replaceChildren();$(`${key}-empty`).hidden=true;$(`${key}-info`).textContent='Records unavailable';status(`${key}-error`,error.message,true);}
    finally {if(token===view.token)$(`${key}-loading`).hidden=true;}
  }
  function renderRow(key,row) {
    const tr=n('tr');
    if(key==='approvals') {
      tr.dataset.candidateId=row.id;
      tr.append(sourceCell(row.left_snapshot),sourceCell(row.right_snapshot),textCell(`${row.combined_score.toFixed(2)} / 100`),textCell(types[row.classification]||row.classification)); const cell=n('td');cell.append(badge(row.review_status));const action=n('td');action.append(button('View Details',event=>openReview(row.id,event.currentTarget)));tr.append(cell,action);
    } else if(key==='unified') {
      tr.append(textCell(row.unified_code),textCell(row.canonical_description),textCell(row.normalized_category),textCell(row.mapped_source_records),textCell(`${row.distinct_cpse_sources} distinct CPSEs`),textCell(time(row.created_at))); const action=n('td');action.append(button('View Details',event=>openGroup(row.id,event.currentTarget)));tr.append(action);
    } else {
      tr.append(textCell(row.reviewer),textCell(readable(row.action)),textCell(row.reason)); const candidate=n('td');candidate.append(button(`#${row.candidate_id}`,event=>openReview(row.candidate_id,event.currentTarget)),n('p','',`Source IDs ${row.left_material_id} / ${row.right_material_id}`));const code=n('td'); if(row.unified_code)code.append(button(row.unified_code,event=>openGroup(row.unified_material_id,event.currentTarget)));else code.textContent='No mapping';tr.append(candidate,code,textCell(row.created_at));
    }
    const headings=[...document.querySelectorAll(`#page-${key} thead th`)];
    [...tr.children].forEach((cell,index)=>cell.dataset.label=headings[index].textContent);
    return tr;
  }
  function openDrawer(title, trigger) {
    opener=trigger;const token=++drawerToken;detail=null;confirmation=null;retry=null;
    $('governance-dialog-title').textContent=title;$('governance-detail').replaceChildren(n('p','loading-line','Loading stored details…'));status('governance-dialog-error','');
    if(!dialog.open)dialog.showModal();document.body.classList.add('modal-open'); return token;
  }
  function attribute(value) {
    if(value===null || value===undefined)return n('p','','Unknown / not supplied');
    if(Array.isArray(value))return n('p','',value.map(readable).join('; ') || 'None');
    if(typeof value!=='object')return n('p','',value);
    const wrap=n('div','pair-attribute');wrap.append(n('strong','attribute-value',`${Array.isArray(value.value)?value.value.join(' × '):value.value ?? 'Unknown'}${value.unit?' '+value.unit:''}`));
    if(value.system || value.meaning)wrap.append(n('p','attribute-qualifiers',`${value.system || ''} ${readable(value.meaning || '')}`));
    if(value.ambiguous)wrap.append(n('p','notice review-notice','Ambiguous specification'));
    for(const evidence of value.evidence || [])wrap.append(n('blockquote','source-evidence',`${evidence.text ?? 'Unknown evidence'}${evidence.reference?' · '+evidence.reference:''}`));
    return wrap;
  }
  function comparison(entry) {
    const box=n('article',`pair-specification ${entry.reason?.includes('different')?'has-conflict':''}`);box.append(n('h4','',readable(entry.attribute)),n('p','spec-reason',readable(entry.reason)));const sides=n('div','pair-columns');
    ['left','right'].forEach(side=>{const col=n('div','spec-side');col.append(n('strong','',`${side} value`),attribute(entry[side]));sides.append(col);});box.append(sides);return box;
  }
  async function openReview(id,trigger) {
    const token=openDrawer(`Candidate #${id} · human review`,trigger);
    try {
      const [candidate,stats]=await Promise.all([api(`/api/matches/${id}`),api('/api/matching/stats')]);if(token!==drawerToken || !dialog.open)return;
      detail=candidate;detail.historical=candidate.run.id!==stats.run?.id;
      const content=$('governance-detail');content.replaceChildren(named('p','governance-review-state','governance-review-state',`${types[candidate.classification]} · ${readable(candidate.review_status)} · Algorithm ${candidate.run.algorithm_version}`),n('p','governance-summary',scope(candidate.run)));
      const scores=n('div','pair-score-grid'); for(const [label,key] of [['TF-IDF cosine','cosine_similarity'],['RapidFuzz','rapidfuzz_similarity'],['Combined similarity','combined_score']]) {const card=n('article','pair-score-card');card.append(n('span','',label),n('strong','',`${candidate[key].toFixed(2)} / 100`));scores.append(card);}content.append(scores,n('p','governance-summary','Similarity scores are not calibrated confidence. Technical conflicts override text similarity.'));
      const pair=n('div','pair-columns');
      for(const side of ['left','right']) {const record=candidate[`${side}_snapshot`],col=n('section','comparison-column');col.append(n('h3','',`${side} · ${record.source_cpse}`),n('strong','material-code',record.source_material_code),n('h4','','Original description'),n('p','',record.description),n('h4','','Normalized description'),n('p','',record.normalized_description),n('p','governance-summary',`Category: ${record.normalized_category ?? 'Unknown'} · UOM: ${record.normalized_uom ?? 'Unknown'} · Source ID: ${record.id}`));
        const attrs=n('details');attrs.append(n('summary','','All extracted technical attributes'));for(const [name,value] of Object.entries(record.extracted_attributes || {})){const item=n('div','attribute-card');item.append(n('h4','',readable(name)),attribute(value));attrs.append(item);}col.append(attrs);pair.append(col);}
      content.append(pair);
      for(const [title,key] of [['Matching attributes and evidence','matching_attributes'],['Conflicting values and evidence','conflicting_attributes'],['Missing or ambiguous specifications','missing_or_ambiguous_attributes']]){const block=n('section','drawer-section');block.append(n('h3','',title));block.append(...(candidate[key].length?candidate[key].map(comparison):[n('p','governance-summary','None reported for this pair.')]));content.append(block);}
      content.append(n('p','governance-summary',candidate.explanation.summary));if(candidate.review_decision)rawJSON('Stored decision and evidence',candidate.review_decision,content);
      reviewForm(content); syncDecision();
    }catch(error){if(token===drawerToken)status('governance-dialog-error',error.message,true);}
  }
  function reviewForm(content) {
    const form=named('form','review-form','review-form');form.addEventListener('submit',event=>event.preventDefault());
    form.append(n('h3','','Record a human decision'),n('p','governance-form-note','Reviewer and verifier names are demo attribution. Independently verify evidence outside this application. Original imported records are never rewritten.'));
    form.append(input('Reviewer identifier (required)','reviewer','text'),n('label','','Decision reason (required)'));
    const reason=named('textarea','review-reason');reason.maxLength=2000;form.lastChild.append(reason);
    const evidence=n('details');evidence.append(n('summary','','Independently verified evidence (advanced)'),n('p','','Only supply evidence already verified outside this application. Never invent values or use generated evidence. Known conflicting facts cannot be overridden. Evidence for existing mappings is immutable.'));
    const docs=n('a','governance-inline-link','Evidence request schema in API documentation');docs.href='/docs#/Day%204%20governance/decision_api_approvals__candidate_id__decision_post';docs.target='_blank';docs.rel='noopener';evidence.append(docs);
    const label=n('label','','Technical evidence bundles (JSON array, optional)'),area=named('textarea','review-evidence','evidence-json');area.placeholder='Leave empty unless independently verified evidence is available.';area.maxLength=60000;label.append(area);evidence.append(label);form.append(evidence);
    const blocked=named('p','approval-blocked','notice review-notice');blocked.setAttribute('role','status');form.append(blocked);
    const actions=n('div','governance-actions');actions.append(button('Approve',()=>prepare('approved'),'primary','review-approve'),button('Reject',()=>prepare('rejected'),'danger','review-reject'),button('Defer',()=>prepare('deferred'),'secondary','review-defer'));form.append(actions);
    const confirm=named('div','review-confirmation','governance-confirm');confirm.hidden=true;confirm.append(named('p','review-confirmation-copy'),button('Confirm approval',submitDecision,'primary','review-confirm'),button('Cancel approval',()=>{confirmation=null;confirm.hidden=true;$('review-approve').focus();}));form.append(confirm);
    const feedback=named('p','review-feedback');feedback.setAttribute('role','status');form.append(feedback);content.append(form);
    $('reviewer').required=true;$('review-reason').required=true;$('reviewer').maxLength=200;
    ['reviewer','review-reason','review-evidence'].forEach(id=>$(id).addEventListener('input',()=>{confirmation=null;$('review-confirmation').hidden=true;syncDecision();}));
  }
  function syncDecision() {
    if(!detail || !$('review-approve'))return;
    const hard=detail.classification==='SPECIFICATION_CONFLICT' || detail.run.stale || detail.historical;
    const missing=detail.missing_or_ambiguous_attributes.length>0;
    const supplied=$('review-evidence').value.trim();
    const message=detail.classification==='SPECIFICATION_CONFLICT'?'Approval blocked: known technical specification conflict. Reject or defer this candidate.':detail.run.stale || detail.historical?'Approval blocked: stale or historical matching results. Normalize and run matching again.':missing?'Critical specifications are missing or ambiguous. Approval requires independently verified technical evidence; otherwise reject or defer. Backend validation remains authoritative.':'Backend revalidates the current records and every group member before approval.';
    $('approval-blocked').textContent=message;
    $('review-approve').disabled=busy || workspaceBusy || matchingBusy || hard || (missing && !supplied);
    const terminal=detail.review_status==='approved';
    for(const action of ['reject','defer'])$(`review-${action}`).disabled=busy || terminal;
    $('governance-close').disabled=busy;
    for(const id of ['reviewer','review-reason','review-evidence'])$(id).disabled=busy;
    $('review-confirm').disabled=busy || hard || workspaceBusy || matchingBusy;
  }
  function prepare(action) {
    if(busy || !$('review-form').reportValidity())return;
    if(!$('reviewer').value.trim() || !$('review-reason').value.trim()){status('review-feedback','Enter a nonblank reviewer identifier and decision reason.',true);return;}
    let evidence=[];
    try { if(action==='approved' && $('review-evidence').value.trim()){evidence=JSON.parse($('review-evidence').value);if(!Array.isArray(evidence))throw new Error();} }
    catch{status('review-feedback','Technical evidence must be a valid JSON array matching the backend schema.',true);return;}
    const payload={action,reviewer:$('reviewer').value.trim(),reason:$('review-reason').value.trim(),technical_evidence:evidence};
    confirmation={id:detail.id,payload};
    if(action==='approved'){$('review-confirmation-copy').textContent=`Approve candidate #${detail.id} as ${payload.reviewer}? The backend will validate the pair and may create or extend a persistent unified group. Reason: ${payload.reason}`;$('review-confirmation').hidden=false;$('review-confirm').focus();}
    else submitDecision();
  }
  async function submitDecision() {
    if(busy || !confirmation)return;
    const selected=confirmation, signature=JSON.stringify(selected);if(!retry || retry.signature!==signature)retry={signature,key:crypto.randomUUID()};
    busy=true;syncDecision();status('review-feedback','Saving decision…');
    try {
      const result=await api(`/api/approvals/${selected.id}/decision`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...selected.payload,idempotency_key:retry.key})});
      detail.review_status=result.decision.action;confirmation=null;retry=null;$('review-confirmation').hidden=true;
      $('governance-review-state').textContent=`${types[detail.classification]} · ${readable(detail.review_status)} · Algorithm ${detail.run.algorithm_version}`;
      status('review-feedback',`${readable(result.decision.action)} · decision #${result.decision.id}. ${result.decision.unified_material_id?`Unified group #${result.decision.unified_material_id}.`:''} Stored at ${result.decision.created_at}.`);
      Object.values(views).forEach(view=>view.loaded=false); await Promise.all([loadMetrics(),loadList('approvals')]);
      // Existing matching UI refreshes its real ledger projection through this event.
      window.dispatchEvent(new CustomEvent('matriq:workspace-refreshed'));
    }catch(error){status('review-feedback',error.message,true);}
    finally{busy=false;syncDecision();}
  }
  async function openGroup(id,trigger) {
    const token=openDrawer(`Unified material #${id}`,trigger);
    try {
      const group=await api(`/api/unified-materials/${id}`);if(token!==drawerToken || !dialog.open)return;
      const content=$('governance-detail');content.replaceChildren(n('h3','material-code',group.unified_code),n('p','',group.canonical_description),n('p','governance-summary',`${group.normalized_category} · ${group.mapped_source_records} source records · ${group.distinct_cpse_sources} distinct CPSEs · Created ${time(group.created_at)} by ${group.created_by}`));
      if(group.needs_revalidation)content.append(n('p','notice review-notice','Current source or normalization details changed. This persisted mapping needs revalidation; it is not a new equivalence certificate.'));
      rawJSON('Canonical specifications',group.canonical_specifications,content);rawJSON('Canonical source provenance',group.canonical_provenance,content);
      for(const member of group.members){const raw=member.member_snapshot.source,card=n('section','attribute-card');card.append(n('h3','material-code',raw.source_material_code),n('span','source-tag',raw.source_cpse),n('p','',raw.description),n('p','governance-summary',`Source ID ${member.material_id} · Mapping decision #${member.approval_decision_id} · ${member.created_at} · ${raw.source_filename}`));rawJSON('Original approved source and interpretation',member.member_snapshot,card);if(member.technical_evidence)rawJSON('Independently supplied evidence',member.technical_evidence,card);content.append(card);}
      const history=link('View all associated approval events','audit');history.addEventListener('click',()=>{$('audit-unified_id').value=String(id);views.audit.page=1;views.audit.loaded=false;dialog.close();if(location.hash==='#audit')loadList('audit');});content.append(history);
    }catch(error){if(token===drawerToken)status('governance-dialog-error',error.message,true);}
  }
  async function download(dataset,format,trigger) {
    if(exportBusy)return;exportBusy=true;const label=trigger.textContent;trigger.textContent='Preparing…';document.querySelectorAll('.export-card button').forEach(item=>item.disabled=true);status('exports-error','');$('exports-feedback').textContent='Generating a file from stored records…';
    try {
      const params=new URLSearchParams({dataset,format});
      if(['matches','conflicts'].includes(dataset) && $('exports-current-run').checked){
        if(!metrics?.matching.run)throw new Error('Refresh matching run metadata before exporting the pinned run. No file was requested.');
        params.set('run_id',metrics.matching.run.id);
      }
      const response=await api(`/api/export?${params}`,{},true),blob=await response.blob();
      const filename=response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || `matriq-${dataset}.${format}`;
      const url=URL.createObjectURL(blob),anchor=n('a');anchor.href=url;anchor.download=filename;document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);$('exports-feedback').textContent=`Downloaded ${filename} (${fmt(blob.size)} bytes).`;
    }catch(error){$('exports-feedback').textContent='';status('exports-error',error.message,true);}
    finally{exportBusy=false;trigger.textContent=label;document.querySelectorAll('.export-card button').forEach(item=>item.disabled=false);}
  }
  async function refreshPage(key) { if(key==='analytics' || key==='exports')return loadMetrics(); if(views[key])await Promise.all([loadMetrics(),loadList(key)]); }
  for(const key of Object.keys(views)) {
    let debounce;
    for(const control of $(`${key}-toolbar`).querySelectorAll('input,select'))control.addEventListener(control.tagName==='INPUT'?'input':'change',()=>{clearTimeout(debounce);views[key].page=1;debounce=setTimeout(()=>loadList(key),control.tagName==='INPUT'?180:0);});
  }
  dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});
  dialog.addEventListener('close',()=>{drawerToken++;detail=null;document.body.classList.remove('modal-open');if(opener?.isConnected)opener.focus();else $('main-content').focus({preventScroll:true});});
  dialog.addEventListener('keydown',event=>{if(event.key!=='Tab')return;const controls=[...dialog.querySelectorAll('button,input,textarea,select,a[href],summary')].filter(item=>!item.disabled && item.getClientRects().length);const first=controls[0],last=controls.at(-1);if(event.shiftKey && document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey && document.activeElement===last){event.preventDefault();first.focus();}});
  window.addEventListener('hashchange',()=>{const key=location.hash.slice(1);if(views[key])loadList(key);if(key==='analytics'||key==='exports')loadMetrics();});
  window.addEventListener('matriq:workspace-refreshed',()=>{Object.values(views).forEach(view=>view.loaded=false);loadMetrics();const key=location.hash.slice(1);if(views[key])loadList(key);});
  window.addEventListener('matriq:workspace-busy',event=>{workspaceBusy=event.detail.busy;syncDecision();});
  window.addEventListener('matriq:matching-busy',event=>{matchingBusy=event.detail.busy;syncDecision();if(!matchingBusy)loadMetrics();});
  loadMetrics(); const initial=location.hash.slice(1);if(views[initial])loadList(initial);
})();
