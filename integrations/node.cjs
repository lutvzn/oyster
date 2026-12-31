const repl = require('node:repl');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

function bridge(args, input) {
  return spawnSync('bash', [path.join(__dirname, 'common'), ...args],
                   { input, encoding: 'utf8' });
}

function prompt() {
  const result = bridge(['prompt', '0', '0']);
  return result.status === 0 ? result.stdout.replace(/\n+$/, '') : '> ';
}

const session = repl.start({ prompt: prompt(), useGlobal: true });
const display = session.displayPrompt;
session.displayPrompt = function (...args) {
  this.setPrompt(prompt());
  return display.apply(this, args);
};

const history = process.env.NODE_REPL_HISTORY;
if (history !== '' && history !== '/dev/null') {
  session.setupHistory(history || path.join(require('node:os').homedir(), '.node_repl_history'),
    (error) => {
      if (error) return;
      session.prependListener('line', line => {
        if (line && session.history[0] === line)
          bridge(['history', 'node', process.cwd()], line);
      });
    });
}
