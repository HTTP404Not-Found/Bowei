/**
 * docker run 指令解析（任務 1.42 步驟 4「解析」按鈕）。
 *
 * 前端本地解析：將常見參數映射到部署精靈的設定欄位
 * （連接埠、環境變數、卷、命令、執行模式），不支援的參數明確提示。
 *
 * 工作包 JE／任務 1.37a：權威解析與派送決策改由後端
 * POST /v1/docker-run/parse（backend/app/routers/docker_run.py，鏡像
 * hwyuan-operators/docker-run-parser＋dispatch-engine）提供；本檔保留作為
 * 離線／未登入時的即時預覽，以及 hostLevel 提示的來源。
 *
 * 支援：-p/--publish、-e/--env、-v/--volume、--name、--restart、
 *       --network、--privileged、--user、映像（第一個非旗標引數）、
 *       映像後的命令覆寫。
 */

export interface DockerRunParseResult {
  /** 映像（含 registry 路徑與 tag）。 */
  image: string | null;
  /** 對外連接埠（--publish 的 host 端.portion）。 */
  ports: number[];
  /** 環境變數（-e KEY=*** */
  env: Record<string, string>;
  /** 卷（-v 原始字串，例 'data:/var/lib/data'）。 */
  volumes: string[];
  /** 命令覆寫（映像之後的引數）。 */
  command: string[];
  /** 應用的 --name（可用作應用名稱）。 */
  name: string | null;
  /** 執行身分（--user）。 */
  user: string | null;
  /** 不支援／需要注意的參數（明確提示，見 ui-plan 畫面 1-A）。 */
  unsupported: string[];
  /**
   * host 層級參數（任務 1.37a DoD：「需要 host 層級的參數自動改派專屬節點」）。
   * 例：--network=host、--privileged、--gpus、--pid=host、--ipc=host。
   * 這些參數出現時，部署應改派專屬節點並更新費用（骨架階段先提示，
   * 後端 dispatch 決策引擎 1.37 落地後由後端判定）。
   */
  hostLevel: string[];
  /** 解析錯誤（例：缺少映像）。 */
  error: string | null;
}

/** 將指令列字串切為引數（支援單／雙引號）。 */
function tokenize(cmd: string): string[] {
  const tokens: string[] = [];
  let cur = '';
  let quote: string | null = null;
  let started = false;
  for (const ch of cmd) {
    if (quote) {
      if (ch === quote) quote = null;
      else cur += ch;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      started = true;
      continue;
    }
    if (/\s/.test(ch)) {
      if (started) {
        tokens.push(cur);
        cur = '';
        started = false;
      }
      continue;
    }
    cur += ch;
    started = true;
  }
  if (started) tokens.push(cur);
  return tokens;
}

/** 由 '8080:80'、'8080'、'0.0.0.0:8080:80' 取出 host 連接埠。 */
function hostPort(spec: string): number | null {
  const parts = spec.split(':');
  const last = parts[parts.length - 1];
  const n = Number.parseInt(last, 10);
  return Number.isFinite(n) && n > 0 && n <= 65535 ? n : null;
}

const UNSUPPORTED_FLAGS = new Set([
  '--privileged',
  '--network',
  '--restart',
  '--gpus',
  '--runtime',
  '--security-opt',
  '--cap-add',
  '--pid',
  '--ipc',
]);

/**
 * host 層級參數判定（任務 1.37a）：這些旗標代表需要 host 能力的運載需求，
 * 平台應改派專屬節點（dedicated node）而不是共用池。
 * --restart 屬 pod 層級語意（平台不重啟容器），不算 host 需求。
 */
const HOST_LEVEL_FLAGS = new Set([
  '--privileged',
  '--network',
  '--gpus',
  '--runtime',
  '--security-opt',
  '--cap-add',
  '--pid',
  '--ipc',
]);

/** 值是否指向 host 命名空間／host 資源（例：--network host、--pid host）。 */
function isHostLevelValue(flag: string, value: string): boolean {
  if (flag === '--privileged') return true; // privileged 本質即 host 需求
  if (flag === '--network' || flag === '--pid' || flag === '--ipc') {
    return value === 'host' || value === 'node';
  }
  if (flag === '--gpus') return value !== '' && value !== 'none'; // 需要 GPU 裝置
  if (flag === '--runtime') return value !== 'runc'; // 非預設 runtime（如 nvidia）
  return false; // --security-opt／--cap-add：单独出现不必然改派，仍列不支援提示
}

/**
 * 解析一行 docker run 指令。
 * 例：`docker run -p 8080:80 -e FOO=*** -v data:/data --name web nginx:1.27`
 */
export function parseDockerRun(input: string): DockerRunParseResult {
  const result: DockerRunParseResult = {
    image: null,
    ports: [],
    env: {},
    volumes: [],
    command: [],
    name: null,
    user: null,
    unsupported: [],
    hostLevel: [],
    error: null,
  };

  let tokens = tokenize(input.trim());
  if (tokens.length === 0) {
    result.error = '指令為空';
    return result;
  }
  // 容許以 'docker run' 開頭，也容許直接貼 docker run 後的引數
  if (tokens[0] === 'docker') tokens = tokens.slice(1);
  if (tokens[0] === 'run') tokens = tokens.slice(1);

  let imageSeen = false;
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (!imageSeen && !t.startsWith('-')) {
      // 第一個非旗標引數＝映像；其後皆為命令覆寫
      result.image = t;
      imageSeen = true;
      result.command = tokens.slice(i + 1);
      break;
    }
    if (!t.startsWith('-')) {
      result.command.push(t);
      continue;
    }
    const eq = t.indexOf('=');
    const flag = eq === -1 ? t : t.slice(0, eq);
    const inline = eq === -1 ? null : t.slice(eq + 1);
    const next = (): string | null => {
      if (inline !== null) return inline;
      const v = tokens[i + 1];
      if (v === undefined) return null;
      i++;
      return v;
    };

    switch (flag) {
      case '-p':
      case '--publish': {
        const v = next();
        if (!v) {
          result.unsupported.push(`${flag}（缺少值）`);
          break;
        }
        const port = hostPort(v);
        if (port !== null && !result.ports.includes(port)) result.ports.push(port);
        else result.unsupported.push(`${flag} ${v}（無法解析 host 連接埠）`);
        break;
      }
      case '-e':
      case '--env': {
        const v = next();
        if (!v) {
          result.unsupported.push(`${flag}（缺少值）`);
          break;
        }
        const kv = v.indexOf('=');
        if (kv > 0) result.env[v.slice(0, kv)] = v.slice(kv + 1);
        else result.env[v] = ''; // 僅 KEY（承繼環境）——平台以空值呈現
        break;
      }
      case '-v':
      case '--volume': {
        const v = next();
        if (v) result.volumes.push(v);
        else result.unsupported.push(`${flag}（缺少值）`);
        break;
      }
      case '--name': {
        const v = next();
        if (v) result.name = v;
        break;
      }
      case '--user':
      case '-u': {
        const v = next();
        if (v) result.user = v;
        break;
      }
      default:
        if (UNSUPPORTED_FLAGS.has(flag)) {
          // --privileged 為布林旗標，不吃下一個 token（否則映像名會被吞掉）
          const isBoolFlag = flag === '--privileged';
          const v = isBoolFlag
            ? ''
            : inline ?? (i + 1 < tokens.length ? tokens[i + 1] : '');
          if (!isBoolFlag && v !== '' && !v.startsWith('-')) i++; // 吃掉值
          result.unsupported.push(
            `${flag}${v ? ` ${v}` : ''}（平台不支援；host 層級需求會改派專屬節點）`,
          );
          // 任務 1.37a：host 層級參數 → 改派專屬節點提示
          if (HOST_LEVEL_FLAGS.has(flag) && isHostLevelValue(flag, v)) {
            result.hostLevel.push(`${flag}${v ? ` ${v}` : ''}`);
          }
        } else {
          result.unsupported.push(t);
        }
    }
  }

  if (!result.image) result.error = '找不到映像（docker run 後需有映像名稱）';
  return result;
}