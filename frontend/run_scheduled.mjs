// Foreground Vite process: Scheduler owns the listener, no detached npm shell.
import { appendFileSync, mkdirSync, statSync, renameSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createServer, createLogger } from 'vite';

const root = fileURLToPath(new URL('.', import.meta.url));
const logs = fileURLToPath(new URL('../logs/', import.meta.url));
mkdirSync(logs, { recursive: true });
const log = logs + 'frontend.log';
function write(level, message) {
    try {
        if (statSync(log, {throwIfNoEntry: false})?.size > 5_000_000) {
            // Keep one rotated log, overwritten on the next rotation (Windows).
            rmSync(log + '.1', {force: true});
            renameSync(log, log + '.1');
        }
    } catch { /* continue logging if rotation failed */ }
    appendFileSync(log, new Date().toISOString() + ' ' + level + ' ' + String(message) + '\n');
}
const logger = createLogger();
for (const level of ['info', 'warn', 'error', 'warnOnce']) {
    const original = logger[level].bind(logger);
    logger[level] = (message, options) => {
        write(level.toUpperCase(), message);
        original(message, options);
    };
}
try {
    const server = await createServer({ root, configFile: root + 'vite.config.ts',
        customLogger: logger, server: { host: '127.0.0.1', port: 5173, strictPort: true, open: false } });
    await server.listen();
    logger.info('CyberMiyako frontend ready at http://127.0.0.1:5173');
    for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, async () => {
        await server.close();
        process.exit(0);
    });
} catch (error) {
    write('ERROR', error?.stack || error);
    process.exit(1);
}
