// Usage: node fbx_probe.mjs file.fbx [...]  ->  JSON {name: {meshes, triangles, bones, animations, height}}
// Uses the HUD's own loader (three.js 0.160.0 FBXLoader). Textures are not loaded.
globalThis.window = globalThis; globalThis.self = globalThis;
const THREE = await import('three');
THREE.TextureLoader.prototype.load = function () { return new THREE.Texture(); };
const { FBXLoader } = await import('three/examples/jsm/loaders/FBXLoader.js');
import { readFileSync } from 'node:fs';
import { basename } from 'node:path';
const out = {};
for (const f of process.argv.slice(2)) {
  try {
    const b = readFileSync(f);
    const obj = new FBXLoader().parse(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength), '');
    let meshes = 0, tris = 0; const bones = new Set();
    obj.traverse(o => {
      if (o.isMesh) { meshes++; const g = o.geometry; tris += (g.index ? g.index.count : g.attributes.position.count) / 3; }
      if (o.isBone) bones.add(o.name);
    });
    const size = new THREE.Vector3(); new THREE.Box3().setFromObject(obj).getSize(size);
    out[basename(f)] = { meshes, triangles: Math.round(tris), bones: bones.size, animations: obj.animations.length, height: size.y };
  } catch (e) { out[basename(f)] = { error: String(e.message || e) }; }
}
console.log(JSON.stringify(out));
