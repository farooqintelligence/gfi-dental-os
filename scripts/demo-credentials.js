const crypto = require('node:crypto');
const fs = require('node:fs');

const PASSWORD_PATTERN = /^[A-Za-z0-9_-]{32,128}$/;
const ENV_ASSIGNMENT = /^[ \t]*(?:export[ \t]+)?GFI_DEMO_PASSWORD[ \t]*=[ \t]*(.*?)[ \t]*$/m;
const ENV_ASSIGNMENTS_GLOBAL = /^[ \t]*(?:export[ \t]+)?GFI_DEMO_PASSWORD[ \t]*=.*$/gm;

function readConfiguredPassword(contents) {
  const match = contents.match(ENV_ASSIGNMENT);
  if (!match) return '';

  let value = match[1];
  if (
    (value.startsWith('"') && value.endsWith('"'))
    || (value.startsWith("'") && value.endsWith("'"))
  ) {
    value = value.slice(1, -1);
  }
  return value;
}

function updateEnvFile(contents, password) {
  let replaced = false;
  const updated = contents.replace(ENV_ASSIGNMENTS_GLOBAL, () => {
    if (replaced) return '';
    replaced = true;
    return `GFI_DEMO_PASSWORD=${password}`;
  });
  if (replaced) return updated;
  return `${contents}${contents.endsWith('\n') || contents.length === 0 ? '' : '\n'}GFI_DEMO_PASSWORD=${password}\n`;
}

function ensureDemoPassword(envPath, environment = process.env) {
  const contents = fs.existsSync(envPath) ? fs.readFileSync(envPath, 'utf8') : '';
  const suppliedPassword = (environment.GFI_DEMO_PASSWORD || '').trim();
  const configuredPassword = readConfiguredPassword(contents);

  if (suppliedPassword && !PASSWORD_PATTERN.test(suppliedPassword)) {
    throw new Error('GFI_DEMO_PASSWORD must contain 32-128 safe characters.');
  }

  const password = suppliedPassword
    || (PASSWORD_PATTERN.test(configuredPassword) ? configuredPassword : '')
    || crypto.randomBytes(32).toString('hex');

  fs.writeFileSync(envPath, updateEnvFile(contents, password), 'utf8');
  environment.GFI_DEMO_PASSWORD = password;
  return true;
}

module.exports = { ensureDemoPassword };
