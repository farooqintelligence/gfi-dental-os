const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const { ensureDemoPassword } = require('../scripts/demo-credentials');

test('creates a per-install demo password and reuses it without printing it', (context) => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'gfi-demo-credentials-'));
  context.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const envPath = path.join(directory, '.env');
  fs.writeFileSync(envPath, 'APP_ENV=development\nGFI_DEMO_PASSWORD=\n', 'utf8');
  const environment = {};

  assert.equal(ensureDemoPassword(envPath, environment), true);
  const generatedPassword = environment.GFI_DEMO_PASSWORD;
  assert.equal(/^[A-Za-z0-9_-]{32,128}$/.test(generatedPassword), true);
  assert.equal(fs.readFileSync(envPath, 'utf8').includes(generatedPassword), true);

  assert.equal(ensureDemoPassword(envPath, environment), true);
  assert.equal(environment.GFI_DEMO_PASSWORD === generatedPassword, true);
});

test('rejects invalid supplied passwords without including them in the error', (context) => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'gfi-demo-credentials-'));
  context.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const marker = 'short-test-password';
  const environment = { GFI_DEMO_PASSWORD: marker };

  assert.throws(
    () => ensureDemoPassword(path.join(directory, '.env'), environment),
    (error) => error.message.includes(marker) === false
      && error.message.includes('GFI_DEMO_PASSWORD'),
  );
});
