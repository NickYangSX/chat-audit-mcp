import java.io.IOException;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.DateTimeException;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Cross-language Data Receiving Integrity evaluator - Java 21, JDK standard library only.
 *
 * Wire v0.2 implementation of SPEC.md (adds IntegrityAssessment.deficiencies):
 *   stdin : {"task":"assess","cases":[GateCase...]} or {"task":"adapter","cases":[AdapterCase...]}
 *   stdout: {"language":"java","results":[...],"notes":[...]}
 *
 * All identifiers / strings in this source are pure ASCII.
 */
public final class Main {

    private static final List<String> NOTES = List.of(
            "O1 basis_refs format: when scope is proven => [\"file:<basename>\", \"slots:<firstExpectedSlotUTC>..<lastExpectedSlotUTC>\", "
                    + "\"heartbeat:<firstHeartbeatUTC>..<lastHeartbeatUTC>\", \"record_errors:0\"] (\"slots:none\" when the window contains no expected slot). "
                    + "When not proven => [\"file:<basename>\", diagnostic refs] where diagnostics are "
                    + "\"heartbeat_coverage_miss:<hbFirst>..<hbLast>\" / \"heartbeat_coverage_miss:none\", "
                    + "\"gap:<firstMissingSlotUTC>..<lastMissingSlotUTC>\" (consecutive missing slots compressed), "
                    + "\"duplicate:<slotUTC>\", \"corrupt_line:line<N>\", \"record_errors:<n>\", "
                    + "\"slots:undeterminable\" (no first heartbeat or no frame_period) or \"source_scan_incomplete:source_exhausted=false\".",
            "O2 timestamp-less corrupt lines: a corrupt line without a parseable UTC timestamp is attributed to the nearest preceding "
                    + "timestamped record (heartbeat, frame, or corrupt line that itself carries a valid timestamp); if no timestamped record precedes it, "
                    + "to the nearest following timestamped record; if the whole file contains no timestamped record, it is conservatively counted inside the request window.",
            "O3 heartbeat coverage interval is the closed interval [firstHeartbeat, lastHeartbeat]; request window [start, end) is considered covered "
                    + "iff start >= firstHeartbeat and end <= lastHeartbeat. Endpoint touching (start == firstHeartbeat or end == lastHeartbeat) counts as covered.",
            "O4 duplicate frames: two or more valid frames on the same slot are valid frames, so they are NOT counted in record_errors; "
                    + "they make scope_coverage_proven=false because every expected slot must hold exactly one valid frame.",
            "O5 encoding/newlines: CSV read as UTF-8 with a leading BOM stripped; lines split on CRLF / LF / CR; each line and each comma field is trimmed; "
                    + "empty lines are ignored; lines starting with '#' are metadata comments (anywhere in the file) and never data or corrupt lines; the header 'kind,utc,payload' (case-insensitive) is skipped.",
            "O6 scope_coverage_proven: true iff source_exhausted==true && record_errors==0 && window inside heartbeat coverage && every expected slot has exactly one valid frame. "
                    + "false on an observed deficiency (missing slot, duplicate slot, corrupt payload or corrupt line inside the window, window outside heartbeat coverage). "
                    + "null when undeterminable (no heartbeat / no frame_period / more than 1,000,000 expected slots) or when the window shows no deficiency but source_exhausted!=true "
                    + "(e.g. # CAPTURE_ERROR).",
            "O7 record_errors = number of frame records inside [start,end) whose payload is not a finite decimal number "
                    + "(these are counted whether or not the timestamp falls on the slot grid) + number of corrupt lines (wrong field count, unknown kind, unparseable/missing timestamp, bad payload on a non-frame line) "
                    + "attributed to a time inside [start,end). Frames outside the window never contribute.",
            "O8 slot grid: origin = first heartbeat in file order; slot k = origin + k*frame_period for integers k>=0; frame_period taken from the '# capture frame_period=<n>s' metadata line "
                    + "(decimal seconds allowed); expected slots = grid points inside [start,end). Valid frames whose timestamp is off the grid fill no slot and are not errors. "
                    + "Payload valid := matches [+-]?(digits[.digits]|.digits)[eE[+-]digits] and parses to a finite double; empty payload, NaN, Infinity, hex and suffix forms are invalid.",
            "O9 declared_start / declared_end = requested window start / end (normalized UTC ISO instant); observed_first / observed_last = min / max timestamp of frame records with a parseable timestamp inside [start,end) "
                    + "(payload validity does not matter, they are descriptive only); null when no frame record lies in the window.",
            "O10 cap: cap_has_more=true and results_exhausted=false iff cap_limit != null and the number of valid frames inside [start,end) > cap_limit (all valid in-window frames counted, on or off grid, including duplicates); "
                    + "otherwise cap_has_more=false and results_exhausted=true.",
            "O11 missing/unreadable file: source_exhausted=false, record_errors=null (unknown, never downgraded to 0), scope_coverage_proven=null, results_exhausted=false, cap_has_more=null, basis_refs=[], "
                    + "declared_start/declared_end from the request, observed_first/observed_last=null, terminal_status=\"failed\" (unless the case supplied \"denied\").",
            "O12 timestamp validation: strict RFC 3339 UTC 'YYYY-MM-DDTHH:MM:SS[.1-9 fractional digits](Z|+00:00|-00:00)' with a real calendar date; non-zero offsets, space separator and lowercase t/z are rejected. "
                    + "The four descriptive time fields must be present (string or null); a missing field is rejected by the construction guard.",
            "O13 construction guard runs before terminal-status priority; invalid terminal_status (anything other than null, \"failed\", \"denied\") is rejected as {id, error}. "
                    + "The five gate fields must all be present and typed bool|null (record_errors: non-negative integer literal or null; JSON 1.0, true/false, \"0\", -1 are rejected). basis_refs must be an array of strings. "
                    + "Error messages are free-form English descriptions, no fixed code list is defined by the spec.",
            "O14 adapter terminal_status from the case (e.g. \"denied\") only drives the assessment via kernel terminal priority; the bundle still reports source facts read from the CSV. "
                    + "For a readable CSV with # CAPTURE_ERROR the source_exhausted gate is false and the assessment category is source_scan_incomplete.");

    public static void main(String[] args) throws IOException {
        byte[] raw = System.in.readAllBytes();
        String text = new String(raw, StandardCharsets.UTF_8);
        if (!text.isEmpty() && text.charAt(0) == '\uFEFF') {
            text = text.substring(1);
        }

        Map<String, Object> output = new LinkedHashMap<>();
        output.put("language", "java");
        List<Object> results = new ArrayList<>();
        output.put("results", results);
        output.put("notes", NOTES);

        try {
            Object parsed = JsonParser.parse(text);
            if (!(parsed instanceof Map)) {
                throw new IllegalArgumentException("top-level JSON value must be an object");
            }
            @SuppressWarnings("unchecked")
            Map<String, Object> root = (Map<String, Object>) parsed;
            Object task = root.get("task");
            Object casesObj = root.get("cases");
            if (!(casesObj instanceof List)) {
                throw new IllegalArgumentException("cases must be an array");
            }
            List<?> cases = (List<?>) casesObj;
            if ("assess".equals(task)) {
                for (Object c : cases) {
                    results.add(runAssessCase(c));
                }
            } else if ("adapter".equals(task)) {
                for (Object c : cases) {
                    results.add(runAdapterCase(c));
                }
            } else {
                output.put("error", "unsupported task: " + String.valueOf(task));
            }
        } catch (RuntimeException e) {
            output.put("error", "failed to process input: " + e.getMessage());
        }

        StringBuilder sb = new StringBuilder();
        JsonWriter.writeValue(sb, output);
        byte[] out = sb.toString().getBytes(StandardCharsets.UTF_8);
        System.out.write(out);
        System.out.flush();
    }

    // ------------------------------------------------------------------
    // assess task
    // ------------------------------------------------------------------

    private static Map<String, Object> runAssessCase(Object rawCase) {
        Map<String, Object> out = new LinkedHashMap<>();
        if (!(rawCase instanceof Map)) {
            out.put("id", "");
            out.put("error", "case must be an object");
            return out;
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> c = (Map<String, Object>) rawCase;
        out.put("id", idOf(c));
        try {
            Object b = c.get("bundle");
            if (!(b instanceof Map)) {
                throw new GuardError("bundle must be an object");
            }
            @SuppressWarnings("unchecked")
            Map<String, Object> bundle = (Map<String, Object>) b;
            validateBundle(bundle);
            String terminal = null;
            Object term = c.get("terminal_status");
            if (term != null) {
                if (term instanceof String && ("failed".equals(term) || "denied".equals(term))) {
                    terminal = (String) term;
                } else {
                    throw new GuardError("terminal_status must be null, \"failed\" or \"denied\"");
                }
            }
            out.put("assessment", Kernel.assess(bundle, terminal));
        } catch (GuardError e) {
            out.put("error", e.getMessage());
        }
        return out;
    }

    private static String idOf(Map<String, Object> c) {
        Object id = c.get("id");
        if (id instanceof String) {
            return (String) id;
        }
        return id == null ? "" : String.valueOf(id);
    }

    private static void validateBundle(Map<String, Object> b) {
        checkNullableBool(b, "source_exhausted");
        checkRecordErrors(b);
        checkNullableBool(b, "scope_coverage_proven");
        checkNullableBool(b, "results_exhausted");
        checkNullableBool(b, "cap_has_more");

        if (!b.containsKey("basis_refs")) {
            throw new GuardError("missing required field: basis_refs");
        }
        Object br = b.get("basis_refs");
        if (!(br instanceof List)) {
            throw new GuardError("basis_refs must be an array of strings");
        }
        List<?> refs = (List<?>) br;
        for (Object o : refs) {
            if (!(o instanceof String)) {
                throw new GuardError("basis_refs must be an array of strings");
            }
        }
        if (Boolean.TRUE.equals(b.get("scope_coverage_proven")) && refs.isEmpty()) {
            throw new GuardError("scope_coverage_proven is true but basis_refs is empty");
        }

        String[] timeFields = {"declared_start", "declared_end", "observed_first", "observed_last"};
        for (String k : timeFields) {
            if (!b.containsKey(k)) {
                throw new GuardError("missing required field: " + k);
            }
            Object v = b.get(k);
            if (v == null) {
                continue;
            }
            if (!(v instanceof String)) {
                throw new GuardError(k + " must be a UTC RFC 3339 string or null");
            }
            try {
                TimeUtil.parseUtc((String) v);
            } catch (IllegalArgumentException e) {
                throw new GuardError(k + " is not a valid UTC RFC 3339 timestamp: " + v);
            }
        }
    }

    private static void checkNullableBool(Map<String, Object> b, String key) {
        if (!b.containsKey(key)) {
            throw new GuardError("missing required field: " + key);
        }
        Object v = b.get(key);
        if (v != null && !(v instanceof Boolean)) {
            throw new GuardError(key + " must be boolean or null");
        }
    }

    private static void checkRecordErrors(Map<String, Object> b) {
        if (!b.containsKey("record_errors")) {
            throw new GuardError("missing required field: record_errors");
        }
        Object v = b.get("record_errors");
        if (v == null) {
            return;
        }
        if (v instanceof Long) {
            if (((Long) v).longValue() < 0L) {
                throw new GuardError("record_errors must be a non-negative integer or null, got " + v);
            }
            return;
        }
        if (v instanceof BigInteger) {
            if (((BigInteger) v).signum() < 0) {
                throw new GuardError("record_errors must be a non-negative integer or null, got " + v);
            }
            return;
        }
        // Boolean, Double, String, List, Map, ... are all rejected. (JSON 1.0 / true / "0" are NOT integers.)
        throw new GuardError("record_errors must be a non-negative integer or null");
    }

    /** Pure decision kernel, SPEC section 3. */
    static final class Kernel {
        static Map<String, Object> assess(Map<String, Object> bundle, String terminal) {
            Map<String, Object> a = new LinkedHashMap<>();
            if ("failed".equals(terminal) || "denied".equals(terminal)) {
                List<Object> terminalDefs = new ArrayList<>();
                terminalDefs.add(terminal);
                a.put("fetch_status", terminal);
                a.put("is_truncated", Boolean.FALSE);
                a.put("complete_for_requested_scope", Boolean.FALSE);
                a.put("completeness_category", terminal);
                a.put("completeness_basis", terminal);
                a.put("deficiencies", terminalDefs);
                return a;
            }

            Object re = bundle.get("record_errors");
            boolean recordErrorsZero = (re instanceof Long && ((Long) re).longValue() == 0L)
                    || (re instanceof BigInteger && ((BigInteger) re).signum() == 0);
            Object sourceExhausted = bundle.get("source_exhausted");
            Object scopeProven = bundle.get("scope_coverage_proven");
            Object cap = bundle.get("cap_has_more");
            Object resultsExhausted = bundle.get("results_exhausted");

            // Wire v0.2: deficiencies lists every unmet gate in the fixed gate order
            // (different from the category priority), SPEC section 3.3.
            List<Object> deficiencies = new ArrayList<>();
            if (!Boolean.TRUE.equals(sourceExhausted)) {
                deficiencies.add("source_scan_incomplete");
            }
            if (!recordErrorsZero) {
                deficiencies.add("record_errors");
            }
            if (!Boolean.TRUE.equals(scopeProven)) {
                deficiencies.add("scope_coverage_unproven");
            }
            if (!Boolean.TRUE.equals(resultsExhausted)) {
                deficiencies.add("result_page_not_exhausted");
            }
            if (cap == null) {
                deficiencies.add("result_limit_unknown");
            } else if (Boolean.TRUE.equals(cap)) {
                deficiencies.add("result_limit_reached");
            }

            String category;
            String basis;
            if (!recordErrorsZero) {
                // covers null and > 0
                category = "record_errors";
                basis = "record_errors";
            } else if (!Boolean.TRUE.equals(sourceExhausted)) {
                // covers false and null
                category = "source_scan_incomplete";
                basis = "source_scan_incomplete";
            } else if (!Boolean.TRUE.equals(scopeProven)) {
                // covers false and null
                category = "scope_coverage_unproven";
                basis = "scope_coverage_unproven";
            } else if (!Boolean.FALSE.equals(cap)) {
                // covers true and null (polarity inverted gate)
                category = "result_limit_reached";
                basis = Boolean.TRUE.equals(cap) ? "result_limit_reached" : "result_limit_unknown";
            } else if (!Boolean.TRUE.equals(resultsExhausted)) {
                // covers false and null
                category = "result_page_not_exhausted";
                basis = "result_page_not_exhausted";
            } else {
                a.put("fetch_status", "complete");
                a.put("is_truncated", Boolean.FALSE);
                a.put("complete_for_requested_scope", Boolean.TRUE);
                a.put("completeness_category", "complete");
                a.put("completeness_basis", "complete");
                a.put("deficiencies", deficiencies);
                return a;
            }

            a.put("fetch_status", "partial");
            a.put("is_truncated", Boolean.TRUE);
            a.put("complete_for_requested_scope", Boolean.FALSE);
            a.put("completeness_category", category);
            a.put("completeness_basis", basis);
            a.put("deficiencies", deficiencies);
            return a;
        }
    }

    // ------------------------------------------------------------------
    // adapter task
    // ------------------------------------------------------------------

    private static final Pattern PERIOD_PATTERN = Pattern.compile(
            "^#\\s*capture\\s+frame_period\\s*=\\s*([0-9]+(?:\\.[0-9]+)?)\\s*s\\s*$", Pattern.CASE_INSENSITIVE);
    private static final Pattern NUMBER_PATTERN = Pattern.compile(
            "[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+-]?\\d+)?");
    private static final long MAX_EXPECTED_SLOTS = 1_000_000L;

    private static final class FrameRec {
        final Instant ts;
        final boolean valid;

        FrameRec(Instant ts, boolean valid) {
            this.ts = ts;
            this.valid = valid;
        }
    }

    private static final class CorruptRec {
        int lineNo;
        Instant explicitTs; // valid timestamp found on this line, if any
        Instant precedingTs; // nearest preceding timestamped record, if any
        Instant nextTs; // nearest following timestamped record, used only when nothing precedes

        Instant resolved() {
            if (explicitTs != null) {
                return explicitTs;
            }
            if (precedingTs != null) {
                return precedingTs;
            }
            return nextTs;
        }
    }

    private static Map<String, Object> runAdapterCase(Object rawCase) {
        Map<String, Object> out = new LinkedHashMap<>();
        if (!(rawCase instanceof Map)) {
            out.put("id", "");
            out.put("error", "case must be an object");
            return out;
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> c = (Map<String, Object>) rawCase;
        out.put("id", idOf(c));

        String terminal = null;
        Object termObj = c.get("terminal_status");
        if (termObj != null) {
            if (termObj instanceof String && ("failed".equals(termObj) || "denied".equals(termObj))) {
                terminal = (String) termObj;
            } else {
                out.put("error", "terminal_status must be null, \"failed\" or \"denied\"");
                return out;
            }
        }

        String csvPath = c.get("csv_path") instanceof String ? (String) c.get("csv_path") : null;
        Instant start = null;
        Instant end = null;
        boolean windowOk = false;
        try {
            if (c.get("start") instanceof String && c.get("end") instanceof String) {
                start = TimeUtil.parseUtc((String) c.get("start"));
                end = TimeUtil.parseUtc((String) c.get("end"));
                windowOk = !end.isBefore(start);
            }
        } catch (IllegalArgumentException e) {
            windowOk = false;
        }
        if (csvPath == null || !windowOk) {
            return failureResult(out, start, end, terminal != null ? terminal : "failed");
        }

        Long capLimit = null;
        Object cap = c.get("cap_limit");
        if (cap instanceof Long && ((Long) cap).longValue() >= 0L) {
            capLimit = (Long) cap;
        } else if (cap instanceof BigInteger && ((BigInteger) cap).signum() >= 0
                && ((BigInteger) cap).bitLength() < 63) {
            capLimit = ((BigInteger) cap).longValue();
        }

        byte[] data;
        try {
            data = Files.readAllBytes(Paths.get(csvPath));
        } catch (Exception e) {
            return failureResult(out, start, end, terminal != null ? terminal : "failed");
        }

        // ---- parse CSV ----
        String text = new String(data, StandardCharsets.UTF_8);
        if (!text.isEmpty() && text.charAt(0) == '\uFEFF') {
            text = text.substring(1);
        }
        String[] lines = text.split("\r\n|\n|\r", -1);

        boolean captureError = false;
        BigDecimal periodSeconds = null;
        List<Instant> heartbeats = new ArrayList<>();
        List<FrameRec> frames = new ArrayList<>();
        List<CorruptRec> corrupts = new ArrayList<>();
        List<Integer> tsLineNos = new ArrayList<>();
        List<Instant> tsValues = new ArrayList<>();
        Instant lastTs = null;

        for (int idx = 0; idx < lines.length; idx++) {
            int lineNo = idx + 1;
            String t = lines[idx].trim();
            if (t.isEmpty()) {
                continue;
            }
            if (t.startsWith("#")) {
                if (t.toUpperCase(Locale.ROOT).contains("CAPTURE_ERROR")) {
                    captureError = true;
                }
                Matcher pm = PERIOD_PATTERN.matcher(t);
                if (pm.matches()) {
                    try {
                        BigDecimal p = new BigDecimal(pm.group(1));
                        if (p.signum() > 0) {
                            periodSeconds = p;
                        }
                    } catch (NumberFormatException ignore) {
                        // keep previous value
                    }
                }
                continue;
            }
            if (t.equalsIgnoreCase("kind,utc,payload")) {
                continue;
            }
            String[] f = t.split(",", -1);
            for (int k = 0; k < f.length; k++) {
                f[k] = f[k].trim();
            }
            String kind = f.length > 0 ? f[0] : "";
            Instant ts = null;
            if (f.length >= 2) {
                try {
                    ts = TimeUtil.parseUtc(f[1]);
                } catch (IllegalArgumentException e) {
                    ts = null;
                }
            }
            if (f.length == 3 && ts != null && "heartbeat".equals(kind)) {
                heartbeats.add(ts);
                lastTs = ts;
                tsLineNos.add(lineNo);
                tsValues.add(ts);
            } else if (f.length == 3 && ts != null && "frame".equals(kind)) {
                frames.add(new FrameRec(ts, validPayload(f[2])));
                lastTs = ts;
                tsLineNos.add(lineNo);
                tsValues.add(ts);
            } else {
                CorruptRec cr = new CorruptRec();
                cr.lineNo = lineNo;
                if (ts != null) {
                    cr.explicitTs = ts;
                    lastTs = ts;
                    tsLineNos.add(lineNo);
                    tsValues.add(ts);
                } else {
                    cr.precedingTs = lastTs;
                }
                corrupts.add(cr);
            }
        }
        // for corrupt lines with neither own ts nor a preceding timestamped record, look forward
        for (CorruptRec cr : corrupts) {
            if (cr.explicitTs == null && cr.precedingTs == null) {
                for (int k = 0; k < tsLineNos.size(); k++) {
                    if (tsLineNos.get(k) > cr.lineNo) {
                        cr.nextTs = tsValues.get(k);
                        break;
                    }
                }
            }
        }

        long startNs = toNanos(start);
        long endNs = toNanos(end);
        Long periodNs = null;
        if (periodSeconds != null) {
            try {
                long p = periodSeconds.movePointRight(9).longValueExact();
                if (p > 0L) {
                    periodNs = p;
                }
            } catch (ArithmeticException e) {
                periodNs = null;
            }
        }

        Instant origin = heartbeats.isEmpty() ? null : heartbeats.get(0);
        Instant hbMin = null;
        Instant hbMax = null;
        for (Instant h : heartbeats) {
            if (hbMin == null || h.isBefore(hbMin)) {
                hbMin = h;
            }
            if (hbMax == null || h.isAfter(hbMax)) {
                hbMax = h;
            }
        }

        // ---- expected slots ----
        List<Long> expected = new ArrayList<>();
        boolean slotsDeterminable = false;
        long firstIdx = 0L;
        long lastIdx = -1L;
        Long originNs = origin == null ? null : Long.valueOf(toNanos(origin));
        if (originNs != null && periodNs != null) {
            long oNs = originNs.longValue();
            long p = periodNs.longValue();
            if (startNs <= oNs) {
                firstIdx = 0L;
            } else {
                long diff = startNs - oNs;
                firstIdx = diff / p + (diff % p == 0L ? 0L : 1L);
            }
            if (endNs > oNs) {
                lastIdx = (endNs - 1L - oNs) / p;
            } else {
                lastIdx = -1L;
            }
            if (lastIdx < firstIdx) {
                slotsDeterminable = true; // window contains no grid point
            } else {
                long count = lastIdx - firstIdx + 1L;
                if (count > MAX_EXPECTED_SLOTS) {
                    slotsDeterminable = false;
                } else {
                    slotsDeterminable = true;
                    for (long k = firstIdx; k <= lastIdx; k++) {
                        expected.add(Long.valueOf(k));
                    }
                }
            }
        }

        // ---- scan frames ----
        Map<Long, Integer> slotCounts = new HashMap<>();
        long validInWindow = 0L;
        long invalidInWindow = 0L;
        Instant obsFirst = null;
        Instant obsLast = null;
        for (FrameRec fr : frames) {
            if (!inWindow(fr.ts, start, end)) {
                continue;
            }
            if (obsFirst == null || fr.ts.isBefore(obsFirst)) {
                obsFirst = fr.ts;
            }
            if (obsLast == null || fr.ts.isAfter(obsLast)) {
                obsLast = fr.ts;
            }
            if (fr.valid) {
                validInWindow++;
                if (originNs != null && periodNs != null) {
                    long p = periodNs.longValue();
                    long delta = toNanos(fr.ts) - originNs.longValue();
                    if (delta >= 0L && delta % p == 0L) {
                        Long slot = Long.valueOf(delta / p);
                        Integer prev = slotCounts.get(slot);
                        slotCounts.put(slot, Integer.valueOf(prev == null ? 1 : prev.intValue() + 1));
                    }
                }
            } else {
                invalidInWindow++;
            }
        }

        // ---- corrupt lines ----
        long corruptInWindow = 0L;
        List<String> corruptRefs = new ArrayList<>();
        for (CorruptRec cr : corrupts) {
            Instant attr = cr.resolved();
            if (attr == null) {
                // no timestamped record anywhere in the file: conservatively count it
                corruptInWindow++;
                corruptRefs.add("corrupt_line:line" + cr.lineNo);
            } else if (inWindow(attr, start, end)) {
                corruptInWindow++;
                corruptRefs.add("corrupt_line:line" + cr.lineNo);
            }
        }

        long recordErrors = invalidInWindow + corruptInWindow;

        List<Long> missing = new ArrayList<>();
        List<Long> dups = new ArrayList<>();
        if (slotsDeterminable) {
            for (Long slot : expected) {
                Integer cnt = slotCounts.get(slot);
                int count = cnt == null ? 0 : cnt.intValue();
                if (count == 0) {
                    missing.add(slot);
                } else if (count > 1) {
                    dups.add(slot);
                }
            }
        }
        boolean allExactlyOnce = missing.isEmpty() && dups.isEmpty();
        boolean hbCovered = hbMin != null && hbMax != null
                && toNanos(hbMin) <= startNs && toNanos(hbMax) >= endNs;
        boolean sourceExhausted = !captureError;

        String fileRef = "file:" + basename(csvPath);
        List<Object> refs = new ArrayList<>();
        Boolean scope;
        if (!slotsDeterminable) {
            scope = null;
            refs.add(fileRef);
            refs.add("slots:undeterminable");
        } else if (sourceExhausted && recordErrors == 0L && hbCovered && allExactlyOnce) {
            scope = Boolean.TRUE;
            refs.add(fileRef);
            if (expected.isEmpty()) {
                refs.add("slots:none");
            } else {
                refs.add("slots:" + iso(slotInstant(expected.get(0).longValue(), originNs.longValue(), periodNs.longValue()))
                        + ".." + iso(slotInstant(expected.get(expected.size() - 1).longValue(), originNs.longValue(), periodNs.longValue())));
            }
            refs.add("heartbeat:" + iso(hbMin) + ".." + iso(hbMax));
            refs.add("record_errors:0");
        } else {
            boolean deficiency = !hbCovered || invalidInWindow > 0L || corruptInWindow > 0L
                    || !missing.isEmpty() || !dups.isEmpty();
            refs.add(fileRef);
            if (deficiency) {
                scope = Boolean.FALSE;
                if (!hbCovered) {
                    refs.add(hbMin == null || hbMax == null
                            ? "heartbeat_coverage_miss:none"
                            : "heartbeat_coverage_miss:" + iso(hbMin) + ".." + iso(hbMax));
                }
                int k = 0;
                while (k < missing.size()) {
                    int j = k;
                    while (j + 1 < missing.size()
                            && missing.get(j + 1).longValue() == missing.get(j).longValue() + 1L) {
                        j++;
                    }
                    refs.add("gap:" + iso(slotInstant(missing.get(k).longValue(), originNs.longValue(), periodNs.longValue()))
                            + ".." + iso(slotInstant(missing.get(j).longValue(), originNs.longValue(), periodNs.longValue())));
                    k = j + 1;
                }
                for (Long d : dups) {
                    refs.add("duplicate:" + iso(slotInstant(d.longValue(), originNs.longValue(), periodNs.longValue())));
                }
                refs.addAll(corruptRefs);
                if (recordErrors > 0L) {
                    refs.add("record_errors:" + recordErrors);
                }
            } else {
                // no in-window deficiency, but source scan is not exhausted -> cannot prove
                scope = null;
                refs.add("source_scan_incomplete:source_exhausted=false");
            }
        }

        boolean truncated = capLimit != null && validInWindow > capLimit.longValue();

        Map<String, Object> bundle = new LinkedHashMap<>();
        bundle.put("source_exhausted", Boolean.valueOf(sourceExhausted));
        bundle.put("record_errors", Long.valueOf(recordErrors));
        bundle.put("scope_coverage_proven", scope);
        bundle.put("results_exhausted", Boolean.valueOf(!truncated));
        bundle.put("cap_has_more", Boolean.valueOf(truncated));
        bundle.put("basis_refs", refs);
        bundle.put("declared_start", iso(start));
        bundle.put("declared_end", iso(end));
        bundle.put("observed_first", obsFirst == null ? null : iso(obsFirst));
        bundle.put("observed_last", obsLast == null ? null : iso(obsLast));

        out.put("bundle", bundle);
        out.put("assessment", Kernel.assess(bundle, terminal));
        return out;
    }

    private static Map<String, Object> failureResult(Map<String, Object> out, Instant start, Instant end, String terminal) {
        Map<String, Object> bundle = new LinkedHashMap<>();
        bundle.put("source_exhausted", Boolean.FALSE);
        bundle.put("record_errors", null);
        bundle.put("scope_coverage_proven", null);
        bundle.put("results_exhausted", Boolean.FALSE);
        bundle.put("cap_has_more", null);
        bundle.put("basis_refs", new ArrayList<Object>());
        bundle.put("declared_start", start == null ? null : iso(start));
        bundle.put("declared_end", end == null ? null : iso(end));
        bundle.put("observed_first", null);
        bundle.put("observed_last", null);
        out.put("bundle", bundle);
        out.put("assessment", Kernel.assess(bundle, terminal));
        return out;
    }

    private static boolean validPayload(String payload) {
        String s = payload == null ? "" : payload.trim();
        if (s.isEmpty() || !NUMBER_PATTERN.matcher(s).matches()) {
            return false;
        }
        try {
            double d = Double.parseDouble(s);
            return Double.isFinite(d);
        } catch (NumberFormatException e) {
            return false;
        }
    }

    private static boolean inWindow(Instant ts, Instant start, Instant end) {
        return !ts.isBefore(start) && ts.isBefore(end);
    }

    private static long toNanos(Instant t) {
        return t.getEpochSecond() * 1_000_000_000L + t.getNano();
    }

    private static Instant slotInstant(long idx, long originNs, long periodNs) {
        return Instant.ofEpochSecond(0L, originNs + idx * periodNs);
    }

    private static String iso(Instant t) {
        return DateTimeFormatter.ISO_INSTANT.format(t);
    }

    private static String basename(String p) {
        int a = p.lastIndexOf('/');
        int b = p.lastIndexOf('\\');
        int cut = Math.max(a, b);
        return cut >= 0 ? p.substring(cut + 1) : p;
    }

    // ------------------------------------------------------------------
    // guard error
    // ------------------------------------------------------------------

    private static final class GuardError extends RuntimeException {
        private static final long serialVersionUID = 1L;

        GuardError(String message) {
            super(message);
        }
    }

    // ------------------------------------------------------------------
    // time
    // ------------------------------------------------------------------

    static final class TimeUtil {
        private static final Pattern UTC = Pattern.compile(
                "(\\d{4})-(\\d{2})-(\\d{2})T(\\d{2}):(\\d{2}):(\\d{2})(?:\\.(\\d{1,9}))?(Z|\\+00:00|-00:00)");

        static Instant parseUtc(String s) {
            if (s == null) {
                throw new IllegalArgumentException("timestamp is null");
            }
            Matcher m = UTC.matcher(s);
            if (!m.matches()) {
                throw new IllegalArgumentException("not a UTC RFC 3339 timestamp: " + s);
            }
            int year = Integer.parseInt(m.group(1));
            int month = Integer.parseInt(m.group(2));
            int day = Integer.parseInt(m.group(3));
            int hour = Integer.parseInt(m.group(4));
            int minute = Integer.parseInt(m.group(5));
            int second = Integer.parseInt(m.group(6));
            int nano = 0;
            String frac = m.group(7);
            if (frac != null) {
                StringBuilder sb = new StringBuilder(frac);
                while (sb.length() < 9) {
                    sb.append('0');
                }
                nano = Integer.parseInt(sb.toString());
            }
            try {
                LocalDateTime ldt = LocalDateTime.of(year, month, day, hour, minute, second, nano);
                return ldt.toInstant(ZoneOffset.UTC);
            } catch (DateTimeException e) {
                throw new IllegalArgumentException("invalid calendar date/time: " + s);
            }
        }
    }

    // ------------------------------------------------------------------
    // minimal strict JSON parser
    // ------------------------------------------------------------------

    static final class JsonParser {
        private final String s;
        private final int n;
        private int i;

        private JsonParser(String s) {
            this.s = s;
            this.n = s.length();
            this.i = 0;
        }

        static Object parse(String s) {
            JsonParser p = new JsonParser(s);
            p.ws();
            if (p.i >= p.n) {
                throw p.err("empty input");
            }
            Object v = p.value();
            p.ws();
            if (p.i != p.n) {
                throw p.err("trailing characters after JSON value");
            }
            return v;
        }

        private IllegalArgumentException err(String msg) {
            return new IllegalArgumentException("JSON parse error at offset " + i + ": " + msg);
        }

        private void ws() {
            while (i < n) {
                char c = s.charAt(i);
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                    i++;
                } else {
                    break;
                }
            }
        }

        private Object value() {
            if (i >= n) {
                throw err("unexpected end of input");
            }
            char c = s.charAt(i);
            switch (c) {
                case '{':
                    return object();
                case '[':
                    return array();
                case '"':
                    return string();
                case 't':
                    expect("true");
                    return Boolean.TRUE;
                case 'f':
                    expect("false");
                    return Boolean.FALSE;
                case 'n':
                    expect("null");
                    return null;
                default:
                    if (c == '-' || (c >= '0' && c <= '9')) {
                        return number();
                    }
                    throw err("unexpected character '" + c + "'");
            }
        }

        private void expect(String lit) {
            if (!s.startsWith(lit, i)) {
                throw err("expected " + lit);
            }
            i += lit.length();
        }

        private Map<String, Object> object() {
            i++; // {
            Map<String, Object> m = new LinkedHashMap<>();
            ws();
            if (i < n && s.charAt(i) == '}') {
                i++;
                return m;
            }
            while (true) {
                ws();
                if (i >= n || s.charAt(i) != '"') {
                    throw err("expected string object key");
                }
                String key = string();
                ws();
                if (i >= n || s.charAt(i) != ':') {
                    throw err("expected ':' after object key");
                }
                i++;
                ws();
                Object v = value();
                m.put(key, v);
                ws();
                if (i >= n) {
                    throw err("unterminated object");
                }
                char c = s.charAt(i);
                if (c == ',') {
                    i++;
                    continue;
                }
                if (c == '}') {
                    i++;
                    return m;
                }
                throw err("expected ',' or '}' in object");
            }
        }

        private List<Object> array() {
            i++; // [
            List<Object> list = new ArrayList<>();
            ws();
            if (i < n && s.charAt(i) == ']') {
                i++;
                return list;
            }
            while (true) {
                ws();
                Object v = value();
                list.add(v);
                ws();
                if (i >= n) {
                    throw err("unterminated array");
                }
                char c = s.charAt(i);
                if (c == ',') {
                    i++;
                    continue;
                }
                if (c == ']') {
                    i++;
                    return list;
                }
                throw err("expected ',' or ']' in array");
            }
        }

        private String string() {
            i++; // opening quote
            StringBuilder b = new StringBuilder();
            while (true) {
                if (i >= n) {
                    throw err("unterminated string");
                }
                char c = s.charAt(i++);
                if (c == '"') {
                    return b.toString();
                }
                if (c == '\\') {
                    if (i >= n) {
                        throw err("unterminated escape");
                    }
                    char e = s.charAt(i++);
                    switch (e) {
                        case '"':
                            b.append('"');
                            break;
                        case '\\':
                            b.append('\\');
                            break;
                        case '/':
                            b.append('/');
                            break;
                        case 'b':
                            b.append('\b');
                            break;
                        case 'f':
                            b.append('\f');
                            break;
                        case 'n':
                            b.append('\n');
                            break;
                        case 'r':
                            b.append('\r');
                            break;
                        case 't':
                            b.append('\t');
                            break;
                        case 'u': {
                            if (i + 4 > n) {
                                throw err("truncated \\u escape");
                            }
                            int cp = 0;
                            for (int k = 0; k < 4; k++) {
                                int d = Character.digit(s.charAt(i + k), 16);
                                if (d < 0) {
                                    throw err("invalid hex digit in \\u escape");
                                }
                                cp = (cp << 4) | d;
                            }
                            i += 4;
                            b.append((char) cp);
                            break;
                        }
                        default:
                            throw err("invalid escape \\" + e);
                    }
                } else if (c < 0x20) {
                    throw err("raw control character in string");
                } else {
                    b.append(c);
                }
            }
        }

        private Object number() {
            int st = i;
            if (s.charAt(i) == '-') {
                i++;
            }
            if (i >= n) {
                throw err("invalid number");
            }
            char c = s.charAt(i);
            if (c == '0') {
                i++;
                if (i < n && isDigit(s.charAt(i))) {
                    throw err("leading zero in number");
                }
            } else if (isDigit(c)) {
                while (i < n && isDigit(s.charAt(i))) {
                    i++;
                }
            } else {
                throw err("invalid number");
            }
            boolean isFloat = false;
            if (i < n && s.charAt(i) == '.') {
                isFloat = true;
                i++;
                int d = i;
                while (i < n && isDigit(s.charAt(i))) {
                    i++;
                }
                if (i == d) {
                    throw err("missing digits after decimal point");
                }
            }
            if (i < n && (s.charAt(i) == 'e' || s.charAt(i) == 'E')) {
                isFloat = true;
                i++;
                if (i < n && (s.charAt(i) == '+' || s.charAt(i) == '-')) {
                    i++;
                }
                int d = i;
                while (i < n && isDigit(s.charAt(i))) {
                    i++;
                }
                if (i == d) {
                    throw err("missing digits in exponent");
                }
            }
            String t = s.substring(st, i);
            if (!isFloat) {
                try {
                    return Long.valueOf(Long.parseLong(t));
                } catch (NumberFormatException e) {
                    return new BigInteger(t);
                }
            }
            double d = Double.parseDouble(t);
            if (!Double.isFinite(d)) {
                throw err("number out of range: " + t);
            }
            return Double.valueOf(d);
        }

        private static boolean isDigit(char c) {
            return c >= '0' && c <= '9';
        }
    }

    // ------------------------------------------------------------------
    // JSON writer
    // ------------------------------------------------------------------

    static final class JsonWriter {
        static void writeValue(StringBuilder b, Object v) {
            if (v == null) {
                b.append("null");
            } else if (v instanceof String) {
                writeString(b, (String) v);
            } else if (v instanceof Boolean) {
                b.append(((Boolean) v).booleanValue() ? "true" : "false");
            } else if (v instanceof Long || v instanceof Integer || v instanceof BigInteger) {
                b.append(v.toString());
            } else if (v instanceof Double) {
                double d = ((Double) v).doubleValue();
                if (Double.isNaN(d) || Double.isInfinite(d)) {
                    b.append("null");
                } else {
                    b.append(Double.toString(d));
                }
            } else if (v instanceof Map) {
                b.append('{');
                boolean first = true;
                for (Map.Entry<?, ?> e : ((Map<?, ?>) v).entrySet()) {
                    if (!first) {
                        b.append(',');
                    }
                    first = false;
                    writeString(b, String.valueOf(e.getKey()));
                    b.append(':');
                    writeValue(b, e.getValue());
                }
                b.append('}');
            } else if (v instanceof List) {
                b.append('[');
                boolean first = true;
                for (Object o : (List<?>) v) {
                    if (!first) {
                        b.append(',');
                    }
                    first = false;
                    writeValue(b, o);
                }
                b.append(']');
            } else {
                writeString(b, String.valueOf(v));
            }
        }

        private static void writeString(StringBuilder b, String s) {
            b.append('"');
            for (int k = 0; k < s.length(); k++) {
                char c = s.charAt(k);
                switch (c) {
                    case '"':
                        b.append("\\\"");
                        break;
                    case '\\':
                        b.append("\\\\");
                        break;
                    case '\b':
                        b.append("\\b");
                        break;
                    case '\f':
                        b.append("\\f");
                        break;
                    case '\n':
                        b.append("\\n");
                        break;
                    case '\r':
                        b.append("\\r");
                        break;
                    case '\t':
                        b.append("\\t");
                        break;
                    default:
                        if (c < 0x20) {
                            b.append(String.format("\\u%04x", Integer.valueOf(c)));
                        } else {
                            b.append(c);
                        }
                }
            }
            b.append('"');
        }
    }
}
