// Usage: node fbx_probe.mjs file.fbx [...]  ->  JSON {name: {meshes, skinned_meshes, vertices, triangles,
//   bones, bone_sample, animations, anim_names, height, size_xyz}}. vertices are de-indexed (FBXLoader
//   splits per polygon corner), so compare triangles, not vertices, with other tools.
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
    let meshes = 0, skinned = 0, verts = 0, tris = 0; const bones = new Set();
    obj.traverse(o => {
      if (o.isMesh) {
        meshes++; const g = o.geometry; const v = g.attributes.position.count; verts += v;
        tris += (g.index ? g.index.count : v) / 3;
        if (o.isSkinnedMesh) { skinned++; o.skeleton.bones.forEach(x => bones.add(x.name)); }
      }
      if (o.isBone) bones.add(o.name);
    });
    const size = new THREE.Vector3(); new THREE.Box3().setFromObject(obj).getSize(size);
    out[basename(f)] = { meshes, skinned_meshes: skinned, vertices: verts, triangles: Math.round(tris),
      bones: bones.size, bone_sample: [...bones].slice(0, 6), animations: obj.animations.length,
      anim_names: obj.animations.map(a => a.name).slice(0, 6), height: size.y,
      size_xyz: [size.x, size.y, size.z].map(x => +x.toFixed(3)) };
  } catch (e) { out[basename(f)] = { error: String(e.message || e) }; }
}
console.log(JSON.stringify(out));
