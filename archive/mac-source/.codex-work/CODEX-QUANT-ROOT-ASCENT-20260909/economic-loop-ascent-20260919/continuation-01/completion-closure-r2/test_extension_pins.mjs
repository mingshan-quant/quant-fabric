import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {verifySources} from './candidate/qf_research_profile_guard.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const anchor = path.resolve(here, '../runtime-pin-review/isolated-runtime/package.json');
const target = path.resolve(path.dirname(anchor), 'node_modules/@deepseek-ai/dsh-deepseek-llm-api-extensions/lib/index.js');
const good = verifySources(anchor);
assert.equal(good.reviewed_packages.length, 17);
assert.equal(good.reviewed_packages.reduce((n, p) => n + p.files, 0), 86);
const original = fs.readFileSync;
for (const mode of ['mutation', 'missing']) {
  fs.readFileSync = function(file, ...args) {
    if (String(file) === target) {
      if (mode === 'missing') throw Object.assign(new Error('fixture missing'), {code:'ENOENT'});
      return Buffer.concat([original.call(this, file, ...args), Buffer.from('// mutation')]);
    }
    return original.call(this, file, ...args);
  };
  try {
    assert.throws(() => verifySources(anchor), e => {
      assert.equal(e.message, 'QF_REVIEWED_RUNTIME_HASH_MISMATCH');
      assert.equal(e.public_source_audit.mismatches, 1);
      const p = e.public_source_audit.packages.find(p => p.name === '@deepseek-ai/dsh-deepseek-llm-api-extensions');
      assert.equal(p.files.find(f => f.path === 'lib/index.js').match, false);
      return true;
    });
  } finally { fs.readFileSync = original; }
}
console.log(JSON.stringify({status:'PASS', tests:3, model_calls:0,
  runtime_files_changed:0, native_windows_parity:false, packages:17, files:86}));
