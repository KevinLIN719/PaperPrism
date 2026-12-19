const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync('web/reading-export.js','utf8');
const context={};vm.createContext(context);vm.runInContext(code.slice(0,code.indexOf('const exportButton')),context);
const document=context.buildReadingExport({title:'论文 <script>alert(1)</script>',date:'2026-11-19',
  paras:[{page:2,text:'Current source changed.'}],summary:{tl_dr:['概括'],claims:[{claim:'作者假设',idx:0,strength:'中'}]},
  notes:[{text:'我的批注',idx:0}],bookmarks:[{page:4,question:'一个未解问题',color:'#ffffff',text:'Original bookmark text.'}],
  asks:[{q:'问题',a:'回答 #8',evidence:{legacy:false,invalid:[8],cited:[3],sources:[{idx:3,page:5,text:'Original answer input.'}]}},{pending:true,q:'进行中'}],
  figures:[{title:'图3D（一部分）',bounds:[.1,.2,.3,.4],result:{reading:'轴的含义',limits:'样本量未知'},sources:[{page:5,text:'Original caption.'}]}]});
const markdown=context.readingExportMarkdown(document),html=context.readingExportHTML(document);
const preview=context.exportSummary(document.sections);
assert(preview.includes('附 '+document.sources.length+' 份原文快照'));
assert(!preview.includes('论文概括中'));
const unresolved=context.buildReadingExport({paras:[],notes:[{idx:null,text:'pending'}]});
assert(context.exportSummary(unresolved.sections).includes('1 条批注仍待定位'));
assert(context.exportSummary(unresolved.sections).includes('1 条未附原文快照'));
assert(context.exportSummary([]).includes('共 0 条'));
for(const text of ['我的批注','一个未解问题','样本量未知','来源未核实','Original answer input.','Original bookmark text.','Original caption.','第 5 页']) {
  assert(markdown.includes(text));assert(html.includes(text));
}
assert(!markdown.includes('进行中'));
assert(!html.includes('<script>'));assert(html.includes('&lt;script&gt;'));
assert.strictEqual(document.sources.filter(s=>s.text==='Current source changed.').length,1);
for(const source of document.sources) assert(html.includes(`id="${source.id}"`));
assert(markdown.includes('旧记录待核对'));
const empty=context.buildReadingExport({title:'Empty',date:'today',paras:[]});assert.strictEqual(empty.sections.length,0);
const selected=context.buildReadingExport({title:'Math',paras:[{text:'private note source',page:1}],
  notes:[{idx:0,text:'excluded note'}],include:['公式'],entries:[
    {kind:'formula',title:'Scale',latex:'\\sqrt{d_k}',detail:'原始转写',text:'我的修正',tags:['实验'],page:4},
    {kind:'clip',detail:'excluded clip',source:{text:'private answer',page:7}}
  ]});
assert.equal(selected.sources.length,0);
const math=context.readingExportMarkdown(selected);
assert(math.includes('$$\n\\sqrt{d_k}\n$$')&&math.includes('我的修正')&&math.includes('#实验'));
assert(!math.includes('excluded')&&!math.includes('private'));
const sample=context.buildReadingExport({paras:[],entries:[{kind:'clip',title:'Table 5',page:2,
  source:{kind:'table-row',text:'Key · <Role>\n```\nValue · 0',page:2}}]});
assert(context.readingExportMarkdown(sample).includes('````text\nKey · <Role>\n```\nValue · 0\n````'));
assert(context.readingExportHTML(sample).includes('&lt;Role&gt;'));
console.log('PASS exports keep source snapshots, page references and uncertainty, deduplicate sources, omit pending answers and escape HTML');
