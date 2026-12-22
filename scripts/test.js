const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const venvPython = process.platform === 'win32'
  ? path.join(root, '.venv', 'Scripts', 'python.exe')
  : path.join(root, '.venv', 'bin', 'python');
let python = process.env.PYTHON;
let prefixArgs = [];

if (fs.existsSync(venvPython)) {
  python = venvPython;
} else if (!python && process.platform === 'win32') {
  python = 'python';
  const check = spawnSync(python, ['--version'], { stdio: 'ignore' });
  if (check.error || check.status !== 0) {
    python = 'py';
    prefixArgs = ['-3'];
  }
} else if (!python) {
  python = 'python3';
  const check = spawnSync(python, ['--version'], { stdio: 'ignore' });
  if (check.error || check.status !== 0) python = 'python';
}

const result = spawnSync(python, [...prefixArgs, '-B', '-m', 'pytest', '-q', 'tests'], {
  cwd: root,
  stdio: 'inherit',
  env: process.env,
  shell: python.endsWith('.cmd'),
});

if (result.error) {
  console.error('Unable to run backend tests:', result.error.message);
  process.exitCode = 1;
} else {
  process.exitCode = result.status === null ? 1 : result.status;
}
