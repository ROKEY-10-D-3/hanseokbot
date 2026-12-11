import { composeSyllable } from '../hangul-writer/src/hangul/syllable';
import hangulCharData from '../hangul-writer/src/hangul/data';
import * as fs from 'fs';
const out: Record<string, any> = {};
for (let cp = 0xac00; cp <= 0xd7a3; cp++) {
  const ch = String.fromCodePoint(cp);
  const d: any = composeSyllable(ch);
  if (d) out[ch] = { medians: d.medians, n: d.strokes.length };
}
for (const k of Object.keys(hangulCharData)) out[k] = { medians: (hangulCharData as any)[k].medians, n: (hangulCharData as any)[k].strokes.length };
fs.writeFileSync('hw_medians.json', JSON.stringify(out));
console.log(Object.keys(out).length);
