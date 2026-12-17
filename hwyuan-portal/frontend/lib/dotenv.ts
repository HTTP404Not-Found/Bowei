/**
 * .env 解析與 compose 變數插入（任務 1.63，畫面 1-D）。
 *
 * 後端 /v1/stacks:convert* 只收 compose JSON（{services, volumes}），
 * 沒有 .env 端點（compose-normalizer 屬任務 1.56，尚未接入 portal-api）。
 * 因此變數替換在前端完成：
 *   - parseDotenv()：解析 KEY=*** 行（支持 # 註解、引號、export 前綴）
 *   - interpolateCompose()：把 compose 文字中的 ${VAR}／${VAR:-預設值}
 *     以 .env 值（或預設值）替換，並收集「缺少且無預設值」的變數清單。
 *
 * 注意：這只是純文字替換，不執行任何 shell 語法。
 */

/** 解析 .env 文字為鍵值對。 */
export function parseDotenv(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const withoutExport = line.startsWith('export ') ? line.slice(7).trim() : line;
    const eq = withoutExport.indexOf('=');
    if (eq <= 0) continue;
    const key = withoutExport.slice(0, eq).trim();
    let value = withoutExport.slice(eq + 1).trim();
    // 去除成對引號
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    if (key) out[key] = value;
  }
  return out;
}

/** compose 文字中引用到的變數名（${VAR} 與 ${VAR:-…}、${VAR…}）。 */
export function findComposeVars(composeText: string): string[] {
  const names = new Set<string>();
  const re = /\$\{([A-Za-z_][A-Za-z0-9_]*)(?::?-[^}]*)?\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(composeText)) !== null) {
    names.add(m[1]);
  }
  return [...names].sort();
}

export interface InterpolateResult {
  /** 替換後的 compose 文字。 */
  text: string;
  /** 有提供值（.env 或 :-預設值）的變數。 */
  provided: string[];
  /** 缺少值且無預設值的變數（需使用者填寫）。 */
  missing: string[];
}

/**
 * 以 env 值替換 compose 文字中的 ${VAR}／${VAR:-預設}。
 * 無值且無預設的變數保留原樣並列入 missing。
 */
export function interpolateCompose(composeText: string, env: Record<string, string>): InterpolateResult {
  const provided: string[] = [];
  const missing: string[] = [];
  const text = composeText.replace(/\$\{([A-Za-z_][A-Za-z0-9_]*)(:-[^}]*)?\}/g, (whole, name: string, defaultPart?: string) => {
    if (env[name] !== undefined) {
      provided.push(name);
      return env[name];
    }
    if (defaultPart !== undefined) {
      provided.push(name);
      return defaultPart.slice(2); // 去掉 ':-'
    }
    if (!missing.includes(name)) missing.push(name);
    return whole; // 保留原樣，讓後端／使用者看到
  });
  return { text, provided: [...new Set(provided)].sort(), missing };
}
