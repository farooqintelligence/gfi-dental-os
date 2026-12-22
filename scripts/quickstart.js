const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const pythonCandidates = process.env.PYTHON
  ? [process.env.PYTHON]
  : (process.platform === 'win32' ? ['python', 'py'] : ['python3', 'python']);

function findPython() {
  for (const candidate of pythonCandidates) {
    const args = candidate === 'py' ? ['-3', '--version'] : ['--version'];
    const result = spawnSync(candidate, args, { stdio: 'ignore' });
    if (!result.error && result.status === 0) return candidate;
  }
  throw new Error('Python 3 is required. Install Python and retry, or set PYTHON to its executable.');
}

function run(command, args, cwd = root) {
  const result = spawnSync(command, args, {
    cwd,
    stdio: 'inherit',
    env: process.env,
    shell: command.endsWith('.cmd'),
  });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} exited with status ${result.status}`);
}

function main() {
  const envPath = path.join(root, '.env');
  if (!fs.existsSync(envPath)) {
    fs.copyFileSync(path.join(root, '.env.example'), envPath);
    console.log('Created .env from .env.example.');
  } else {
    console.log('Keeping existing .env.');
  }

  const python = findPython();
  const venvPython = process.platform === 'win32'
    ? path.join(root, '.venv', 'Scripts', 'python.exe')
    : path.join(root, '.venv', 'bin', 'python');
  if (!fs.existsSync(venvPython)) run(python, ['-m', 'venv', '.venv']);
  run(venvPython, ['-m', 'pip', 'install', '-r', 'requirements.txt']);
  run(process.platform === 'win32' ? 'npm.cmd' : 'npm', ['install'], path.join(root, 'frontend'));
  run(process.execPath, ['scripts/seed-demo.js']);

  const demo = spawn(process.execPath, ['scripts/dev.js'], {
    cwd: root,
    stdio: 'inherit',
    env: process.env,
  });
  demo.on('error', (error) => {
    console.error('Unable to start the local demo:', error.message);
    process.exitCode = 1;
  });
  demo.on('exit', (code) => {
    process.exitCode = code || 0;
  });
  process.on('SIGINT', () => demo.kill('SIGINT'));
  process.on('SIGTERM', () => demo.kill('SIGTERM'));
}

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
