// Read only metadata. No filenames, text, images or modifications.
import { openSync, readSync, fstatSync, closeSync } from 'node:fs'
import { extname } from 'node:path'
import { pathToFileURL } from 'node:url'

function check(ok, reason) {
  if (!ok) throw new Error(reason)
}

export function inspect(path) {
  const fd = openSync(path, 'r')
  try {
    const file = fstatSync(fd)
    check(file.isFile(), 'Expected a regular file')
    const length = file.size
    function read(pos, size) {
      check(pos >= 0 && pos + size <= length, 'Read outside file')
      const buf = Buffer.alloc(size)
      let taken = 0
      while (taken < size) {
        const n = readSync(fd, buf, taken, size - taken, pos + taken)
        check(n > 0, 'Short read')
        taken += n
      }
      return buf
    }
    const ext = extname(path).toLowerCase()
    if (['.hcb', '.chb'].includes(ext)) {
      const end = read(0, 4).readUInt32LE()
      check(end >= 5, 'Missing instruction block')
      const meta = read(end, 11)
      const entry = meta.readUInt32LE()
      check(entry >= 4 && entry < end && read(entry, 1)[0] === 1, 'Unknown entry format')
      const titleBytes = meta[10]
      check(titleBytes > 0 && read(end + 10 + titleBytes, 1)[0] === 0, 'Bad title length')
      const calls = read(end + 11 + titleBytes, 2).readUInt16LE()
      check(end + 13 + titleBytes + calls * 4 + 2 <= length, 'Truncated call table')
      return { format: 'HCB header', metadataOffset: end, entry, globals: meta.readUInt16LE(4),
        volatile: meta.readUInt16LE(6), mode: '0x' + meta[8].toString(16).toUpperCase().padStart(2,'0'), calls }
    }
    check(ext === '.bin', 'Expected HCB, CHB or BIN')
    const hdr = read(0, 8)
    const count = hdr.readUInt32LE(), names = hdr.readUInt32LE(4)
    const base = 8 + count * 12 + names
    check(count > 0 && count <= 300000 && names >= count && names <= 33554432 && base <= length, 'Bad BIN header')
    const index = read(8, count * 12)
    const sizes = new Map()
    let images = 0, frames = 0
    for (let i = 0; i < count; i++) {
      const p = i * 12
      const offset = index.readUInt32LE(p + 4), n = index.readUInt32LE(p + 8)
      check(index.readUInt32LE(p) < names && offset >= base && offset + n <= length, 'Bad BIN entry ' + i)
      if (n < 44) continue
      const h = read(offset, 44)
      if (h.readUInt32LE() !== 0x31637a68 || h.readUInt32LE(12) !== 0x4753564e) continue
      const w = h.readUInt16LE(20), height = h.readUInt16LE(22)
      const f = h.readUInt32LE(32) || 1
      check(w && height && f <= 8192 && h.readUInt32LE(8) >= 32 && h.readUInt32LE(8) + 12 <= n, 'Bad NVSG header ' + i)
      const key = w + 'x' + height
      const row = sizes.get(key) || { size: key, images: 0, frames: 0 }
      images++; frames += f; row.images++; row.frames += f
      sizes.set(key, row)
    }
    return { format: 'BIN header', count, images, frames, sizes: [...sizes.values()].sort((a,b) => b.images - a.images) }
  } finally { closeSync(fd) }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  try {
    check(process.argv.length === 3, 'Usage: node inspect.mjs <file.hcb|file.chb|file.bin>')
    console.log(JSON.stringify(inspect(process.argv[2]), null, 2))
  } catch (e) {
    console.error(e.code || e.message)
    process.exitCode = 1
  }
}
