// Zig's i386 linker may decorate the module component on COFF GDI forwarders.
const fs=require('fs'),file='build/FvHD.dll',b=fs.readFileSync(file)
const u=i=>b.readUInt32LE(i),s=i=>b.toString('ascii',i,b.indexOf(0,i))
const pe=u(60),dir=pe+24+96
if(b.readUInt16LE(pe+4)!==332)throw Error('Requires i386')
function pos(rva) {
 for(let i=0;i<b.readUInt16LE(pe+6);i++) {
  const section=pe+24+b.readUInt16LE(pe+20)+40*i
  const rel=rva-u(section+12)
  if(rel>=0&&rel<u(section+16))return u(section+20)+rel
 }
 throw Error('Missing section')
}
const defs=fs.readFileSync('native/exports.def','utf8')
const dirpos=pos(u(dir)),table=pos(u(dirpos+28)),names=pos(u(dirpos+32)),ord=pos(u(dirpos+36))
let seen=new Set()
for(let i=0;i<u(dirpos+24);i++){
 const key=s(pos(u(names+i*4))),cell=table+4*b.readUInt16LE(ord+2*i),rva=u(cell)
 seen.add(key)
 if(rva>=u(dir)&&rva<u(dir)+u(dir+4)){
  const symbol=s(pos(rva))
  if(symbol==='_'+'GDI32.'+key)b.writeUInt32LE(rva+1,cell)
  else if(symbol!=='GDI32.'+key)throw Error('Wrong export '+symbol)
 }
}
for(const m of defs.matchAll(/^ (\w+)=/gm))if(!seen.has(m[1]))throw Error('Missing export '+m[1])
fs.writeFileSync(file,b)
console.log('FvHD x86 exports verified:',seen.size)
