import * as fs from "node:fs";
import * as path from "node:path";

// ---------------------------------------------------------------------------
// Evidence Wire v0.2 — TypeScript implementation (Node.js native type stripping)
// Wire v0.2 adds the required `deficiencies` field to IntegrityAssessment (SPEC §3.3).
// Only node:fs / node:path built-ins are used.
// ---------------------------------------------------------------------------

const NOTES: string[] = [
  "开放点1 basis_refs 命名粒度：仅当 scope_coverage_proven=true 时生成，格式为 file:<CSV basename>、window:<start>/<end>、slots:<首槽位UTC>..<末槽位UTC>;k=<kmin>..<kmax>;period_ms=<帧周期>、heartbeats:<首个心跳UTC>..<末个心跳UTC>、record_errors:0；未证明时 basis_refs=[]。",
  "开放点2 无时间戳损坏行归属：优先归属到其之前最近一条带合法 UTC 时间戳的数据行的时间戳；若前面没有，则归属到其后最近一条带合法时间戳的数据行；若全文件都没有合法时间戳，则保守计入请求窗口的 record_errors。带合法时间戳的其他损坏行（未知 kind 等）按自身时间戳归属。",
  "开放点3 心跳覆盖端点：心跳/帧覆盖区间按观测到的闭区间 [min,max] 处理；请求窗口为半开 [start,end)；判定窗口落在心跳覆盖内使用 start >= first_heartbeat 且 end <= last_heartbeat（end == last_heartbeat 视为覆盖，end > last_heartbeat 视为未覆盖）。",
  "开放点4 重复帧：同一槽位多条合法帧不计入 record_errors（payload 合法），但会使 scope_coverage_proven=false（已知重复，无法证明恰好一条）。",
  "开放点5 编码与换行：按 UTF-8 解码并去除可选 BOM；CRLF/LF/CR 均视为换行；忽略空行；字段与行两端做 trim；元数据注释行仅识别文件开头的 # 行（# CAPTURE_ERROR 任意位置均置 source_exhausted=false）。",
  "适配器补充约定：帧行时间戳在窗口内但 payload 缺失/非有限数值时每行计 1 个 record_errors；合法帧按最近槽位（容差 1ms）归槽；CAPTURE_ERROR 时 scope_coverage_proven=null（覆盖无法判断）；文件不存在/不可读时 source_exhausted=false、record_errors=null、scope_coverage_proven=null 且 terminal_status=failed；observed_first/observed_last 取所有可解析时间戳行的最小/最大值；frame_period 缺失时按 1s 默认。",
  "构造守卫补充：UTC RFC3339 仅接受以 Z/z 或 ±00:00 结尾、秒 00-59 且日历合法的字符串（允许小数秒）；terminal_status 仅允许 null/\"failed\"/\"denied\"。",
  "运行环境：Node.js v22.23.4 原生 TypeScript 类型剥离（node --experimental-strip-types --no-warnings main.ts），仅使用 node:fs/node:path 内置模块。"
];

type JsonObject = Record<string, any>;

interface CheckedBundle {
  source_exhausted: boolean | null;
  record_errors: number | null;
  scope_coverage_proven: boolean | null;
  results_exhausted: boolean | null;
  cap_has_more: boolean | null;
  basis_refs: string[];
  declared_start: string | null;
  declared_end: string | null;
  observed_first: string | null;
  observed_last: string | null;
}

interface CheckResult {
  ok: boolean;
  error?: string;
  terminal?: string | null;
  bundle?: CheckedBundle;
}

function isObject(v: unknown): v is JsonObject {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function hasOwn(obj: JsonObject, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

// ------------------------------ time helpers -------------------------------

function daysInMonth(year: number, month: number): number {
  const table = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (month === 2) {
    const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
    return leap ? 29 : 28;
  }
  return table[month - 1];
}

const RFC3339_UTC_RE =
  /^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?([Zz]|[+-]00:00)$/;

/** Parse a UTC RFC 3339 timestamp into epoch milliseconds, or null if invalid. */
function parseUtcMs(v: unknown): number | null {
  if (typeof v !== "string") return null;
  const m = RFC3339_UTC_RE.exec(v);
  if (m === null) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const hour = Number(m[4]);
  const minute = Number(m[5]);
  const second = Number(m[6]);
  if (month < 1 || month > 12) return null;
  if (day < 1 || day > daysInMonth(year, month)) return null;
  if (hour > 23 || minute > 59 || second > 59) return null;
  const dt = new Date(0);
  dt.setUTCFullYear(year, month - 1, day);
  dt.setUTCHours(hour, minute, second, 0);
  let ms = dt.getTime();
  if (!Number.isFinite(ms)) return null;
  if (m[7] !== undefined) {
    ms += Math.round(Number("0." + m[7]) * 1000);
  }
  return ms;
}

function formatUtcMs(ms: number): string {
  const iso = new Date(ms).toISOString();
  if (iso.endsWith(".000Z")) return iso.slice(0, -5) + "Z";
  return iso;
}

// --------------------------- construction guard ----------------------------

const BOOL_GATES = [
  "source_exhausted",
  "scope_coverage_proven",
  "results_exhausted",
  "cap_has_more",
];

const TIME_FIELDS = [
  "declared_start",
  "declared_end",
  "observed_first",
  "observed_last",
];

function guardError(msg: string): CheckResult {
  return { ok: false, error: msg };
}

function checkGateCase(c: unknown): CheckResult {
  if (!isObject(c)) return guardError("case must be a JSON object");
  if (!hasOwn(c, "bundle") || !isObject(c.bundle)) {
    return guardError("bundle must be a JSON object");
  }
  const b = c.bundle;

  // terminal_status must be null, "failed" or "denied"
  let terminal: string | null = null;
  if (hasOwn(c, "terminal_status") && c.terminal_status !== null) {
    if (c.terminal_status !== "failed" && c.terminal_status !== "denied") {
      return guardError('terminal_status must be null, "failed" or "denied"');
    }
    terminal = c.terminal_status;
  } else {
    terminal = null;
  }

  // five gates must exist and have allowed types
  for (const gate of BOOL_GATES) {
    if (!hasOwn(b, gate)) return guardError(`missing required gate field: ${gate}`);
    const val = b[gate];
    if (val !== null && typeof val !== "boolean") {
      return guardError(`${gate} must be boolean or null`);
    }
  }
  if (!hasOwn(b, "record_errors")) {
    return guardError("missing required gate field: record_errors");
  }
  const re = b.record_errors;
  if (re !== null) {
    if (typeof re !== "number" || !Number.isFinite(re) || !Number.isInteger(re) || re < 0) {
      return guardError("record_errors must be a non-negative integer or null");
    }
  }

  // basis_refs: must be string[] when present (missing treated as empty)
  let basisRefs: string[] = [];
  if (hasOwn(b, "basis_refs")) {
    const br = b.basis_refs;
    if (!Array.isArray(br)) return guardError("basis_refs must be an array of strings");
    for (const item of br) {
      if (typeof item !== "string") return guardError("basis_refs must be an array of strings");
    }
    basisRefs = br.slice();
  }
  if (b.scope_coverage_proven === true) {
    if (basisRefs.length === 0) {
      return guardError("basis_refs must be non-empty when scope_coverage_proven is true");
    }
    for (const item of basisRefs) {
      if (item.trim().length === 0) {
        return guardError("basis_refs entries must be non-empty when scope_coverage_proven is true");
      }
    }
  }

  // four descriptive time fields must exist and be valid UTC RFC3339 or null
  for (const field of TIME_FIELDS) {
    if (!hasOwn(b, field)) return guardError(`missing required time field: ${field}`);
    const val = b[field];
    if (val === null) continue;
    if (typeof val !== "string") {
      return guardError(`${field} must be a valid UTC RFC3339 string or null`);
    }
    if (parseUtcMs(val) === null) {
      return guardError(`${field} must be a valid UTC RFC3339 string or null`);
    }
  }

  const bundle: CheckedBundle = {
    source_exhausted: b.source_exhausted,
    record_errors: re,
    scope_coverage_proven: b.scope_coverage_proven,
    results_exhausted: b.results_exhausted,
    cap_has_more: b.cap_has_more,
    basis_refs: basisRefs,
    declared_start: b.declared_start,
    declared_end: b.declared_end,
    observed_first: b.observed_first,
    observed_last: b.observed_last,
  };
  return { ok: true, terminal, bundle };
}

// ------------------------------- decision kernel ---------------------------

/**
 * SPEC §3.3: list every unsatisfied gate in the fixed gate order
 * (note: this order differs from the completeness_category priority).
 */
function computeDeficiencies(b: CheckedBundle): string[] {
  const out: string[] = [];
  if (b.source_exhausted !== true) out.push("source_scan_incomplete");
  if (b.record_errors !== 0) out.push("record_errors");
  if (b.scope_coverage_proven !== true) out.push("scope_coverage_unproven");
  if (b.results_exhausted !== true) out.push("result_page_not_exhausted");
  if (b.cap_has_more === null) out.push("result_limit_unknown");
  else if (b.cap_has_more === true) out.push("result_limit_reached");
  return out;
}

function failedAssessment(category: string, basis: string, deficiencies: string[]): JsonObject {
  return {
    fetch_status: "partial",
    is_truncated: true,
    complete_for_requested_scope: false,
    completeness_category: category,
    completeness_basis: basis,
    deficiencies,
  };
}

function assessKernel(b: CheckedBundle, terminal: string | null): JsonObject {
  if (terminal === "failed" || terminal === "denied") {
    // SPEC §3.1: terminal status bypasses the five gates; only list the terminal failure.
    return {
      fetch_status: terminal,
      is_truncated: false,
      complete_for_requested_scope: false,
      completeness_category: terminal,
      completeness_basis: terminal,
      deficiencies: [terminal],
    };
  }

  const deficiencies = computeDeficiencies(b);

  // fixed priority: first hit wins
  if (b.record_errors !== 0) {
    return failedAssessment("record_errors", "record_errors", deficiencies);
  }
  if (b.source_exhausted !== true) {
    return failedAssessment("source_scan_incomplete", "source_scan_incomplete", deficiencies);
  }
  if (b.scope_coverage_proven !== true) {
    return failedAssessment("scope_coverage_unproven", "scope_coverage_unproven", deficiencies);
  }
  if (b.cap_has_more !== false) {
    return failedAssessment(
      "result_limit_reached",
      b.cap_has_more === true ? "result_limit_reached" : "result_limit_unknown",
      deficiencies
    );
  }
  if (b.results_exhausted !== true) {
    return failedAssessment("result_page_not_exhausted", "result_page_not_exhausted", deficiencies);
  }
  return {
    fetch_status: "complete",
    is_truncated: false,
    complete_for_requested_scope: true,
    completeness_category: "complete",
    completeness_basis: "complete",
    deficiencies: [],
  };
}

// -------------------------------- adapter ----------------------------------

function parseDurationMs(raw: string): number | null {
  const m = /^\s*([0-9]+(?:\.[0-9]+)?)\s*(ms|s|m|h)?\s*$/i.exec(raw);
  if (m === null) return null;
  const n = Number(m[1]);
  const unit = (m[2] ?? "s").toLowerCase();
  const mult = unit === "ms" ? 1 : unit === "s" ? 1000 : unit === "m" ? 60000 : 3600000;
  const ms = n * mult;
  if (!Number.isFinite(ms) || ms <= 0) return null;
  return Math.round(ms);
}

const NUMBER_RE = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

function isValidPayload(raw: string): boolean {
  const s = raw.trim();
  if (!NUMBER_RE.test(s)) return false;
  return Number.isFinite(Number(s));
}

interface RawRow {
  kind: string;
  tsMs: number | null;
  payloadRaw: string;
}

interface FrameRow {
  tsMs: number;
  payloadOk: boolean;
}

interface CorruptRow {
  attrMs: number | null;
}

interface ParsedCsv {
  captureError: boolean;
  periodMs: number;
  heartbeats: number[];
  frames: FrameRow[];
  corrupt: CorruptRow[];
  allValidTs: number[];
}

function parseCsvText(text: string): ParsedCsv {
  let src = text;
  if (src.length > 0 && src.charCodeAt(0) === 0xfeff) src = src.slice(1);
  const lines = src.split(/\r\n|\n|\r/);

  let beforeHeader = true;
  let captureError = false;
  let periodMs = 1000;
  const rows: RawRow[] = [];

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line.length === 0) continue;

    if (beforeHeader && line.startsWith("#")) {
      if (/^#\s*CAPTURE_ERROR\b/.test(line)) captureError = true;
      const mp = /^#\s*capture\s+frame_period\s*=\s*([^\s#]+)/i.exec(line);
      if (mp !== null) {
        const d = parseDurationMs(mp[1]);
        if (d !== null) periodMs = d;
      }
      continue;
    }

    if (beforeHeader) {
      const hdr = line.split(",").map((s) => s.trim().toLowerCase());
      if (hdr.length >= 3 && hdr[0] === "kind" && hdr[1] === "utc" && hdr[2] === "payload") {
        beforeHeader = false;
        continue;
      }
      beforeHeader = false;
      // not a header: fall through and treat as a data row
    } else if (line.startsWith("#")) {
      if (/^#\s*CAPTURE_ERROR\b/.test(line)) {
        captureError = true;
        continue;
      }
      // other comments after the header are treated as corrupt rows
    }

    const parts = line.split(",");
    const kind = (parts[0] ?? "").trim();
    const tsRaw = (parts[1] ?? "").trim();
    const payloadRaw = parts.length >= 3 ? (parts[2] ?? "").trim() : "";
    const tsMs = tsRaw.length > 0 ? parseUtcMs(tsRaw) : null;
    rows.push({ kind, tsMs, payloadRaw });
  }

  // previous / next valid timestamp in file order, for timestamp-less corrupt rows
  const prevValid: (number | null)[] = new Array(rows.length).fill(null);
  let cur: number | null = null;
  for (let i = 0; i < rows.length; i++) {
    const ts = rows[i].tsMs;
    if (ts !== null) cur = ts;
    prevValid[i] = cur;
  }
  const nextValid: (number | null)[] = new Array(rows.length).fill(null);
  cur = null;
  for (let i = rows.length - 1; i >= 0; i--) {
    const ts = rows[i].tsMs;
    if (ts !== null) cur = ts;
    nextValid[i] = cur;
  }

  const heartbeats: number[] = [];
  const frames: FrameRow[] = [];
  const corrupt: CorruptRow[] = [];
  const allValidTs: number[] = [];

  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    if (r.tsMs !== null) allValidTs.push(r.tsMs);

    if (r.kind === "heartbeat" && r.tsMs !== null) {
      heartbeats.push(r.tsMs);
      continue;
    }
    if (r.kind === "frame" && r.tsMs !== null) {
      frames.push({ tsMs: r.tsMs, payloadOk: isValidPayload(r.payloadRaw) });
      continue;
    }
    // corrupt row: own timestamp when parseable, else positional attribution
    let attr: number | null = null;
    if (r.tsMs !== null) {
      attr = r.tsMs;
    } else if (prevValid[i] !== null) {
      attr = prevValid[i];
    } else {
      attr = nextValid[i];
    }
    corrupt.push({ attrMs: attr });
  }

  return { captureError, periodMs, heartbeats, frames, corrupt, allValidTs };
}

function minMax(values: number[]): [number, number] | null {
  if (values.length === 0) return null;
  let mn = values[0];
  let mx = values[0];
  for (const v of values) {
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  return [mn, mx];
}

function handleAdapterCase(c: unknown): JsonObject {
  const id = isObject(c) ? (c.id ?? null) : null;
  if (!isObject(c)) {
    return { id, error: "case must be a JSON object" };
  }

  const csvPath = typeof c.csv_path === "string" ? c.csv_path : "";
  const declaredStart = typeof c.start === "string" ? c.start : null;
  const declaredEnd = typeof c.end === "string" ? c.end : null;
  const startMs = parseUtcMs(c.start);
  const endMs = parseUtcMs(c.end);

  let text: string | null = null;
  let readFailed = false;
  if (csvPath.length === 0) {
    readFailed = true;
  } else {
    try {
      text = fs.readFileSync(csvPath, "utf8");
    } catch {
      text = null;
      readFailed = true;
    }
  }

  // missing/unreadable file (or unusable window): source_exhausted=false, terminal=failed
  if (readFailed || text === null || startMs === null || endMs === null) {
    const failBundle: CheckedBundle = {
      source_exhausted: false,
      record_errors: null,
      scope_coverage_proven: null,
      results_exhausted: true,
      cap_has_more: false,
      basis_refs: [],
      declared_start: declaredStart,
      declared_end: declaredEnd,
      observed_first: null,
      observed_last: null,
    };
    return {
      id,
      bundle: failBundle,
      assessment: assessKernel(failBundle, "failed"),
    };
  }

  const parsed = parseCsvText(text);
  const sourceExhausted = !parsed.captureError;

  const inWindow = (ms: number): boolean => ms >= startMs && ms < endMs;

  // record_errors: bad-payload frames in window + corrupt rows attributed to window
  let recordErrors = 0;
  let validFramesInWindow = 0;
  for (const f of parsed.frames) {
    if (!inWindow(f.tsMs)) continue;
    if (f.payloadOk) validFramesInWindow += 1;
    else recordErrors += 1;
  }
  for (const cr of parsed.corrupt) {
    if (cr.attrMs === null) {
      // unattributable corrupt line: conservatively treat as in-window
      recordErrors += 1;
    } else if (inWindow(cr.attrMs)) {
      recordErrors += 1;
    }
  }

  // heartbeat coverage interval [first, last]
  const hbRange = minMax(parsed.heartbeats);
  const hbKnown = hbRange !== null;
  const hbFirst = hbRange !== null ? hbRange[0] : null;
  const hbLast = hbRange !== null ? hbRange[1] : null;
  let hbCovered = false;
  if (hbKnown && hbFirst !== null && hbLast !== null) {
    hbCovered = startMs >= hbFirst && endMs <= hbLast;
  }

  // expected slots origin + k*period in [start, end), k >= 0
  let slotCounts: Map<number, number> | null = null;
  let expectedSlots: number[] = [];
  if (hbKnown && hbFirst !== null) {
    const periodMs = parsed.periodMs;
    const kMinRaw = Math.ceil((startMs - hbFirst) / periodMs);
    const kMin = Math.max(0, kMinRaw);
    const kMax = Math.ceil((endMs - hbFirst) / periodMs) - 1;
    if (kMax >= kMin && kMax - kMin <= 2_000_000) {
      for (let k = kMin; k <= kMax; k++) {
        const t = hbFirst + k * periodMs;
        if (t >= startMs && t < endMs) expectedSlots.push(k);
      }
      slotCounts = new Map<number, number>();
      for (const k of expectedSlots) slotCounts.set(k, 0);
      for (const f of parsed.frames) {
        if (!inWindow(f.tsMs) || !f.payloadOk) continue;
        const delta = f.tsMs - hbFirst;
        const k = Math.round(delta / periodMs);
        const slotTs = hbFirst + k * periodMs;
        if (Math.abs(f.tsMs - slotTs) <= 1 && slotCounts.has(k)) {
          slotCounts.set(k, (slotCounts.get(k) as number) + 1);
        }
      }
    } else if (kMax < kMin) {
      slotCounts = new Map<number, number>();
    }
  }

  let slotMismatch = false;
  if (slotCounts !== null) {
    for (const k of expectedSlots) {
      if (slotCounts.get(k) !== 1) {
        slotMismatch = true;
        break;
      }
    }
  }

  let scope: boolean | null;
  let basisRefs: string[] = [];
  if (
    sourceExhausted === true &&
    recordErrors === 0 &&
    hbCovered &&
    slotCounts !== null &&
    !slotMismatch
  ) {
    scope = true;
    const periodMs = parsed.periodMs;
    let slotPart: string;
    if (expectedSlots.length > 0) {
      const firstSlotMs = (hbFirst as number) + expectedSlots[0] * periodMs;
      const lastSlotMs = (hbFirst as number) + expectedSlots[expectedSlots.length - 1] * periodMs;
      slotPart =
        "slots:" +
        formatUtcMs(firstSlotMs) +
        ".." +
        formatUtcMs(lastSlotMs) +
        ";k=" +
        String(expectedSlots[0]) +
        ".." +
        String(expectedSlots[expectedSlots.length - 1]) +
        ";period_ms=" +
        String(periodMs);
    } else {
      slotPart = "slots:none;period_ms=" + String(periodMs);
    }
    basisRefs = [
      "file:" + path.basename(csvPath),
      "window:" + formatUtcMs(startMs) + "/" + formatUtcMs(endMs),
      slotPart,
      "heartbeats:" + formatUtcMs(hbFirst as number) + ".." + formatUtcMs(hbLast as number),
      "record_errors:0",
    ];
  } else {
    const hbOutside = hbKnown && !hbCovered;
    const knownDeficiency =
      recordErrors > 0 || hbOutside || (slotCounts !== null && slotMismatch);
    scope = knownDeficiency ? false : null;
  }

  // cap / results_exhausted
  let capHasMore = false;
  let resultsExhausted = true;
  let capLimit: number | null = null;
  if (
    typeof c.cap_limit === "number" &&
    Number.isFinite(c.cap_limit) &&
    Number.isInteger(c.cap_limit) &&
    c.cap_limit >= 0
  ) {
    capLimit = c.cap_limit;
  }
  if (capLimit !== null && validFramesInWindow > capLimit) {
    capHasMore = true;
    resultsExhausted = false;
  }

  // descriptive observed first/last over all timestamped rows
  let observedFirst: string | null = null;
  let observedLast: string | null = null;
  const obs = minMax(parsed.allValidTs);
  if (obs !== null) {
    observedFirst = formatUtcMs(obs[0]);
    observedLast = formatUtcMs(obs[1]);
  }

  const bundle: CheckedBundle = {
    source_exhausted: sourceExhausted,
    record_errors: recordErrors,
    scope_coverage_proven: scope,
    results_exhausted: resultsExhausted,
    cap_has_more: capHasMore,
    basis_refs: basisRefs,
    declared_start: declaredStart,
    declared_end: declaredEnd,
    observed_first: observedFirst,
    observed_last: observedLast,
  };

  let terminal: string | null = null;
  if (c.terminal_status === "failed" || c.terminal_status === "denied") {
    terminal = c.terminal_status;
  }

  return {
    id,
    bundle,
    assessment: assessKernel(bundle, terminal),
  };
}

// ---------------------------------- main -----------------------------------

function handleAssessCase(c: unknown): JsonObject {
  const id = isObject(c) ? (c.id ?? null) : null;
  const checked = checkGateCase(c);
  if (!checked.ok) {
    return { id, error: checked.error };
  }
  return {
    id,
    assessment: assessKernel(checked.bundle as CheckedBundle, checked.terminal as string | null),
  };
}

function main(): void {
  let raw = "";
  try {
    raw = fs.readFileSync(0, "utf8");
  } catch {
    raw = "";
  }
  if (raw.length > 0 && raw.charCodeAt(0) === 0xfeff) raw = raw.slice(1);

  let input: any = null;
  try {
    input = JSON.parse(raw);
  } catch {
    input = null;
  }

  let results: JsonObject[] = [];
  if (isObject(input)) {
    const task = input.task;
    const cases: unknown[] = Array.isArray(input.cases) ? input.cases : [];
    if (task === "assess") {
      results = cases.map(handleAssessCase);
    } else if (task === "adapter") {
      results = cases.map(handleAdapterCase);
    } else {
      results = cases.map((c) => ({
        id: isObject(c) ? (c.id ?? null) : null,
        error: "unknown task: " + String(task),
      }));
    }
  }

  const out = {
    language: "typescript",
    results,
    notes: NOTES,
  };
  process.stdout.write(JSON.stringify(out) + "\n");
}

main();
