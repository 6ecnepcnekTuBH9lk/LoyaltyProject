const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const solc = require('solc');
const root = path.resolve(__dirname, '..');
const sources = {};
function collect(name) {
  if (sources[name]) return;
  const p = name.startsWith('@') ? path.join(root, 'node_modules', name) : path.join(root, name);
  const content = fs.readFileSync(p, 'utf8');
  sources[name] = {content};
  for (const m of content.matchAll(/import\s+(?:[^;]*?from\s+)?["']([^"']+)["'];/g)) {
    const dep = m[1].startsWith('.') ? path.posix.normalize(path.posix.join(path.posix.dirname(name), m[1])) : m[1];
    collect(dep);
  }
}
collect('contracts/LoyaltyProgram.sol');
const settings = {optimizer: {enabled: true, runs: 200}, evmVersion: 'paris',
  outputSelection: {'*': {'*': ['abi', 'evm.bytecode.object', 'evm.deployedBytecode.object']}}};
const out = JSON.parse(solc.compile(JSON.stringify({language:'Solidity',sources,settings})));
for (const e of out.errors || []) { if (e.severity === 'error') throw new Error(e.formattedMessage); }
fs.mkdirSync(path.join(root, 'artifacts'), {recursive:true});
for (const name of ['LoyaltyToken', 'LoyaltyProgram']) {
  const c = out.contracts[`contracts/${name}.sol`][name];
  const hashes = Object.fromEntries(Object.entries(sources).map(([n,v])=>[n,crypto.createHash('sha256').update(v.content).digest('hex')]));
  fs.writeFileSync(path.join(root,'artifacts',`${name}.json`), JSON.stringify({contractName:name,
    compiler:solc.version(), evmVersion:'paris', optimizerRuns:200, sourceHashes:hashes,
    abi:c.abi, bytecode:'0x'+c.evm.bytecode.object, deployedBytecode:'0x'+c.evm.deployedBytecode.object},null,2)+'\n');
}
// Flatten dependencies in import order.
const visited = new Set(); const chunks = [];
function flatten(name) {
  if(visited.has(name)) return;
  visited.add(name);
  const content = sources[name].content;
  for(const m of content.matchAll(/import\s+(?:[^;]*?from\s+)?["']([^"']+)["'];/g)) {
    flatten(m[1].startsWith('.') ? path.posix.normalize(path.posix.join(path.posix.dirname(name),m[1])) : m[1]);
  }
  chunks.push('// Source: '+name+'\n'+content.replace(/^\/\/ SPDX-License-Identifier:.*$/gm,'')
    .replace(/pragma solidity[^;]+;/g,'').replace(/import\s+(?:[^;]*?from\s+)?["'][^"']+["'];/g,''));
}
flatten('contracts/LoyaltyProgram.sol');
const flat = '// SPDX-License-Identifier: MIT\npragma solidity ^0.8.30;\n// OpenZeppelin Contracts 5.4.0; MIT license. See THIRD_PARTY_NOTICES.md.\n'+chunks.join('\n');
const check = JSON.parse(solc.compile(JSON.stringify({language:'Solidity', sources:{'LoyaltyProgram_Remix.sol':{content:flat}},settings})));
for(const e of check.errors || []) { if(e.severity==='error') throw new Error(e.formattedMessage); }
fs.writeFileSync(path.join(root,'contracts','LoyaltyProgram_Remix.sol'), flat);
console.log('Compiled two contracts and checked the standalone Remix source with '+solc.version());
