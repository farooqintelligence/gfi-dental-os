const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const pythonInVenv = process.platform === 'win32'
  ? path.join(root, '.venv', 'Scripts', 'python.exe')
  : path.join(root, '.venv', 'bin', 'python');
const python = fs.existsSync(pythonInVenv)
  ? pythonInVenv
  : (process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'));
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';
const children = [
  spawn(python, ['-m', 'uvicorn', 'app.main:app', '--reload', '--host', '127.0.0.1', '--port', '8000'], {
    cwd: root,
    stdio: 'inherit',
    env: process.env,
  }),
  spawn(npm, ['run', 'dev'], {
    cwd: path.join(root, 'frontend'),
    stdio: 'inherit',
    env: process.env,
    shell: process.platform === 'win32',
  }),
];

let stopping = false;
function stopChildren(exitCode) {
  if (stopping) return;
  stopping = true;
  for (const child of children) {
    if (!child.killed) child.kill('SIGINT');
  }
  if (typeof exitCode === 'number') process.exitCode = exitCode;
}

for (const child of children) {
  child.on('error', (error) => {
    console.error('Unable to start a local demo service:', error.message);
    stopChildren(1);
  });
  child.on('exit', (code) => {
    if (!stopping) stopChildren(code || 0);
  });
}

process.on('SIGINT', () => stopChildren(0));
process.on('SIGTERM', () => stopChildren(0));
