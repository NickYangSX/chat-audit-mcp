// Cross-language conformance adapter (C# / .NET 10, System.Text.Json only).
// Implements SPEC.md: construction guard (2.4), assessment kernel (3), receive-integrity adapter (4),
// open-point choices documented in the top-level "notes" array (5).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace CsAdapter;

internal static class Program
{
    private const string LanguageName = "csharp";

    private static readonly Regex TimestampRx = new(
        @"^(?<y>\d{4})-(?<mo>\d{2})-(?<d>\d{2})[Tt](?<h>\d{2}):(?<mi>\d{2}):(?<s>\d{2})(?:\.(?<frac>\d{1,9}))?(?:[Zz]|[+-]00:00)$",
        RegexOptions.Compiled | RegexOptions.CultureInvariant);

    private static readonly Regex MetaRx = new(
        @"(?<k>[A-Za-z_]+)\s*=\s*(?<v>\d+(?:\.\d+)?)\s*(?<u>ms|s|m)?",
        RegexOptions.Compiled | RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);

    private static readonly string[] DefaultNotes =
    {
        "runtime: .NET SDK 10.0.402 (net10.0), pure C#, System.Text.Json only, no third-party packages; invoked through run.sh which builds once and then runs the produced dll directly so build/telemetry output never reaches stdout.",
        "guard: the five gate fields must all exist and be boolean or null; record_errors must exist and be a JSON integer >= 0 or null (negative, boolean, string, float such as 3.0, exponent form and overflow are rejected); basis_refs must be an array of strings (a missing or null basis_refs is read as empty, which is then rejected whenever scope_coverage_proven == true); the four time fields may be omitted (treated as null) but if present must be strict UTC RFC 3339 strings YYYY-MM-DDTHH:MM:SS[.1..9 digits](Z|z|+00:00|-00:00) denoting a real calendar instant (non-UTC offsets such as +08:00 and space separators are rejected).",
        "guard: validation order is bundle-is-object, gate fields (source_exhausted, scope_coverage_proven, results_exhausted, cap_has_more), record_errors, basis_refs, four time fields, then terminal_status; the first violation is reported as {\"id\": ..., \"error\": \"...\"} with messages prefixed 'guard:', 'terminal:', 'adapter:' or 'case:'.",
        "guard: terminal_status accepts only null, \"failed\" or \"denied\"; any other value or type is rejected with an error entry (SPEC 3.1).",
        "kernel: tri-state nulls are kept as C# bool? / long? and tested with lifted comparisons ('record_errors != 0', 'field != true', 'cap_has_more != false'), so null is never collapsed into false/0; priority order and basis strings follow SPEC 3.2 exactly (cap_has_more == true -> category/basis 'result_limit_reached'; cap_has_more == null -> category 'result_limit_reached' and basis 'result_limit_unknown').",
        "adapter/open-point basis_refs: the naming granularity chosen for basis_refs when scope_coverage_proven == true is exactly the ordered list [\"file:<basename of csv_path>\", \"slots:<firstSlot>..<lastSlot> expected=<n> valid=<n>\", \"heartbeat:<firstHeartbeat>..<lastHeartbeat>\", \"record_errors:0\"], timestamps normalized as yyyy-MM-ddTHH:mm:ssZ (fractional part only when non-zero); for a window that contains no expected slot the slots ref is \"slots:none expected=0 valid=0\".",
        "adapter/open-point undated corrupt lines: a corrupt line without a parseable UTC timestamp is attributed to a request window iff the window intersects the closed span [first dated row, last dated row] of the file (dated rows include dated corrupt rows); if the file has no dated rows at all the undated corrupt lines are attributed to every window. Each such line adds 1 to record_errors for an attributed window.",
        "adapter/open-point coverage boundary: heartbeat coverage is the closed interval [first heartbeat, last heartbeat] and the half-open window [start, end) is inside iff first_hb <= start and end <= last_hb. A window reaching past the last heartbeat is treated as known-not-covered (scope_coverage_proven = false); null is used only when no slot plan can be built at all (no heartbeats in the file).",
        "adapter/open-point duplicates: a second valid frame for the same slot is NOT counted in record_errors; it only makes scope_coverage_proven = false, because every expected slot must hold exactly one valid frame. By the same rule an off-grid valid frame inside the window is not a record_error either, but it blocks the proof: valid frames inside the window must map one-to-one onto the expected slots.",
        "adapter record_errors composition: corrupt rows that carry a parseable UTC timestamp in column 2 (frame with illegal/non-finite payload or missing payload, heartbeat with unexpected payload, unknown kind) and whose timestamp lies in [start, end) + attributed undated corrupt lines; corrupt rows outside the window are ignored. A frame payload is valid only if it is a finite number in invariant culture (NaN, Infinity, empty, thousands separators, trailing units are all invalid).",
        "adapter/open-point encoding and newlines: the CSV is decoded as UTF-8 (invalid sequences replaced), one leading BOM is stripped, CRLF, LF and lone CR are all accepted as line separators, blank lines are ignored, any line starting with '#' is treated as a metadata/comment line ('# CAPTURE_ERROR' detected case-insensitively, value sets source_exhausted = false), and a 'kind,utc,payload' header line is skipped. frame_period is read from '# capture frame_period=<n>s|ms|m' metadata and defaults to 1s when absent; the slot origin is the earliest heartbeat and slots are origin + k*period for integer k >= 0 computed in exact ticks.",
        "adapter: an unreadable or missing file yields bundle {source_exhausted:false, record_errors:null, scope_coverage_proven:false, results_exhausted:null, cap_has_more:null, basis_refs:[], declared_start:null, declared_end:null, observed_first:null, observed_last:null} and terminal_status 'failed'; an explicit terminal_status supplied by the case (e.g. 'denied') is kept instead of 'failed'.",
        "adapter: declared_start / declared_end echo the request start / end strings verbatim; observed_first / observed_last are the min / max timestamps among valid dated rows (heartbeats plus valid frames); none of these four fields takes part in any proof.",
        "adapter: cap_limit compares against valid frames inside the window counted per row (duplicates included); cap_has_more = true and results_exhausted = false only when that count exceeds cap_limit, otherwise cap_has_more = false and results_exhausted = true. start must be strictly earlier than end, otherwise an error entry is returned.",
        "output: one compact UTF-8 JSON object on stdout without BOM and without trailing text; non-ASCII characters are not escaped. A fatal input problem (unparseable JSON, missing task/cases, unknown task) yields results: [] plus a 'fatal: ...' note instead of crashing."
    };

    private static int Main()
    {
        List<ResultEntry> results;
        var notes = new List<string>(DefaultNotes);
        try
        {
            byte[] input = ReadAllStdin();
            results = Dispatch(input, notes);
        }
        catch (Exception ex)
        {
            results = new List<ResultEntry>();
            notes.Add("fatal: " + ex.GetType().Name + ": " + ex.Message);
        }

        byte[] output = Serialize(results, notes);
        using Stream stdout = Console.OpenStandardOutput();
        stdout.Write(output, 0, output.Length);
        stdout.Flush();
        return 0;
    }

    // ---------------------------------------------------------------- input / dispatch

    private static byte[] ReadAllStdin()
    {
        using Stream stdin = Console.OpenStandardInput();
        using var ms = new MemoryStream();
        stdin.CopyTo(ms);
        byte[] bytes = ms.ToArray();
        if (bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF)
        {
            byte[] trimmed = new byte[bytes.Length - 3];
            Array.Copy(bytes, 3, trimmed, 0, trimmed.Length);
            return trimmed;
        }
        return bytes;
    }

    private static List<ResultEntry> Dispatch(byte[] input, List<string> notes)
    {
        var results = new List<ResultEntry>();
        using JsonDocument doc = JsonDocument.Parse(input, new JsonDocumentOptions
        {
            AllowTrailingCommas = false,
            CommentHandling = JsonCommentHandling.Disallow
        });
        JsonElement root = doc.RootElement;
        if (root.ValueKind != JsonValueKind.Object)
        {
            notes.Add("fatal: input root must be a JSON object");
            return results;
        }
        if (!root.TryGetProperty("task", out JsonElement taskEl) || taskEl.ValueKind != JsonValueKind.String)
        {
            notes.Add("fatal: missing string field 'task'");
            return results;
        }
        string task = taskEl.GetString() ?? string.Empty;
        if (task != "assess" && task != "adapter")
        {
            notes.Add("fatal: unknown task '" + task + "' (expected 'assess' or 'adapter')");
            return results;
        }
        if (!root.TryGetProperty("cases", out JsonElement casesEl) || casesEl.ValueKind != JsonValueKind.Array)
        {
            notes.Add("fatal: missing array field 'cases'");
            return results;
        }
        foreach (JsonElement caseEl in casesEl.EnumerateArray())
        {
            results.Add(task == "assess" ? HandleGateCase(caseEl) : HandleAdapterCase(caseEl));
        }
        return results;
    }

    // ---------------------------------------------------------------- data holders

    private sealed class Bundle
    {
        public bool? SourceExhausted;
        public long? RecordErrors;
        public bool? ScopeCoverageProven;
        public bool? ResultsExhausted;
        public bool? CapHasMore;
        public List<string> BasisRefs = new();
        public string? DeclaredStart;
        public string? DeclaredEnd;
        public string? ObservedFirst;
        public string? ObservedLast;
    }

    private sealed class Assessment
    {
        public string FetchStatus = string.Empty;
        public bool IsTruncated;
        public bool CompleteForRequestedScope;
        public string Category = string.Empty;
        public string Basis = string.Empty;
        public List<string> Deficiencies = new();
    }

    private sealed class ResultEntry
    {
        public string Id = string.Empty;
        public string? Error;
        public Bundle? Bundle;
        public Assessment? Assessment;

        public static ResultEntry Fail(string id, string error) => new() { Id = id, Error = error };
    }

    // ---------------------------------------------------------------- kernel (SPEC section 3)

    // SPEC 3.3 (Wire v0.2): deficiencies lists EVERY unmet gate in the fixed gate order, which
    // differs from the category priority of 3.2 (record_errors comes first there).
    private static List<string> Deficiencies(Bundle b)
    {
        var d = new List<string>();
        if (b.SourceExhausted != true) d.Add("source_scan_incomplete");
        if (b.RecordErrors != 0) d.Add("record_errors");
        if (b.ScopeCoverageProven != true) d.Add("scope_coverage_unproven");
        if (b.ResultsExhausted != true) d.Add("result_page_not_exhausted");
        if (b.CapHasMore == null) d.Add("result_limit_unknown");
        else if (b.CapHasMore == true) d.Add("result_limit_reached");
        return d;
    }

    private static Assessment Assess(Bundle b, string? terminalStatus)
    {
        // SPEC 3.1: terminal failure bypasses the five gates; deficiencies only names the terminal state.
        if (terminalStatus == "failed" || terminalStatus == "denied")
        {
            return new Assessment
            {
                FetchStatus = terminalStatus,
                IsTruncated = false,
                CompleteForRequestedScope = false,
                Category = terminalStatus,
                Basis = terminalStatus,
                Deficiencies = new List<string> { terminalStatus }
            };
        }

        static Assessment Partial(string category, string basis, List<string> deficiencies) => new()
        {
            FetchStatus = "partial",
            IsTruncated = true,
            CompleteForRequestedScope = false,
            Category = category,
            Basis = basis,
            Deficiencies = deficiencies
        };

        // 1. record_errors != 0  (covers null and > 0 through lifted comparison)
        if (b.RecordErrors != 0) return Partial("record_errors", "record_errors", Deficiencies(b));

        // 2. source_exhausted != true  (covers false and null)
        if (b.SourceExhausted != true) return Partial("source_scan_incomplete", "source_scan_incomplete", Deficiencies(b));

        // 3. scope_coverage_proven != true  (covers false and null)
        if (b.ScopeCoverageProven != true) return Partial("scope_coverage_unproven", "scope_coverage_unproven", Deficiencies(b));

        // 4. cap_has_more != false  (covers true and null); polarity is inverted by design
        if (b.CapHasMore != false)
        {
            return Partial("result_limit_reached", b.CapHasMore == true ? "result_limit_reached" : "result_limit_unknown", Deficiencies(b));
        }

        // 5. results_exhausted != true  (covers false and null)
        if (b.ResultsExhausted != true) return Partial("result_page_not_exhausted", "result_page_not_exhausted", Deficiencies(b));

        // 6. all five gates passed -> deficiencies is the empty array
        return new Assessment
        {
            FetchStatus = "complete",
            IsTruncated = false,
            CompleteForRequestedScope = true,
            Category = "complete",
            Basis = "complete",
            Deficiencies = new List<string>()
        };
    }

    // ---------------------------------------------------------------- assess task (guard + kernel)

    private static ResultEntry HandleGateCase(JsonElement caseEl)
    {
        if (caseEl.ValueKind != JsonValueKind.Object)
        {
            return ResultEntry.Fail(string.Empty, "case: each case must be a JSON object");
        }

        string id;
        string? idError = ReadId(caseEl, out id);
        if (idError != null) return ResultEntry.Fail(id, idError);

        if (!caseEl.TryGetProperty("bundle", out JsonElement bundleEl) || bundleEl.ValueKind != JsonValueKind.Object)
        {
            return ResultEntry.Fail(id, "guard: 'bundle' must be a JSON object");
        }

        string? err = ReadGateBool(bundleEl, "source_exhausted", out bool? sourceExhausted);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadGateBool(bundleEl, "scope_coverage_proven", out bool? scopeProven);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadGateBool(bundleEl, "results_exhausted", out bool? resultsExhausted);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadGateBool(bundleEl, "cap_has_more", out bool? capHasMore);
        if (err != null) return ResultEntry.Fail(id, err);

        if (!bundleEl.TryGetProperty("record_errors", out JsonElement reEl))
        {
            return ResultEntry.Fail(id, "guard: missing field 'record_errors'");
        }
        long? recordErrors = null;
        if (reEl.ValueKind == JsonValueKind.Null)
        {
            recordErrors = null;
        }
        else if (reEl.ValueKind == JsonValueKind.Number)
        {
            if (!reEl.TryGetInt64(out long rv))
            {
                return ResultEntry.Fail(id, "guard: record_errors must be a non-negative integer or null, got non-integer number " + reEl.GetRawText());
            }
            if (rv < 0)
            {
                return ResultEntry.Fail(id, "guard: record_errors must be a non-negative integer or null, got " + rv.ToString(CultureInfo.InvariantCulture));
            }
            recordErrors = rv;
        }
        else
        {
            return ResultEntry.Fail(id, "guard: record_errors must be a non-negative integer or null, got " + KindName(reEl.ValueKind));
        }

        var basisRefs = new List<string>();
        if (bundleEl.TryGetProperty("basis_refs", out JsonElement brEl) && brEl.ValueKind != JsonValueKind.Null)
        {
            if (brEl.ValueKind != JsonValueKind.Array)
            {
                return ResultEntry.Fail(id, "guard: basis_refs must be an array of strings, got " + KindName(brEl.ValueKind));
            }
            int idx = 0;
            foreach (JsonElement item in brEl.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.String)
                {
                    return ResultEntry.Fail(id, "guard: basis_refs[" + idx.ToString(CultureInfo.InvariantCulture) + "] must be a string, got " + KindName(item.ValueKind));
                }
                basisRefs.Add(item.GetString() ?? string.Empty);
                idx++;
            }
        }
        if (scopeProven == true && basisRefs.Count == 0)
        {
            return ResultEntry.Fail(id, "guard: scope_coverage_proven=true requires non-empty basis_refs");
        }

        string? declaredStart = null;
        string? declaredEnd = null;
        string? observedFirst = null;
        string? observedLast = null;
        err = ReadTimeField(bundleEl, "declared_start", out declaredStart);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadTimeField(bundleEl, "declared_end", out declaredEnd);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadTimeField(bundleEl, "observed_first", out observedFirst);
        if (err != null) return ResultEntry.Fail(id, err);
        err = ReadTimeField(bundleEl, "observed_last", out observedLast);
        if (err != null) return ResultEntry.Fail(id, err);

        err = ReadTerminalStatus(caseEl, out string? terminal);
        if (err != null) return ResultEntry.Fail(id, err);

        var bundle = new Bundle
        {
            SourceExhausted = sourceExhausted,
            RecordErrors = recordErrors,
            ScopeCoverageProven = scopeProven,
            ResultsExhausted = resultsExhausted,
            CapHasMore = capHasMore,
            BasisRefs = basisRefs,
            DeclaredStart = declaredStart,
            DeclaredEnd = declaredEnd,
            ObservedFirst = observedFirst,
            ObservedLast = observedLast
        };

        return new ResultEntry { Id = id, Bundle = null, Assessment = Assess(bundle, terminal) };
    }

    private static string? ReadId(JsonElement caseEl, out string id)
    {
        id = string.Empty;
        if (!caseEl.TryGetProperty("id", out JsonElement idEl)) return "case: missing field 'id'";
        if (idEl.ValueKind != JsonValueKind.String) return "case: field 'id' must be a string";
        id = idEl.GetString() ?? string.Empty;
        return null;
    }

    private static string? ReadGateBool(JsonElement obj, string name, out bool? value)
    {
        value = null;
        if (!obj.TryGetProperty(name, out JsonElement el)) return "guard: missing gate field '" + name + "'";
        switch (el.ValueKind)
        {
            case JsonValueKind.Null:
                value = null;
                return null;
            case JsonValueKind.True:
                value = true;
                return null;
            case JsonValueKind.False:
                value = false;
                return null;
            default:
                return "guard: gate field '" + name + "' must be boolean or null, got " + KindName(el.ValueKind);
        }
    }

    private static string? ReadTimeField(JsonElement obj, string name, out string? value)
    {
        value = null;
        if (!obj.TryGetProperty(name, out JsonElement el)) return null;
        if (el.ValueKind == JsonValueKind.Null) return null;
        if (el.ValueKind != JsonValueKind.String)
        {
            return "guard: field '" + name + "' must be a valid UTC RFC 3339 timestamp string or null, got " + KindName(el.ValueKind);
        }
        string s = el.GetString() ?? string.Empty;
        if (!TryParseUtc(s, out _))
        {
            return "guard: field '" + name + "' is not a valid UTC RFC 3339 timestamp: \"" + s + "\"";
        }
        value = s;
        return null;
    }

    private static string? ReadTerminalStatus(JsonElement caseEl, out string? terminal)
    {
        terminal = null;
        if (!caseEl.TryGetProperty("terminal_status", out JsonElement tEl) || tEl.ValueKind == JsonValueKind.Null) return null;
        if (tEl.ValueKind != JsonValueKind.String)
        {
            return "terminal: terminal_status must be null, \"failed\" or \"denied\", got " + KindName(tEl.ValueKind);
        }
        string ts = tEl.GetString() ?? string.Empty;
        if (ts != "failed" && ts != "denied")
        {
            return "terminal: invalid terminal_status \"" + ts + "\" (must be null, \"failed\" or \"denied\")";
        }
        terminal = ts;
        return null;
    }

    private static string KindName(JsonValueKind kind) => kind switch
    {
        JsonValueKind.Object => "object",
        JsonValueKind.Array => "array",
        JsonValueKind.String => "string",
        JsonValueKind.Number => "number",
        JsonValueKind.True => "boolean",
        JsonValueKind.False => "boolean",
        JsonValueKind.Null => "null",
        _ => "undefined"
    };

    // ---------------------------------------------------------------- adapter task (SPEC section 4)

    private sealed class ParsedCsv
    {
        public bool CaptureError;
        public bool HasFramePeriod;
        public double FramePeriodSeconds = 1.0;
        public readonly List<long> HeartbeatTicks = new();
        public readonly List<FrameRow> Frames = new();
        public readonly List<long> DatedCorruptTicks = new();
        public int UndatedCorrupt;
        public readonly List<long> ObservedTicks = new();
    }

    private readonly struct FrameRow
    {
        public readonly long Ticks;
        public readonly bool PayloadValid;

        public FrameRow(long ticks, bool payloadValid)
        {
            Ticks = ticks;
            PayloadValid = payloadValid;
        }
    }

    private static ResultEntry HandleAdapterCase(JsonElement caseEl)
    {
        if (caseEl.ValueKind != JsonValueKind.Object)
        {
            return ResultEntry.Fail(string.Empty, "case: each case must be a JSON object");
        }

        string id;
        string? err = ReadId(caseEl, out id);
        if (err != null) return ResultEntry.Fail(id, err);

        if (!caseEl.TryGetProperty("csv_path", out JsonElement pathEl) || pathEl.ValueKind != JsonValueKind.String)
        {
            return ResultEntry.Fail(id, "adapter: 'csv_path' must be a string");
        }
        string csvPath = pathEl.GetString() ?? string.Empty;

        if (!caseEl.TryGetProperty("start", out JsonElement startEl) || startEl.ValueKind != JsonValueKind.String
            || !TryParseUtc(startEl.GetString(), out DateTimeOffset start))
        {
            return ResultEntry.Fail(id, "adapter: 'start' must be a valid UTC RFC 3339 timestamp string");
        }
        if (!caseEl.TryGetProperty("end", out JsonElement endEl) || endEl.ValueKind != JsonValueKind.String
            || !TryParseUtc(endEl.GetString(), out DateTimeOffset end))
        {
            return ResultEntry.Fail(id, "adapter: 'end' must be a valid UTC RFC 3339 timestamp string");
        }
        string startRaw = startEl.GetString() ?? string.Empty;
        string endRaw = endEl.GetString() ?? string.Empty;
        if (start >= end) return ResultEntry.Fail(id, "adapter: 'start' must be strictly earlier than 'end'");

        long? capLimit = null;
        if (caseEl.TryGetProperty("cap_limit", out JsonElement capEl) && capEl.ValueKind != JsonValueKind.Null)
        {
            if (capEl.ValueKind != JsonValueKind.Number || !capEl.TryGetInt64(out long cl) || cl < 0)
            {
                return ResultEntry.Fail(id, "adapter: 'cap_limit' must be a non-negative integer or null");
            }
            capLimit = cl;
        }

        err = ReadTerminalStatus(caseEl, out string? caseTerminal);
        if (err != null) return ResultEntry.Fail(id, err);

        // ---- read source file
        byte[]? fileBytes = null;
        bool readable = false;
        try
        {
            if (File.Exists(csvPath))
            {
                fileBytes = File.ReadAllBytes(csvPath);
                readable = true;
            }
        }
        catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is NotSupportedException || ex is ArgumentException || ex is System.Security.SecurityException)
        {
            readable = false;
        }

        if (!readable || fileBytes == null)
        {
            var missing = new Bundle
            {
                SourceExhausted = false,
                RecordErrors = null,
                ScopeCoverageProven = false,
                ResultsExhausted = null,
                CapHasMore = null,
                BasisRefs = new List<string>(),
                DeclaredStart = null,
                DeclaredEnd = null,
                ObservedFirst = null,
                ObservedLast = null
            };
            string failedTerminal = caseTerminal ?? "failed";
            return new ResultEntry { Id = id, Bundle = missing, Assessment = Assess(missing, failedTerminal) };
        }

        // ---- parse
        string text = new UTF8Encoding(false, false).GetString(fileBytes);
        if (text.Length > 0 && text[0] == '\uFEFF') text = text.Substring(1);
        ParsedCsv csv = ParseCsv(text);

        long startTicks = start.UtcTicks;
        long endTicks = end.UtcTicks;

        // ---- gate 2: record_errors
        long recordErrors = 0;
        foreach (long t in csv.DatedCorruptTicks)
        {
            if (t >= startTicks && t < endTicks) recordErrors++;
        }
        if (csv.UndatedCorrupt > 0)
        {
            long minDated = long.MaxValue;
            long maxDated = long.MinValue;
            foreach (long t in csv.ObservedTicks)
            {
                if (t < minDated) minDated = t;
                if (t > maxDated) maxDated = t;
            }
            foreach (long t in csv.DatedCorruptTicks)
            {
                if (t < minDated) minDated = t;
                if (t > maxDated) maxDated = t;
            }
            bool attribute = minDated == long.MaxValue || (startTicks <= maxDated && endTicks > minDated);
            if (attribute) recordErrors += csv.UndatedCorrupt;
        }

        // ---- gate 1: source_exhausted
        bool sourceExhausted = !csv.CaptureError;

        // ---- heartbeat coverage and slot plan
        long? firstHbTicks = null;
        long? lastHbTicks = null;
        if (csv.HeartbeatTicks.Count > 0)
        {
            long mn = csv.HeartbeatTicks[0];
            long mx = csv.HeartbeatTicks[0];
            foreach (long t in csv.HeartbeatTicks)
            {
                if (t < mn) mn = t;
                if (t > mx) mx = t;
            }
            firstHbTicks = mn;
            lastHbTicks = mx;
        }

        List<long>? slots = null;
        if (firstHbTicks.HasValue)
        {
            double periodSeconds = csv.HasFramePeriod && csv.FramePeriodSeconds > 0 ? csv.FramePeriodSeconds : 1.0;
            long periodTicks = (long)Math.Round(periodSeconds * TimeSpan.TicksPerSecond, MidpointRounding.AwayFromZero);
            if (periodTicks <= 0) periodTicks = TimeSpan.TicksPerSecond;
            slots = new List<long>();
            long origin = firstHbTicks.Value;
            long k0 = 0;
            if (startTicks > origin) k0 = (startTicks - origin + periodTicks - 1) / periodTicks;
            for (long k = k0; ; k++)
            {
                long t;
                try
                {
                    t = checked(origin + k * periodTicks);
                }
                catch (OverflowException)
                {
                    break;
                }
                if (t >= endTicks) break;
                if (t < startTicks) continue;
                slots.Add(t);
                if (slots.Count >= 2000000) break;
            }
        }

        // ---- valid frames inside the window (counted per row)
        var validCountsByTick = new Dictionary<long, int>();
        int validFrameCount = 0;
        foreach (FrameRow f in csv.Frames)
        {
            if (!f.PayloadValid) continue;
            if (f.Ticks < startTicks || f.Ticks >= endTicks) continue;
            validFrameCount++;
            validCountsByTick.TryGetValue(f.Ticks, out int c);
            validCountsByTick[f.Ticks] = c + 1;
        }

        // ---- gate 3: scope_coverage_proven
        bool? scope;
        var basis = new List<string>();
        if (slots == null)
        {
            scope = null;
        }
        else if (!sourceExhausted || recordErrors != 0)
        {
            scope = false;
        }
        else if (!(firstHbTicks!.Value <= startTicks && endTicks <= lastHbTicks!.Value))
        {
            scope = false;
        }
        else
        {
            bool exact = validFrameCount == slots.Count;
            if (exact)
            {
                foreach (long s in slots)
                {
                    if (!validCountsByTick.TryGetValue(s, out int c) || c != 1)
                    {
                        exact = false;
                        break;
                    }
                }
            }
            if (exact)
            {
                scope = true;
                string slotRange = slots.Count == 0
                    ? "none"
                    : FormatUtc(slots[0]) + ".." + FormatUtc(slots[slots.Count - 1]);
                basis.Add("file:" + Path.GetFileName(csvPath));
                basis.Add("slots:" + slotRange
                    + " expected=" + slots.Count.ToString(CultureInfo.InvariantCulture)
                    + " valid=" + validFrameCount.ToString(CultureInfo.InvariantCulture));
                basis.Add("heartbeat:" + FormatUtc(firstHbTicks.Value) + ".." + FormatUtc(lastHbTicks.Value));
                basis.Add("record_errors:0");
            }
            else
            {
                scope = false;
            }
        }

        // ---- gate 4 and 5: cap_limit
        bool capHasMore;
        bool resultsExhausted;
        if (capLimit.HasValue && validFrameCount > capLimit.Value)
        {
            capHasMore = true;
            resultsExhausted = false;
        }
        else
        {
            capHasMore = false;
            resultsExhausted = true;
        }

        // ---- descriptive boundaries / observations (never used as proof)
        string? observedFirst = null;
        string? observedLast = null;
        if (csv.ObservedTicks.Count > 0)
        {
            long mn = csv.ObservedTicks[0];
            long mx = csv.ObservedTicks[0];
            foreach (long t in csv.ObservedTicks)
            {
                if (t < mn) mn = t;
                if (t > mx) mx = t;
            }
            observedFirst = FormatUtc(mn);
            observedLast = FormatUtc(mx);
        }

        var bundle = new Bundle
        {
            SourceExhausted = sourceExhausted,
            RecordErrors = recordErrors,
            ScopeCoverageProven = scope,
            ResultsExhausted = resultsExhausted,
            CapHasMore = capHasMore,
            BasisRefs = basis,
            DeclaredStart = startRaw,
            DeclaredEnd = endRaw,
            ObservedFirst = observedFirst,
            ObservedLast = observedLast
        };

        return new ResultEntry { Id = id, Bundle = bundle, Assessment = Assess(bundle, caseTerminal) };
    }

    private static ParsedCsv ParseCsv(string text)
    {
        var r = new ParsedCsv();
        foreach (string rawLine in SplitLines(text))
        {
            string line = rawLine.Trim();
            if (line.Length == 0) continue;

            if (line.StartsWith("#", StringComparison.Ordinal))
            {
                if (line.IndexOf("CAPTURE_ERROR", StringComparison.OrdinalIgnoreCase) >= 0) r.CaptureError = true;
                foreach (Match m in MetaRx.Matches(line))
                {
                    string key = m.Groups["k"].Value.ToLowerInvariant();
                    if (key != "frame_period") continue;
                    if (!double.TryParse(m.Groups["v"].Value, NumberStyles.Float, CultureInfo.InvariantCulture, out double val)) continue;
                    string unit = m.Groups["u"].Value.ToLowerInvariant();
                    double factor = unit == "ms" ? 0.001 : unit == "m" ? 60.0 : 1.0;
                    double seconds = val * factor;
                    if (seconds > 0 && !double.IsInfinity(seconds))
                    {
                        r.FramePeriodSeconds = seconds;
                        r.HasFramePeriod = true;
                    }
                }
                continue;
            }

            if (line.Equals("kind,utc,payload", StringComparison.OrdinalIgnoreCase)) continue;

            string[] parts = line.Split(',');
            string kind = parts[0].Trim();
            bool tsOk = false;
            DateTimeOffset ts = default;
            if (parts.Length >= 2) tsOk = TryParseUtc(parts[1].Trim(), out ts);
            if (tsOk)
            {
                long t = ts.UtcTicks;
                if (kind == "heartbeat" && TrailingFieldsEmpty(parts, 2))
                {
                    r.HeartbeatTicks.Add(t);
                    r.ObservedTicks.Add(t);
                    continue;
                }
                if (kind == "frame")
                {
                    string payload = parts.Length >= 3 ? string.Join(",", parts, 2, parts.Length - 2) : string.Empty;
                    bool ok = TryParseFiniteNumber(payload, out _);
                    r.Frames.Add(new FrameRow(t, ok));
                    if (ok) r.ObservedTicks.Add(t);
                    else r.DatedCorruptTicks.Add(t);
                    continue;
                }
                r.DatedCorruptTicks.Add(t);
            }
            else
            {
                r.UndatedCorrupt++;
            }
        }
        return r;
    }

    private static bool TrailingFieldsEmpty(string[] parts, int from)
    {
        for (int i = from; i < parts.Length; i++)
        {
            if (parts[i].Trim().Length != 0) return false;
        }
        return true;
    }

    private static bool TryParseFiniteNumber(string s, out double value)
    {
        value = 0;
        string t = s.Trim();
        if (t.Length == 0) return false;
        if (!double.TryParse(t, NumberStyles.Float, CultureInfo.InvariantCulture, out double v)) return false;
        if (double.IsNaN(v) || double.IsInfinity(v)) return false;
        value = v;
        return true;
    }

    private static IEnumerable<string> SplitLines(string text)
    {
        var sb = new StringBuilder();
        int i = 0;
        while (i < text.Length)
        {
            char c = text[i++];
            if (c == '\r')
            {
                if (i < text.Length && text[i] == '\n') i++;
                yield return sb.ToString();
                sb.Clear();
            }
            else if (c == '\n')
            {
                yield return sb.ToString();
                sb.Clear();
            }
            else
            {
                sb.Append(c);
            }
        }
        if (sb.Length > 0) yield return sb.ToString();
    }

    // ---------------------------------------------------------------- time helpers

    private static bool TryParseUtc(string? s, out DateTimeOffset value)
    {
        value = default;
        if (s is null) return false;
        Match m = TimestampRx.Match(s);
        if (!m.Success) return false;

        int year = int.Parse(m.Groups["y"].Value, CultureInfo.InvariantCulture);
        int month = int.Parse(m.Groups["mo"].Value, CultureInfo.InvariantCulture);
        int day = int.Parse(m.Groups["d"].Value, CultureInfo.InvariantCulture);
        int hour = int.Parse(m.Groups["h"].Value, CultureInfo.InvariantCulture);
        int minute = int.Parse(m.Groups["mi"].Value, CultureInfo.InvariantCulture);
        int second = int.Parse(m.Groups["s"].Value, CultureInfo.InvariantCulture);

        if (year < 1 || year > 9999) return false;
        if (month < 1 || month > 12) return false;
        if (day < 1 || day > DateTime.DaysInMonth(year, month)) return false;
        if (hour > 23 || minute > 59 || second > 59) return false;

        long ticks = new DateTime(year, month, day, hour, minute, second, DateTimeKind.Utc).Ticks;
        if (m.Groups["frac"].Success)
        {
            string frac = m.Groups["frac"].Value;
            if (frac.Length > 7) frac = frac.Substring(0, 7);
            frac = frac.PadRight(7, '0');
            ticks += long.Parse(frac, CultureInfo.InvariantCulture);
        }
        value = new DateTimeOffset(ticks, TimeSpan.Zero);
        return true;
    }

    private static string FormatUtc(long utcTicks)
    {
        var dto = new DateTimeOffset(utcTicks, TimeSpan.Zero);
        string head = dto.ToString("yyyy-MM-dd'T'HH:mm:ss", CultureInfo.InvariantCulture);
        long frac = utcTicks % TimeSpan.TicksPerSecond;
        if (frac == 0) return head + "Z";
        string f = frac.ToString("D7", CultureInfo.InvariantCulture).TrimEnd('0');
        return head + "." + f + "Z";
    }

    // ---------------------------------------------------------------- serialization

    private static byte[] Serialize(List<ResultEntry> results, List<string> notes)
    {
        using var ms = new MemoryStream();
        using (var w = new Utf8JsonWriter(ms, new JsonWriterOptions
        {
            Indented = false,
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        }))
        {
            w.WriteStartObject();
            w.WriteString("language", LanguageName);
            w.WriteStartArray("results");
            foreach (ResultEntry entry in results)
            {
                w.WriteStartObject();
                w.WriteString("id", entry.Id);
                if (entry.Error != null)
                {
                    w.WriteString("error", entry.Error);
                }
                else
                {
                    if (entry.Bundle != null)
                    {
                        w.WritePropertyName("bundle");
                        WriteBundle(w, entry.Bundle);
                    }
                    if (entry.Assessment != null)
                    {
                        w.WritePropertyName("assessment");
                        WriteAssessment(w, entry.Assessment);
                    }
                }
                w.WriteEndObject();
            }
            w.WriteEndArray();
            w.WriteStartArray("notes");
            foreach (string n in notes) w.WriteStringValue(n);
            w.WriteEndArray();
            w.WriteEndObject();
        }
        return ms.ToArray();
    }

    private static void WriteBundle(Utf8JsonWriter w, Bundle b)
    {
        w.WriteStartObject();
        WriteNullableBool(w, "source_exhausted", b.SourceExhausted);
        if (b.RecordErrors.HasValue) w.WriteNumber("record_errors", b.RecordErrors.Value);
        else w.WriteNull("record_errors");
        WriteNullableBool(w, "scope_coverage_proven", b.ScopeCoverageProven);
        WriteNullableBool(w, "results_exhausted", b.ResultsExhausted);
        WriteNullableBool(w, "cap_has_more", b.CapHasMore);
        w.WriteStartArray("basis_refs");
        foreach (string s in b.BasisRefs) w.WriteStringValue(s);
        w.WriteEndArray();
        WriteNullableString(w, "declared_start", b.DeclaredStart);
        WriteNullableString(w, "declared_end", b.DeclaredEnd);
        WriteNullableString(w, "observed_first", b.ObservedFirst);
        WriteNullableString(w, "observed_last", b.ObservedLast);
        w.WriteEndObject();
    }

    private static void WriteAssessment(Utf8JsonWriter w, Assessment a)
    {
        w.WriteStartObject();
        w.WriteString("fetch_status", a.FetchStatus);
        w.WriteBoolean("is_truncated", a.IsTruncated);
        w.WriteBoolean("complete_for_requested_scope", a.CompleteForRequestedScope);
        w.WriteString("completeness_category", a.Category);
        w.WriteString("completeness_basis", a.Basis);
        w.WriteStartArray("deficiencies");
        foreach (string s in a.Deficiencies) w.WriteStringValue(s);
        w.WriteEndArray();
        w.WriteEndObject();
    }

    private static void WriteNullableBool(Utf8JsonWriter w, string name, bool? value)
    {
        if (value.HasValue) w.WriteBoolean(name, value.Value);
        else w.WriteNull(name);
    }

    private static void WriteNullableString(Utf8JsonWriter w, string name, string? value)
    {
        if (value != null) w.WriteString(name, value);
        else w.WriteNull(name);
    }
}
