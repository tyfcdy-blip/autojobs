import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createInterface } from 'node:readline';
import { resolve } from 'node:path';

type Reply = Record<string, any>;

export class LiveFixture {
  private process: ChildProcessWithoutNullStreams;
  private queue: Reply[] = [];
  private pending: ((response: Reply) => void) | null = null;
  private exited = false;
  private timeout: ReturnType<typeof setTimeout> | undefined;

  constructor(fixtureScript = 'm1a_fixture.py') {
    const root = resolve(process.cwd(), '../..');
    this.process = spawn(resolve(root, 'apps/backend/.venv/Scripts/python.exe'),
      [resolve(root, 'tests/integration', fixtureScript)],
      { cwd: root, env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' } });
    const lines = createInterface({ input: this.process.stdout });
    lines.on('line', (line) => {
      const response = JSON.parse(line) as Reply;
      if (this.pending) {
        const finish = this.pending;
        this.pending = null;
        clearTimeout(this.timeout);
        finish(response);
      } else this.queue.push(response);
    });
    // 子进程诊断可能包含环境或秘密，测试报告只输出安全错误类型。
    this.process.stderr.resume();
    this.process.on('exit', () => {
      this.exited = true;
      if (this.pending) {
        const finish = this.pending;
        this.pending = null;
        clearTimeout(this.timeout);
        finish({ error: 'FixtureExited' });
      }
      lines.close();
    });
  }

  async receive(): Promise<Reply> {
    if (this.queue.length) return this.checked(this.queue.shift()!);
    if (this.exited) throw new Error('联调夹具已经退出');
    if (this.pending) throw new Error('联调夹具不支持并行命令');
    const response = await new Promise<Reply>((accept) => {
      this.pending = accept;
      this.timeout = setTimeout(() => {
        this.pending = null;
        accept({ error: 'FixtureTimeout' });
      }, 35_000);
    });
    return this.checked(response);
  }

  private checked(response: Reply): Reply {
    if (response.error) throw new Error(`联调夹具失败：${response.error}`);
    return response;
  }

  async command(command: string, fields: Reply = {}): Promise<Reply> {
    this.process.stdin.write(JSON.stringify({ command, ...fields }) + '\n');
    return this.receive();
  }

  async close(): Promise<void> {
    if (this.exited) return;
    this.process.stdin.end(JSON.stringify({ command: 'shutdown' }) + '\n');
    await new Promise<void>((accept, reject) => {
      const timer = setTimeout(() => reject(new Error('联调进程未正常清理，请检查占用')), 30_000);
      this.process.once('exit', (code) => {
        clearTimeout(timer);
        if (code === 0) accept();
        else reject(new Error('联调夹具清理失败'));
      });
    });
  }
}
