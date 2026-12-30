'use strict';
const $=id=>document.getElementById(id);
const grid=$('grid'), box=$('confirmBox'), selected=new Set();
let files=new Map(), shown=[], pos=0, urls=[], generation=0;
const kind=id=>/\.jpe?g$/i.test(id)?'JPEG':/\.rw2$/i.test(id)?'RW2':/\.(mp4|mov)$/i.test(id)?'视频':'';
function load(entries,label){
  files=new Map(entries.filter(([id])=>kind(id)));
  selected.clear();pos=0;$('type').value='';$('source').textContent=label;
  $('hint').textContent=files.size?'勾选要交付的照片。RAW 和视频会留在原处。':'没有找到 JPEG、RW2、MP4 或 MOV。';
  draw();
}
async function sample(){
  const seq=++generation,entries=[];
  for(let i=0;i<9;i++){
    const c=document.createElement('canvas');c.width=800;c.height=500;
    const ctx=c.getContext('2d'),h=[185,28,230,347,146,40,251,175,8][i];
    const g=ctx.createLinearGradient(0,0,700,500);
    g.addColorStop(0,'hsl('+h+' 57% 32%)');g.addColorStop(1,'hsl('+(h+38)+' 87% 74%)');
    ctx.fillStyle=g;ctx.fillRect(0,0,800,500);
    ctx.fillStyle='#fff7dfcc';ctx.beginPath();ctx.arc(190+(i*163)%430,137+i%3*50,78,0,7);ctx.fill();
    for(let k=0;k<4;k++){
      ctx.fillStyle='#0d172a50';ctx.beginPath();ctx.moveTo(0,500);
      for(let x=0;x<=800;x++)ctx.lineTo(x,293+k*49+56*Math.sin(x/134+i+k));
      ctx.lineTo(800,500);ctx.fill();
    }
    entries.push(['DEMO/P100000'+i+'.JPG',await new Promise(r=>c.toBlob(r,'image/jpeg',.92))]);
  }
  if(seq===generation)load(entries,'演示 · 9 张');
}
function draw(focus=false){
  urls.forEach(url=>URL.revokeObjectURL(url));urls=[];
  shown=[...files.keys()].filter(id=>!$('type').value||kind(id)===$('type').value);
  const start=Math.floor(pos/6)*6;
  grid.replaceChildren();
  $('prev').disabled=!start;$('next').disabled=start+6>=shown.length;
  $('page').textContent=(shown.length?start/6+1:0)+' / '+Math.ceil(shown.length/6);
  if(!shown.length)grid.textContent='无匹配素材';
  shown.slice(start,start+6).forEach((id,i)=>{
    const b=document.createElement('button'),on=selected.has(id);
    b.title=id;b.setAttribute('aria-pressed',String(on));
    const add=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;b.append(el);return el};
    if(kind(id)==='JPEG'){
      const img=add('img','');img.alt='';img.src=URL.createObjectURL(files.get(id));urls.push(img.src);
      img.onerror=()=>{const err=document.createElement('div');err.className='blank';err.textContent='无法预览';img.replaceWith(err)};
    } else add('div',kind(id)).className='blank';
    add('b',kind(id));if(on)add('em','✓');add('span',id).className='file';
    b.onfocus=()=>pos=start+i;
    b.onclick=()=>{pos=start+i;on?selected.delete(id):selected.add(id);draw(true)};
    grid.append(b);
  });
  const visible=new Set(shown),hidden=[...selected].filter(x=>!visible.has(x)).length;
  $('status').textContent='已选 '+selected.size+(hidden?' · 筛选隐藏 '+hidden:'');
  $('clear').disabled=!selected.size;$('send').disabled=![...selected].some(x=>kind(x)==='JPEG');
  if(focus)grid.children[pos-start]?.focus();
}
$('prev').onclick=()=>{pos-=pos%6+6;draw(true)};
$('next').onclick=()=>{pos+=6-pos%6;draw(true)};
$('type').onchange=()=>{pos=0;draw(true)};
$('clear').onclick=()=>{selected.clear();draw(true)};
$('demo').onclick=sample;
$('add').onclick=()=>$('folder').click();
$('folder').onchange=e=>{
  if(!e.target.files.length)return;
  generation++;
  const list=Array.from(e.target.files,f=>[f.webkitRelativePath,f]);
  load(list,'本机目录');e.target.value='';
};
grid.onkeydown=e=>{
  const d={ArrowLeft:-1,ArrowRight:1,ArrowUp:-3,ArrowDown:3}[e.key];
  if(!d)return;
  e.preventDefault();
  const pageStart=pos-pos%6,end=Math.min(pageStart+6,shown.length);
  if(d===3 && (pos%6>=3||end<=pageStart+3)){ $('type').focus();return; }
  if(d===-3&&pos%6<3)return;
  pos=Math.max(0,Math.min(pos+d,shown.length-1));draw(true);
};
document.onkeydown=e=>{
  if(box.open)return;
  if(e.key==='Escape')grid.children[pos%6]?.focus();
  if(e.target===document.body && e.key.startsWith('Arrow'))grid.children[pos%6]?.focus();
};
$('send').onclick=()=>{
  const items=plan([...files.keys()],[...selected]);
  const size=items.reduce((n,id)=>n+files.get(id).size,0);
  $('summary').textContent='导出 '+items.length+' 张 JPEG，跳过 '+(selected.size-items.length)+' 项，共 '+(size/1048576).toFixed(1)+' MB。包含筛选隐藏项。';
  $('save').disabled=size>128*1048576;
  if($('save').disabled)$('summary').textContent+=' 单批上限 128 MB，请分批。';
  box.showModal();
};
$('back').onclick=()=>box.close();
$('save').onclick=async()=>{
  $('save').disabled=true;
  const sources=files;
  try{
    const blob=await exportZip([...selected],async id=>new Uint8Array(await sources.get(id).arrayBuffer()),fflate);
    const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='Nova-JPEG.zip';link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    $('hint').textContent='已请求浏览器下载。请在下载列表确认保存。';
  }catch{ $('hint').textContent='导出失败，已保留选择。检查源文件后重试。'; }
  finally{box.close()}
};
sample();

$('manifest').onclick=()=>{
  const inputs=[...files.keys()], ids=[...selected];
  const data={cases:[{name:'本地选片',inputs,selected:ids,expected:plan(inputs,ids)}]};
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  a.download='Nova-selection.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  $('hint').textContent='清单含本次导入的相对路径和选择结果，不含图像。';
};
