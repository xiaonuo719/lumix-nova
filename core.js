// Source contract: stable card-relative IDs and async read(id) -> Uint8Array.
function plan(inputs, selected) {
  const known = new Set(inputs);
  for (const id of selected) {
    if (!known.has(id) || /[\\:\x00-\x1f]/.test(id) ||
        id.split('/').some(x => !x || x === '..' || x === '.')) {
      throw new Error('无效素材路径');
    }
  }
  return [...new Set(selected)].filter(id => /\.jpe?g$/i.test(id));
}

async function exportZip(ids, read, codec) {
  const list = plan(ids,ids);
  if (!list.length) throw new Error('请先选中 JPEG');
  const files = Object.create(null);
  for (const id of list) files[id] = await read(id);
  return new Blob([codec.zipSync(files,{level:0})],{type:'application/zip'});
}
if (typeof module !== 'undefined') module.exports={plan,exportZip};
