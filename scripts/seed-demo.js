const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { ensureDemoPassword } = require('./demo-credentials');

const root = path.resolve(__dirname, '..');
const envPath = path.join(root, '.env');

if (!fs.existsSync(envPath)) {
  fs.copyFileSync(path.join(root, '.env.example'), envPath);
}

const childEnv = { ...process.env };
ensureDemoPassword(envPath, childEnv);

const venvPython = process.platform === 'win32'
  ? path.join(root, '.venv', 'Scripts', 'python.exe')
  : path.join(root, '.venv', 'bin', 'python');
const executable = fs.existsSync(venvPython)
  ? venvPython
  : (process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'));
const result = spawnSync(executable, ['scripts/seed_demo.py'], {
  cwd: root,
  stdio: 'inherit',
  env: childEnv,
});

if (result.error) throw result.error;
process.exit(result.status === null ? 1 : result.status);
