const fs=require('node:fs'), sharp=require('sharp'), crypto=require('node:crypto')
const base='data/external_datasets/',root=base+'hd_posters/',src=root+'weidafeng/',target=root+'detail/'
const {commit,pairs,missing}=JSON.parse(fs.readFileSync(src+'pairs.json'))
const hash=(b,algo='sha256')=>crypto.createHash(algo).update(b).digest('hex')
const file=p=>fs.readFileSync(p)
const save=(p,obj)=>fs.writeFileSync(p,JSON.stringify(obj,null,2))
fs.mkdirSync(target,{recursive:true})
const previous=fs.existsSync(target+'index.json')?JSON.parse(file(target+'index.json')):{}
const index={}, records={}, seen=new Set()
async function main(){
 for(const [id,item] of Object.entries(pairs)){
  let rec=records[id]={...item}
  try{
   const raw=file(src+item.source)
   if(hash(Buffer.concat([Buffer.from('blob '+raw.length+'\0'),raw]),'sha1')!==item.git) throw Error('Git mismatch')
   let pic=sharp(raw,{failOn:'warning'}), {width,height,format}=await pic.metadata()
   await pic.clone().resize(64).raw().toBuffer()
   const original=hash(raw)
   Object.assign(rec,{width,height,format,original,bytes:raw.length})
   if(seen.has(original))throw Error('duplicate source')
   seen.add(original)
   if(!item.matched) continue
   const old=file(base+'merged/posters/'+id+'.webp')
   const meta=await sharp(old).metadata()
   if(width<=meta.width||height<=meta.height||height/width<1.1||height/width>1.95)throw Error('no improvement or atypical ratio')
   const path=target+id+'.webp'
   if(previous[id]?.original===original && fs.existsSync(path) && hash(file(path))===previous[id].sha256 && previous[id].base===hash(old)){index[id]=previous[id];continue}
   let out=await pic.rotate().resize({width:1080,withoutEnlargement:true}).webp({quality:91,effort:4}).toBuffer()
   let info=await sharp(out).metadata()
   if(info.width>width||Math.abs(info.width*height/width-info.height)>1)throw Error('ratio')
   if(!fs.existsSync(path)||hash(file(path))!==hash(out))fs.writeFileSync(path,out)
   index[id]={sha256:hash(out),base:hash(old),width:info.width,height:info.height,bytes:out.length,original}
  }catch(e){rec.issue=e.code==='ENOENT'?'not downloaded':e.message}
 }
 const all=Object.values(records).filter(x=>x.width),active=Object.values(index)
 const stats=xs=>({count:xs.length,bytes:xs.reduce((a,x)=>a+x.bytes,0),widths:[500,780,1000,2000].map(k=>xs.filter(x=>x.width>=k).length),min:Math.min(...xs.map(x=>x.width)),max:Math.max(...xs.map(x=>x.width))})
 const summary={all:stats(all),matched:stats(all.filter(x=>x.matched)),active:stats(active),missing,issues:Object.values(records).filter(x=>x.issue).map(x=>[x.title,x.issue])}
 save(root+'audit.json',{commit,records,summary})
 save(target+'index.json',index)
 console.log(JSON.stringify(summary).slice(0,800))
}
main().catch(e=>{console.error(e);process.exitCode=1})
