const fs=require('node:fs'), assert=require('node:assert/strict');
const {plan,exportZip}=require('./core.js');
const zip=require('./vendor/fflate.js');
let count=0;
for(const f of fs.readdirSync('.').filter(x=>/^nova-fixtures.*\.json$/.test(x))){
  for(const c of JSON.parse(fs.readFileSync(f)).cases){
    assert.deepEqual(plan(c.inputs,c.selected),c.expected,c.name); count++;
  }
}
assert.throws(()=>plan([],['x.jpg']));
for(const path of ['../x.jpg','/x.jpg','c:/x.jpg','a\\x.jpg','a/../b.jpg','a//b.jpg'])assert.throws(()=>plan([path],[path]));
(async()=>{
  const inputs=['A/1.JPG','B/1.JPG','B/1.RW2'];
  const blob=await exportZip(inputs,async id=>new TextEncoder().encode(id),zip);
  const content=zip.unzipSync(new Uint8Array(await blob.arrayBuffer()));
  assert.deepEqual(Object.keys(content),inputs.slice(0,2));
  for(const [k,v] of Object.entries(content))assert.equal(Buffer.from(v).toString(),k);
  console.log(count,'cases + path safety + ZIP roundtrip passed');
})()
