// Cross-language evidence integrity implementation (Wire v0.2) -- Rust, std only.
//
// Reads one JSON task from stdin, writes one JSON object to stdout:
//   {"language":"rust","results":[...],"notes":[...]}
//
// No external crates: JSON parsing/serialization and UTC RFC 3339 time handling
// are implemented by hand below.

use std::fs;
use std::io::{self, Read, Write};
use std::process;

// ============================================================================
// Minimal JSON DOM + recursive-descent parser (integer vs float literal kept)
// ============================================================================

#[derive(Debug, Clone)]
enum Json {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(m) => m.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
}

fn utf8_width(b: u8) -> usize {
    if b < 0x80 {
        1
    } else if b >> 5 == 0b110 {
        2
    } else if b >> 4 == 0b1110 {
        3
    } else if b >> 3 == 0b11110 {
        4
    } else {
        0
    }
}

struct Parser<'a> {
    b: &'a [u8],
    i: usize,
}

impl<'a> Parser<'a> {
    fn new(s: &'a str) -> Parser<'a> {
        Parser {
            b: s.as_bytes(),
            i: 0,
        }
    }

    fn peek(&self) -> Option<u8> {
        self.b.get(self.i).copied()
    }

    fn ws(&mut self) {
        while let Some(c) = self.peek() {
            if c == b' ' || c == b'\t' || c == b'\n' || c == b'\r' {
                self.i += 1;
            } else {
                break;
            }
        }
    }

    fn parse_document(mut self) -> Result<Json, String> {
        if self.b.len() >= 3 && self.b[0] == 0xEF && self.b[1] == 0xBB && self.b[2] == 0xBF {
            self.i = 3;
        }
        self.ws();
        let v = self.value()?;
        self.ws();
        if self.i != self.b.len() {
            return Err(format!("trailing characters at byte {}", self.i));
        }
        Ok(v)
    }

    fn value(&mut self) -> Result<Json, String> {
        self.ws();
        match self.peek() {
            None => Err("unexpected end of JSON input".to_string()),
            Some(b'n') => {
                self.literal("null")?;
                Ok(Json::Null)
            }
            Some(b't') => {
                self.literal("true")?;
                Ok(Json::Bool(true))
            }
            Some(b'f') => {
                self.literal("false")?;
                Ok(Json::Bool(false))
            }
            Some(b'"') => Ok(Json::Str(self.string()?)),
            Some(b'[') => self.array(),
            Some(b'{') => self.object(),
            Some(c) if c == b'-' || c.is_ascii_digit() => self.number(),
            Some(c) => Err(format!("unexpected byte 0x{:02x} at byte {}", c, self.i)),
        }
    }

    fn literal(&mut self, lit: &str) -> Result<(), String> {
        let l = lit.as_bytes();
        if self.i + l.len() <= self.b.len() && &self.b[self.i..self.i + l.len()] == l {
            self.i += l.len();
            Ok(())
        } else {
            Err(format!("invalid literal at byte {}", self.i))
        }
    }

    fn string(&mut self) -> Result<String, String> {
        // caller guarantees self.b[self.i] == b'"'
        self.i += 1;
        let mut out = String::new();
        loop {
            if self.i >= self.b.len() {
                return Err("unterminated string".to_string());
            }
            let c = self.b[self.i];
            self.i += 1;
            match c {
                b'"' => return Ok(out),
                b'\\' => {
                    if self.i >= self.b.len() {
                        return Err("unterminated escape".to_string());
                    }
                    let e = self.b[self.i];
                    self.i += 1;
                    match e {
                        b'"' => out.push('"'),
                        b'\\' => out.push('\\'),
                        b'/' => out.push('/'),
                        b'b' => out.push('\u{0008}'),
                        b'f' => out.push('\u{000C}'),
                        b'n' => out.push('\n'),
                        b'r' => out.push('\r'),
                        b't' => out.push('\t'),
                        b'u' => {
                            let hi = self.hex4()?;
                            if (0xD800..=0xDBFF).contains(&hi) {
                                if self.i + 1 < self.b.len()
                                    && self.b[self.i] == b'\\'
                                    && self.b[self.i + 1] == b'u'
                                {
                                    self.i += 2;
                                    let lo = self.hex4()?;
                                    if !(0xDC00..=0xDFFF).contains(&lo) {
                                        return Err("invalid low surrogate".to_string());
                                    }
                                    let cp = 0x10000 + ((hi - 0xD800) << 10) + (lo - 0xDC00);
                                    match char::from_u32(cp) {
                                        Some(ch) => out.push(ch),
                                        None => return Err("invalid code point".to_string()),
                                    }
                                } else {
                                    return Err("unpaired high surrogate".to_string());
                                }
                            } else if (0xDC00..=0xDFFF).contains(&hi) {
                                return Err("unpaired low surrogate".to_string());
                            } else {
                                match char::from_u32(hi) {
                                    Some(ch) => out.push(ch),
                                    None => return Err("invalid code point".to_string()),
                                }
                            }
                        }
                        _ => return Err(format!("invalid escape at byte {}", self.i)),
                    }
                }
                c if c < 0x20 => return Err("unescaped control character in string".to_string()),
                c if c < 0x80 => out.push(c as char),
                _ => {
                    let start = self.i - 1;
                    let w = utf8_width(c);
                    if w == 0 || start + w > self.b.len() {
                        return Err("invalid UTF-8 in string".to_string());
                    }
                    match std::str::from_utf8(&self.b[start..start + w]) {
                        Ok(s) => out.push_str(s),
                        Err(_) => return Err("invalid UTF-8 in string".to_string()),
                    }
                    self.i = start + w;
                }
            }
        }
    }

    fn hex4(&mut self) -> Result<u32, String> {
        if self.i + 4 > self.b.len() {
            return Err("truncated \\u escape".to_string());
        }
        let mut v: u32 = 0;
        for k in 0..4 {
            let c = self.b[self.i + k];
            let d = match c {
                b'0'..=b'9' => (c - b'0') as u32,
                b'a'..=b'f' => (c - b'a' + 10) as u32,
                b'A'..=b'F' => (c - b'A' + 10) as u32,
                _ => return Err("invalid hex digit in \\u escape".to_string()),
            };
            v = (v << 4) | d;
        }
        self.i += 4;
        Ok(v)
    }

    fn number(&mut self) -> Result<Json, String> {
        let start = self.i;
        if self.peek() == Some(b'-') {
            self.i += 1;
        }
        match self.peek() {
            Some(b'0') => {
                self.i += 1;
            }
            Some(c) if (b'1'..=b'9').contains(&c) => {
                while matches!(self.peek(), Some(d) if d.is_ascii_digit()) {
                    self.i += 1;
                }
            }
            _ => return Err(format!("invalid number at byte {}", start)),
        }
        let mut is_float = false;
        if self.peek() == Some(b'.') {
            is_float = true;
            self.i += 1;
            let ds = self.i;
            while matches!(self.peek(), Some(d) if d.is_ascii_digit()) {
                self.i += 1;
            }
            if self.i == ds {
                return Err(format!("invalid number at byte {}", start));
            }
        }
        if matches!(self.peek(), Some(b'e') | Some(b'E')) {
            is_float = true;
            self.i += 1;
            if matches!(self.peek(), Some(b'+') | Some(b'-')) {
                self.i += 1;
            }
            let ds = self.i;
            while matches!(self.peek(), Some(d) if d.is_ascii_digit()) {
                self.i += 1;
            }
            if self.i == ds {
                return Err(format!("invalid number at byte {}", start));
            }
        }
        let text = match std::str::from_utf8(&self.b[start..self.i]) {
            Ok(t) => t,
            Err(_) => return Err(format!("invalid number at byte {}", start)),
        };
        if !is_float {
            if let Ok(n) = text.parse::<i64>() {
                return Ok(Json::Int(n));
            }
        }
        match text.parse::<f64>() {
            Ok(f) => Ok(Json::Float(f)),
            Err(_) => Err(format!("invalid number at byte {}", start)),
        }
    }

    fn array(&mut self) -> Result<Json, String> {
        self.i += 1; // '['
        let mut items = Vec::new();
        self.ws();
        if self.peek() == Some(b']') {
            self.i += 1;
            return Ok(Json::Arr(items));
        }
        loop {
            let v = self.value()?;
            items.push(v);
            self.ws();
            match self.peek() {
                Some(b',') => {
                    self.i += 1;
                }
                Some(b']') => {
                    self.i += 1;
                    return Ok(Json::Arr(items));
                }
                _ => return Err(format!("expected ',' or ']' at byte {}", self.i)),
            }
        }
    }

    fn object(&mut self) -> Result<Json, String> {
        self.i += 1; // '{'
        let mut members: Vec<(String, Json)> = Vec::new();
        self.ws();
        if self.peek() == Some(b'}') {
            self.i += 1;
            return Ok(Json::Obj(members));
        }
        loop {
            self.ws();
            if self.peek() != Some(b'"') {
                return Err(format!("expected string key at byte {}", self.i));
            }
            let key = self.string()?;
            self.ws();
            if self.peek() != Some(b':') {
                return Err(format!("expected ':' at byte {}", self.i));
            }
            self.i += 1;
            let v = self.value()?;
            members.push((key, v));
            self.ws();
            match self.peek() {
                Some(b',') => {
                    self.i += 1;
                }
                Some(b'}') => {
                    self.i += 1;
                    return Ok(Json::Obj(members));
                }
                _ => return Err(format!("expected ',' or '}}' at byte {}", self.i)),
            }
        }
    }
}

// ============================================================================
// JSON serialization helpers
// ============================================================================

fn push_json_string(out: &mut String, s: &str) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000C}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
}

fn push_opt_bool(out: &mut String, v: Option<bool>) {
    match v {
        None => out.push_str("null"),
        Some(true) => out.push_str("true"),
        Some(false) => out.push_str("false"),
    }
}

fn push_opt_i64(out: &mut String, v: Option<i64>) {
    match v {
        None => out.push_str("null"),
        Some(n) => out.push_str(&n.to_string()),
    }
}

fn push_opt_str(out: &mut String, v: &Option<String>) {
    match v {
        None => out.push_str("null"),
        Some(s) => push_json_string(out, s),
    }
}

// ============================================================================
// UTC RFC 3339 time handling (calendar validation + epoch seconds)
// ============================================================================

fn is_leap_year(y: i64) -> bool {
    (y % 4 == 0 && y % 100 != 0) || y % 400 == 0
}

fn days_in_month(y: i64, m: i64) -> i64 {
    match m {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if is_leap_year(y) {
                29
            } else {
                28
            }
        }
        _ => 0,
    }
}

// Howard Hinnant's days-from-civil algorithm.
fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = if m > 2 { m - 3 } else { m + 9 };
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (if m <= 2 { y + 1 } else { y }, m, d)
}

fn parse_utc(s: &str) -> Option<i64> {
    let b = s.as_bytes();
    if b.len() < 20 {
        return None;
    }
    // Pattern: YYYY-MM-DD[Tt]HH:MM:SS[.frac](Z|z|+00:00|-00:00)
    let digit = |idx: usize| -> Option<i64> {
        let c = *b.get(idx)?;
        if c.is_ascii_digit() {
            Some((c - b'0') as i64)
        } else {
            None
        }
    };
    let num = |from: usize, len: usize| -> Option<i64> {
        let mut v = 0i64;
        for k in 0..len {
            v = v * 10 + digit(from + k)?;
        }
        Some(v)
    };
    let year = num(0, 4)?;
    if b[4] != b'-' {
        return None;
    }
    let month = num(5, 2)?;
    if b[7] != b'-' {
        return None;
    }
    let day = num(8, 2)?;
    if b[10] != b'T' && b[10] != b't' {
        return None;
    }
    let hour = num(11, 2)?;
    if b[13] != b':' {
        return None;
    }
    let minute = num(14, 2)?;
    if b[16] != b':' {
        return None;
    }
    let second = num(17, 2)?;
    let mut i = 19usize;
    if i < b.len() && b[i] == b'.' {
        i += 1;
        let fs = i;
        while i < b.len() && b[i].is_ascii_digit() {
            i += 1;
        }
        if i == fs {
            return None;
        }
    }
    // Timezone: only UTC forms are accepted (Z / z / +00:00 / -00:00).
    let rest = &b[i..];
    let ok_tz = rest == b"Z"
        || rest == b"z"
        || rest == b"+00:00"
        || rest == b"-00:00";
    if !ok_tz {
        return None;
    }
    if !(1..=12).contains(&month) {
        return None;
    }
    if day < 1 || day > days_in_month(year, month) {
        return None;
    }
    if hour > 23 || minute > 59 || second > 59 {
        return None;
    }
    let days = days_from_civil(year, month, day);
    Some(days * 86400 + hour * 3600 + minute * 60 + second)
}

fn fmt_utc(epoch: i64) -> String {
    let days = epoch.div_euclid(86400);
    let rem = epoch.rem_euclid(86400);
    let (y, m, d) = civil_from_days(days);
    let hh = rem / 3600;
    let mm = (rem % 3600) / 60;
    let ss = rem % 60;
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z",
        y, m, d, hh, mm, ss
    )
}

// ============================================================================
// Assessment kernel (SPEC section 3)
// ============================================================================

#[derive(Clone, Copy)]
struct Gates {
    source_exhausted: Option<bool>,
    record_errors: Option<i64>,
    scope_coverage_proven: Option<bool>,
    results_exhausted: Option<bool>,
    cap_has_more: Option<bool>,
}

struct Assessment {
    fetch_status: &'static str,
    is_truncated: bool,
    complete_for_requested_scope: bool,
    completeness_category: &'static str,
    completeness_basis: &'static str,
    deficiencies: Vec<&'static str>,
}

// SPEC 3.3: list every unmet gate in the fixed gate order (independent of the
// completeness_category priority). Only called on the five-gate path; the
// terminal path is handled separately in `assess` per SPEC 3.1.
fn deficiencies_of(g: &Gates) -> Vec<&'static str> {
    let mut d: Vec<&'static str> = Vec::new();
    if g.source_exhausted != Some(true) {
        d.push("source_scan_incomplete");
    }
    if g.record_errors != Some(0) {
        d.push("record_errors");
    }
    if g.scope_coverage_proven != Some(true) {
        d.push("scope_coverage_unproven");
    }
    if g.results_exhausted != Some(true) {
        d.push("result_page_not_exhausted");
    }
    match g.cap_has_more {
        Some(false) => {}
        Some(true) => d.push("result_limit_reached"),
        None => d.push("result_limit_unknown"),
    }
    d
}

fn assess(g: &Gates, terminal: Option<&'static str>) -> Assessment {
    // 3.1 terminal status wins over every gate
    if let Some(t) = terminal {
        return Assessment {
            fetch_status: t,
            is_truncated: false,
            complete_for_requested_scope: false,
            completeness_category: t,
            completeness_basis: t,
            deficiencies: vec![t],
        };
    }
    let deficiencies = deficiencies_of(g);
    // 3.2 fixed priority, first hit returns
    if g.record_errors != Some(0) {
        return Assessment {
            fetch_status: "partial",
            is_truncated: true,
            complete_for_requested_scope: false,
            completeness_category: "record_errors",
            completeness_basis: "record_errors",
            deficiencies: deficiencies.clone(),
        };
    }
    if g.source_exhausted != Some(true) {
        return Assessment {
            fetch_status: "partial",
            is_truncated: true,
            complete_for_requested_scope: false,
            completeness_category: "source_scan_incomplete",
            completeness_basis: "source_scan_incomplete",
            deficiencies: deficiencies.clone(),
        };
    }
    if g.scope_coverage_proven != Some(true) {
        return Assessment {
            fetch_status: "partial",
            is_truncated: true,
            complete_for_requested_scope: false,
            completeness_category: "scope_coverage_unproven",
            completeness_basis: "scope_coverage_unproven",
            deficiencies: deficiencies.clone(),
        };
    }
    if g.cap_has_more != Some(false) {
        let basis = if g.cap_has_more == Some(true) {
            "result_limit_reached"
        } else {
            "result_limit_unknown"
        };
        return Assessment {
            fetch_status: "partial",
            is_truncated: true,
            complete_for_requested_scope: false,
            completeness_category: "result_limit_reached",
            completeness_basis: basis,
            deficiencies: deficiencies.clone(),
        };
    }
    if g.results_exhausted != Some(true) {
        return Assessment {
            fetch_status: "partial",
            is_truncated: true,
            complete_for_requested_scope: false,
            completeness_category: "result_page_not_exhausted",
            completeness_basis: "result_page_not_exhausted",
            deficiencies: deficiencies.clone(),
        };
    }
    Assessment {
        fetch_status: "complete",
        is_truncated: false,
        complete_for_requested_scope: true,
        completeness_category: "complete",
        completeness_basis: "complete",
        deficiencies,
    }
}

fn push_assessment(out: &mut String, a: &Assessment) {
    out.push_str("{\"fetch_status\":");
    push_json_string(out, a.fetch_status);
    out.push_str(",\"is_truncated\":");
    out.push_str(if a.is_truncated { "true" } else { "false" });
    out.push_str(",\"complete_for_requested_scope\":");
    out.push_str(if a.complete_for_requested_scope {
        "true"
    } else {
        "false"
    });
    out.push_str(",\"completeness_category\":");
    push_json_string(out, a.completeness_category);
    out.push_str(",\"completeness_basis\":");
    push_json_string(out, a.completeness_basis);
    out.push_str(",\"deficiencies\":[");
    for (i, d) in a.deficiencies.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        push_json_string(out, d);
    }
    out.push_str("]}");
}

// ============================================================================
// EvidenceBundle
// ============================================================================

#[derive(Clone)]
struct Bundle {
    source_exhausted: Option<bool>,
    record_errors: Option<i64>,
    scope_coverage_proven: Option<bool>,
    results_exhausted: Option<bool>,
    cap_has_more: Option<bool>,
    basis_refs: Vec<String>,
    declared_start: Option<String>,
    declared_end: Option<String>,
    observed_first: Option<String>,
    observed_last: Option<String>,
}

fn gates_of(b: &Bundle) -> Gates {
    Gates {
        source_exhausted: b.source_exhausted,
        record_errors: b.record_errors,
        scope_coverage_proven: b.scope_coverage_proven,
        results_exhausted: b.results_exhausted,
        cap_has_more: b.cap_has_more,
    }
}

fn push_bundle(out: &mut String, b: &Bundle) {
    out.push_str("{\"source_exhausted\":");
    push_opt_bool(out, b.source_exhausted);
    out.push_str(",\"record_errors\":");
    push_opt_i64(out, b.record_errors);
    out.push_str(",\"scope_coverage_proven\":");
    push_opt_bool(out, b.scope_coverage_proven);
    out.push_str(",\"results_exhausted\":");
    push_opt_bool(out, b.results_exhausted);
    out.push_str(",\"cap_has_more\":");
    push_opt_bool(out, b.cap_has_more);
    out.push_str(",\"basis_refs\":[");
    for (i, r) in b.basis_refs.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        push_json_string(out, r);
    }
    out.push_str("],\"declared_start\":");
    push_opt_str(out, &b.declared_start);
    out.push_str(",\"declared_end\":");
    push_opt_str(out, &b.declared_end);
    out.push_str(",\"observed_first\":");
    push_opt_str(out, &b.observed_first);
    out.push_str(",\"observed_last\":");
    push_opt_str(out, &b.observed_last);
    out.push('}');
}

// ============================================================================
// Construct guard + case dispatch (SPEC 2.4 / 1.1 / 1.2)
// ============================================================================

fn error_item(id: &str, msg: &str) -> String {
    let mut out = String::new();
    out.push_str("{\"id\":");
    push_json_string(&mut out, id);
    out.push_str(",\"error\":");
    push_json_string(&mut out, msg);
    out.push('}');
    out
}

fn case_id(case: &Json) -> String {
    match case.get("id") {
        Some(Json::Str(s)) => s.clone(),
        _ => String::new(),
    }
}

fn gate_bool(bundle: &Json, field: &str) -> Result<Option<bool>, String> {
    match bundle.get(field) {
        None => Err(format!("missing required gate field: {}", field)),
        Some(Json::Null) => Ok(None),
        Some(Json::Bool(b)) => Ok(Some(*b)),
        Some(Json::Int(n)) => Err(format!(
            "gate field {} must be boolean or null, got integer {}",
            field, n
        )),
        Some(Json::Float(_)) => Err(format!(
            "gate field {} must be boolean or null, got float",
            field
        )),
        Some(Json::Str(_)) => Err(format!(
            "gate field {} must be boolean or null, got string",
            field
        )),
        Some(_) => Err(format!(
            "gate field {} must be boolean or null, got invalid type",
            field
        )),
    }
}

fn gate_record_errors(bundle: &Json) -> Result<Option<i64>, String> {
    match bundle.get("record_errors") {
        None => Err("missing required gate field: record_errors".to_string()),
        Some(Json::Null) => Ok(None),
        Some(Json::Int(n)) => {
            if *n >= 0 {
                Ok(Some(*n))
            } else {
                Err(format!(
                    "record_errors must be a non-negative integer or null, got {}",
                    n
                ))
            }
        }
        Some(Json::Bool(_)) => Err(
            "record_errors must be a non-negative integer or null, got boolean".to_string(),
        ),
        Some(Json::Float(_)) => {
            Err("record_errors must be a non-negative integer or null, got float".to_string())
        }
        Some(Json::Str(_)) => {
            Err("record_errors must be a non-negative integer or null, got string".to_string())
        }
        Some(_) => {
            Err("record_errors must be a non-negative integer or null, got invalid type".to_string())
        }
    }
}

fn gate_basis_refs(bundle: &Json) -> Result<Vec<String>, String> {
    match bundle.get("basis_refs") {
        None | Some(Json::Null) => Ok(Vec::new()),
        Some(Json::Arr(items)) => {
            let mut refs = Vec::with_capacity(items.len());
            for it in items {
                match it {
                    Json::Str(s) => refs.push(s.clone()),
                    _ => return Err("basis_refs must be an array of strings".to_string()),
                }
            }
            Ok(refs)
        }
        Some(_) => Err("basis_refs must be an array of strings".to_string()),
    }
}

fn gate_time(bundle: &Json, field: &str) -> Result<(), String> {
    match bundle.get(field) {
        None | Some(Json::Null) => Ok(()),
        Some(Json::Str(s)) => {
            if parse_utc(s).is_some() {
                Ok(())
            } else {
                Err(format!(
                    "{} must be a valid UTC RFC 3339 timestamp or null, got {:?}",
                    field, s
                ))
            }
        }
        Some(_) => Err(format!(
            "{} must be a valid UTC RFC 3339 timestamp or null, got invalid type",
            field
        )),
    }
}

fn parse_terminal(case: &Json) -> Result<Option<&'static str>, String> {
    match case.get("terminal_status") {
        None | Some(Json::Null) => Ok(None),
        Some(Json::Str(s)) => {
            if s.as_str() == "failed" {
                Ok(Some("failed"))
            } else if s.as_str() == "denied" {
                Ok(Some("denied"))
            } else {
                Err(format!(
                    "terminal_status must be null, \"failed\" or \"denied\", got {:?}",
                    s
                ))
            }
        }
        Some(_) => Err("terminal_status must be null, \"failed\" or \"denied\"".to_string()),
    }
}

fn assess_case_inner(case: &Json) -> Result<Assessment, String> {
    if !matches!(case, Json::Obj(_)) {
        return Err("case must be a JSON object".to_string());
    }
    let bundle = match case.get("bundle") {
        Some(b @ Json::Obj(_)) => b,
        Some(_) => return Err("bundle must be a JSON object".to_string()),
        None => return Err("missing required field: bundle".to_string()),
    };
    if let Some(Json::Str(_)) = case.get("id") {
    } else if case.get("id").is_some() {
        return Err("id must be a string".to_string());
    }
    let source_exhausted = gate_bool(bundle, "source_exhausted")?;
    let record_errors = gate_record_errors(bundle)?;
    let scope_coverage_proven = gate_bool(bundle, "scope_coverage_proven")?;
    let results_exhausted = gate_bool(bundle, "results_exhausted")?;
    let cap_has_more = gate_bool(bundle, "cap_has_more")?;
    let refs = gate_basis_refs(bundle)?;
    if scope_coverage_proven == Some(true) && refs.is_empty() {
        return Err(
            "scope_coverage_proven=true requires non-empty basis_refs".to_string(),
        );
    }
    for field in ["declared_start", "declared_end", "observed_first", "observed_last"] {
        gate_time(bundle, field)?;
    }
    let terminal = parse_terminal(case)?;
    let gates = Gates {
        source_exhausted,
        record_errors,
        scope_coverage_proven,
        results_exhausted,
        cap_has_more,
    };
    Ok(assess(&gates, terminal))
}

fn run_assess_case(case: &Json) -> String {
    let id = case_id(case);
    match assess_case_inner(case) {
        Ok(a) => {
            let mut out = String::new();
            out.push_str("{\"id\":");
            push_json_string(&mut out, &id);
            out.push_str(",\"assessment\":");
            push_assessment(&mut out, &a);
            out.push('}');
            out
        }
        Err(msg) => error_item(&id, &msg),
    }
}

// ============================================================================
// CSV receive-integrity adapter (SPEC section 4)
// ============================================================================

enum Ev {
    Ts(i64),
    Corrupt,
}

struct CorruptRec {
    prev: Option<i64>,
    next: Option<i64>,
}

#[derive(Clone, Copy)]
struct FrameRec {
    ts: i64,
    valid: bool,
}

struct CsvData {
    heartbeats: Vec<i64>,
    frames: Vec<FrameRec>,
    corrupts: Vec<CorruptRec>,
    capture_error: bool,
    frame_period: i64,
}

fn parse_duration_secs(v: &str) -> Option<i64> {
    let t = v.trim();
    if t.is_empty() {
        return None;
    }
    if let Some(num) = t.strip_suffix("ms") {
        let f = num.parse::<f64>().ok()?;
        if f.is_finite() && f > 0.0 {
            return Some(((f / 1000.0).round() as i64).max(1));
        }
        return None;
    }
    if let Some(num) = t.strip_suffix('s') {
        let f = num.parse::<f64>().ok()?;
        if f.is_finite() && f > 0.0 {
            return Some((f.round() as i64).max(1));
        }
        return None;
    }
    if let Some(num) = t.strip_suffix('m') {
        let f = num.parse::<f64>().ok()?;
        if f.is_finite() && f > 0.0 {
            return Some((f * 60.0).round() as i64);
        }
        return None;
    }
    None
}

fn parse_meta(line: &str, data: &mut CsvData) {
    let body = line.trim_start_matches('#').trim();
    if body.eq_ignore_ascii_case("CAPTURE_ERROR") {
        data.capture_error = true;
        return;
    }
    // tokens like "capture", "frame_period=1s", "heartbeat=5s"
    let toks: Vec<&str> = body.split_whitespace().collect();
    // also tolerate "frame_period = 1s"
    let mut i = 0usize;
    while i < toks.len() {
        let tok = toks[i];
        let (key, val): (&str, Option<&str>) = match tok.find('=') {
            Some(p) => (&tok[..p], Some(&tok[p + 1..])),
            None => (tok, None),
        };
        let mut value: Option<&str> = val;
        if value.is_none() && i + 2 < toks.len() && toks[i + 1] == "=" {
            value = Some(toks[i + 2]);
            i += 2;
        }
        if let Some(v) = value {
            if key == "frame_period" {
                if let Some(secs) = parse_duration_secs(v) {
                    if secs > 0 {
                        data.frame_period = secs;
                    }
                }
            }
        }
        i += 1;
    }
}

fn parse_csv(text: &str) -> CsvData {
    let body = text.strip_prefix('\u{feff}').unwrap_or(text);
    let mut data = CsvData {
        heartbeats: Vec::new(),
        frames: Vec::new(),
        corrupts: Vec::new(),
        capture_error: false,
        frame_period: 1,
    };
    let mut events: Vec<Ev> = Vec::new();
    let mut seen_header = false;
    for raw in body.split('\n') {
        let line = raw.strip_suffix('\r').unwrap_or(raw);
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if trimmed.starts_with('#') {
            parse_meta(trimmed, &mut data);
            continue;
        }
        if !seen_header {
            // first non-comment line is the header: kind,utc,payload
            seen_header = true;
            continue;
        }
        let parts: Vec<&str> = trimmed.split(',').collect();
        let kind = parts[0].trim();
        let mut handled = false;
        if parts.len() == 3 {
            let utc = parts[1].trim();
            if let Some(ts) = parse_utc(utc) {
                if kind == "heartbeat" {
                    if parts[2].trim().is_empty() {
                        data.heartbeats.push(ts);
                        events.push(Ev::Ts(ts));
                        handled = true;
                    }
                } else if kind == "frame" {
                    let payload = parts[2].trim();
                    let valid = match payload.parse::<f64>() {
                        Ok(v) => v.is_finite(),
                        Err(_) => false,
                    };
                    data.frames.push(FrameRec { ts, valid });
                    events.push(Ev::Ts(ts));
                    handled = true;
                }
            }
        }
        if !handled {
            events.push(Ev::Corrupt);
        }
    }
    // bracket every corrupt line by its nearest timestamped neighbours
    for (idx, ev) in events.iter().enumerate() {
        if let Ev::Corrupt = ev {
            let prev = events[..idx].iter().rev().find_map(|e| match e {
                Ev::Ts(t) => Some(*t),
                _ => None,
            });
            let next = events[idx + 1..].iter().find_map(|e| match e {
                Ev::Ts(t) => Some(*t),
                _ => None,
            });
            data.corrupts.push(CorruptRec { prev, next });
        }
    }
    data
}

// A timestamp-less corrupt line is attributed to [start, end) when its
// bracketing interval overlaps the half-open window.
fn corrupt_attributed(c: &CorruptRec, start: i64, end: i64) -> bool {
    match (c.prev, c.next) {
        (Some(prev), Some(next)) => prev < end && next > start,
        (Some(prev), None) => prev >= start && prev < end,
        (None, Some(next)) => next >= start && next < end,
        (None, None) => true,
    }
}

fn file_basename(path: &str) -> String {
    let p = path.trim_end_matches(|c| c == '/' || c == '\\');
    match p.rsplit(|c| c == '/' || c == '\\').next() {
        Some(s) => s.to_string(),
        None => p.to_string(),
    }
}

fn build_basis_refs(
    csv_path: &str,
    first_hb: i64,
    last_hb: i64,
    slots: &[i64],
    origin: i64,
    period: i64,
) -> Vec<String> {
    let mut refs = Vec::new();
    refs.push(format!("csv:{}", file_basename(csv_path)));
    refs.push(format!(
        "heartbeat:{}..{}",
        fmt_utc(first_hb),
        fmt_utc(last_hb)
    ));
    if slots.is_empty() {
        refs.push(format!(
            "slots:none (empty window, period={}s, exactly one valid frame per expected slot)",
            period
        ));
    } else if slots.len() == 1 {
        let k0 = (slots[0] - origin) / period;
        refs.push(format!(
            "slots:{} (k={}, period={}s, exactly one valid frame per slot)",
            fmt_utc(slots[0]),
            k0,
            period
        ));
    } else {
        let k0 = (slots[0] - origin) / period;
        let k1 = (slots[slots.len() - 1] - origin) / period;
        refs.push(format!(
            "slots:{}..{} (k={}..{}, period={}s, exactly one valid frame per slot)",
            fmt_utc(slots[0]),
            fmt_utc(slots[slots.len() - 1]),
            k0,
            k1,
            period
        ));
    }
    refs.push(
        "record_errors:0 (zero payload-invalid frames and zero unattributed corrupt lines in window)"
            .to_string(),
    );
    refs
}

fn failed_bundle() -> Bundle {
    Bundle {
        source_exhausted: Some(false),
        record_errors: None,
        scope_coverage_proven: None,
        results_exhausted: Some(true),
        cap_has_more: Some(false),
        basis_refs: Vec::new(),
        declared_start: None,
        declared_end: None,
        observed_first: None,
        observed_last: None,
    }
}

fn adapter_case_inner(case: &Json) -> Result<(Bundle, Assessment), String> {
    if !matches!(case, Json::Obj(_)) {
        return Err("case must be a JSON object".to_string());
    }
    if let Some(Json::Str(_)) = case.get("id") {
    } else if case.get("id").is_some() {
        return Err("id must be a string".to_string());
    }
    let csv_path = match case.get("csv_path") {
        Some(Json::Str(s)) => s.clone(),
        _ => return Err("csv_path must be a string".to_string()),
    };
    let start_str = match case.get("start") {
        Some(Json::Str(s)) => s.clone(),
        _ => return Err("start must be a UTC RFC 3339 string".to_string()),
    };
    let end_str = match case.get("end") {
        Some(Json::Str(s)) => s.clone(),
        _ => return Err("end must be a UTC RFC 3339 string".to_string()),
    };
    let start = match parse_utc(&start_str) {
        Some(t) => t,
        None => return Err(format!("start is not a valid UTC RFC 3339 timestamp: {}", start_str)),
    };
    let end = match parse_utc(&end_str) {
        Some(t) => t,
        None => return Err(format!("end is not a valid UTC RFC 3339 timestamp: {}", end_str)),
    };
    if end < start {
        return Err("end must not be earlier than start".to_string());
    }
    let cap_limit: Option<i64> = match case.get("cap_limit") {
        None | Some(Json::Null) => None,
        Some(Json::Int(n)) => {
            if *n >= 0 {
                Some(*n)
            } else {
                return Err("cap_limit must be a non-negative integer or null".to_string());
            }
        }
        Some(_) => return Err("cap_limit must be a non-negative integer or null".to_string()),
    };
    let terminal = parse_terminal(case)?;

    // Unreadable / missing file: known-failed source (SPEC 4.3.1).
    let bytes = match fs::read(&csv_path) {
        Ok(b) => b,
        Err(_) => {
            let bundle = failed_bundle();
            let a = assess(&gates_of(&bundle), Some("failed"));
            return Ok((bundle, a));
        }
    };
    let text = String::from_utf8_lossy(&bytes).into_owned();
    let data = parse_csv(&text);

    let source_exhausted = !data.capture_error;

    let mut valid_window_ts: Vec<i64> = Vec::new();
    let mut invalid_in_window: i64 = 0;
    for f in &data.frames {
        if f.ts >= start && f.ts < end {
            if f.valid {
                valid_window_ts.push(f.ts);
            } else {
                invalid_in_window += 1;
            }
        }
    }
    let corrupt_in_window = data
        .corrupts
        .iter()
        .filter(|c| corrupt_attributed(c, start, end))
        .count() as i64;
    let record_errors: i64 = invalid_in_window + corrupt_in_window;

    let hb_cov: Option<(i64, i64)> = if data.heartbeats.is_empty() {
        None
    } else {
        Some((
            data.heartbeats[0],
            data.heartbeats[data.heartbeats.len() - 1],
        ))
    };
    let period = if data.frame_period > 0 {
        data.frame_period
    } else {
        1
    };
    let slots: Option<Vec<i64>> = hb_cov.map(|(origin, _)| {
        let mut v: Vec<i64> = Vec::new();
        let mut t = origin;
        let mut guard: u64 = 0;
        while t < end && guard < 10_000_000 {
            if t >= start {
                v.push(t);
            }
            t += period;
            guard += 1;
        }
        v
    });

    let valid_count = valid_window_ts.len() as i64;
    let cap_has_more = match cap_limit {
        Some(c) => valid_count > c,
        None => false,
    };
    let results_exhausted = !cap_has_more;

    let mut scope: Option<bool> = None;
    let mut refs: Vec<String> = Vec::new();
    if let (Some((first_hb, last_hb)), Some(slot_list)) = (hb_cov, slots.as_ref()) {
        let covered = first_hb <= start && last_hb >= end;
        if !covered {
            scope = Some(false);
        } else if record_errors > 0 {
            scope = Some(false);
        } else {
            let counts: Vec<usize> = slot_list
                .iter()
                .map(|s| valid_window_ts.iter().filter(|t| *t == s).count())
                .collect();
            let all_exactly_one =
                counts.iter().all(|c| *c == 1) && valid_window_ts.len() == slot_list.len();
            if !all_exactly_one {
                scope = Some(false);
            } else if source_exhausted {
                scope = Some(true);
                refs = build_basis_refs(&csv_path, first_hb, last_hb, slot_list, first_hb, period);
            } else {
                // Local window looks complete but the source never proved its end.
                scope = None;
            }
        }
    }

    let observed_first = valid_window_ts.iter().min().map(|t| fmt_utc(*t));
    let observed_last = valid_window_ts.iter().max().map(|t| fmt_utc(*t));

    let bundle = Bundle {
        source_exhausted: Some(source_exhausted),
        record_errors: Some(record_errors),
        scope_coverage_proven: scope,
        results_exhausted: Some(results_exhausted),
        cap_has_more: Some(cap_has_more),
        basis_refs: refs,
        declared_start: Some(start_str),
        declared_end: Some(end_str),
        observed_first,
        observed_last,
    };
    let a = assess(&gates_of(&bundle), terminal);
    Ok((bundle, a))
}

fn run_adapter_case(case: &Json) -> String {
    let id = case_id(case);
    match adapter_case_inner(case) {
        Ok((bundle, a)) => {
            let mut out = String::new();
            out.push_str("{\"id\":");
            push_json_string(&mut out, &id);
            out.push_str(",\"bundle\":");
            push_bundle(&mut out, &bundle);
            out.push_str(",\"assessment\":");
            push_assessment(&mut out, &a);
            out.push('}');
            out
        }
        Err(msg) => error_item(&id, &msg),
    }
}

// ============================================================================
// Notes (SPEC section 5 open points + recorded design choices)
// ============================================================================

fn notes() -> Vec<&'static str> {
    vec![
        "open-point[basis_refs naming]: emitted only when scope_coverage_proven=true; format = [\"csv:<file-basename>\", \"heartbeat:<first_hb>..<last_hb>\", \"slots:<first_slot>..<last_slot> (k=<k0>..<k1>, period=<frame_period>s, exactly one valid frame per slot)\", \"record_errors:0 (zero payload-invalid frames and zero unattributed corrupt lines in window)\"]; otherwise basis_refs = [].",
        "open-point[timestamp-less corrupt line attribution]: a corrupt line is attributed to request window [start,end) iff its bracketing timestamped neighbours overlap the window: prev/next both present -> prev < end && next > start; trailing only prev -> prev in [start,end); leading only next -> next in [start,end); file with no timestamped record at all -> counted in every window.",
        "open-point[heartbeat coverage vs half-open window]: window [start,end) is covered iff first_hb <= start && last_hb >= end (last_hb == end accepted because end itself is excluded from [start,end)).",
        "open-point[duplicate frames]: valid frames sharing one slot are NOT added to record_errors (SPEC 4.3.2 counts only payload-invalid frames and timestamp-less corrupt lines); they break 'exactly one valid frame per slot', so scope_coverage_proven=false and the kernel reports scope_coverage_unproven.",
        "open-point[encoding/newlines]: CSV read as bytes, decoded UTF-8 lossy; leading BOM stripped; CRLF/LF/CR accepted (trailing CR removed); blank lines and '#' comment lines skipped; field padding trimmed; a heartbeat row with non-empty payload is treated as a corrupt line; malformed rows are never silently repaired.",
        "decision[slot plan]: origin = first heartbeat in file order; period = frame_period from '#' metadata (default 1s); slots = origin + k*frame_period for k>=0 intersected with [start,end); comment metadata is also honoured after the header line.",
        "decision[scope_coverage_proven tri-state]: false when window exceeds heartbeat coverage, record_errors>0, an expected slot has 0 valid frames, an expected slot has >1 valid frames, or valid frames in window are off-grid/extra; null when no heartbeat anchors the slot plan or when every local check passes but source_exhausted != true (e.g. CAPTURE_ERROR); true only when all SPEC 4.3.3 conditions hold.",
        "decision[unreadable/missing csv]: bundle = {source_exhausted:false, record_errors:null, scope_coverage_proven:null, results_exhausted:true, cap_has_more:false, basis_refs:[], declared/observed:null} and terminal_status is forced to \"failed\"; the kernel then returns fetch_status/category/basis = failed.",
        "decision[terminal_status passed into adapter]: the CSV is still parsed and the bundle computed normally; input terminal_status (\"failed\"/\"denied\") is handed to the kernel, whose terminal priority overrides all gates.",
        "decision[descriptive boundaries]: declared_start/declared_end echo the request window [start,end); observed_first/observed_last are min/max timestamps of valid frames inside the window (null when none). They never influence the assessment.",
        "decision[cap_limit]: compared against the raw count of valid frames (finite numeric payload, timestamp in window, duplicates included); when exceeded -> cap_has_more=true and results_exhausted=false, else cap_has_more=false and results_exhausted=true.",
        "decision[time validation]: strict UTC RFC 3339 'YYYY-MM-DDTHH:MM:SS[.frac](Z|z|+00:00|-00:00)' with real calendar validation (leap years); non-UTC offsets and leap second 60 are rejected; fractional seconds are validated then truncated to whole seconds for slot arithmetic.",
        "decision[guard]: all five gate fields must exist; the four boolean gates accept only bool or null; record_errors accepts only a non-negative integer or null (bool/float/string/negative rejected, JSON literal 1.0 stays float); basis_refs must be an array of strings and non-empty when scope_coverage_proven=true; the four time fields (when present and non-null) must be valid UTC RFC 3339; terminal_status must be null/\"failed\"/\"denied\". First violation yields {\"id\":...,\"error\":\"...\"} with a field-specific message.",
        "decision[missing optional fields]: absent time fields are treated like null, absent basis_refs like an empty list, absent terminal_status like null; absent five gate fields are rejected.",
    ]
}

// ============================================================================
// main
// ============================================================================

fn emit_fatal(msg: &str) -> ! {
    let mut out = String::new();
    out.push_str("{\"language\":\"rust\",\"results\":[],\"notes\":[");
    push_json_string(&mut out, &format!("fatal: {}", msg));
    out.push_str("]}\n");
    let stdout = io::stdout();
    let mut lock = stdout.lock();
    let _ = lock.write_all(out.as_bytes());
    let _ = lock.flush();
    process::exit(1);
}

fn main() {
    let mut buf: Vec<u8> = Vec::new();
    if io::stdin().read_to_end(&mut buf).is_err() {
        emit_fatal("failed to read stdin");
    }
    let text = match String::from_utf8(buf) {
        Ok(t) => t,
        Err(_) => emit_fatal("stdin is not valid UTF-8"),
    };
    let doc = match Parser::new(&text).parse_document() {
        Ok(d) => d,
        Err(e) => emit_fatal(&format!("invalid JSON input: {}", e)),
    };
    let task = match doc.get("task") {
        Some(Json::Str(s)) => s.clone(),
        _ => emit_fatal("missing string field: task"),
    };
    let cases = match doc.get("cases") {
        Some(Json::Arr(a)) => a.clone(),
        _ => emit_fatal("missing array field: cases"),
    };
    let mut results: Vec<String> = Vec::with_capacity(cases.len());
    match task.as_str() {
        "assess" => {
            for c in &cases {
                results.push(run_assess_case(c));
            }
        }
        "adapter" => {
            for c in &cases {
                results.push(run_adapter_case(c));
            }
        }
        other => emit_fatal(&format!("unsupported task: {}", other)),
    }

    let mut out = String::new();
    out.push_str("{\"language\":\"rust\",\"results\":[");
    for (i, r) in results.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        out.push_str(r);
    }
    out.push_str("],\"notes\":[");
    for (i, n) in notes().iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        push_json_string(&mut out, n);
    }
    out.push_str("]}\n");

    let stdout = io::stdout();
    let mut lock = stdout.lock();
    if lock.write_all(out.as_bytes()).is_err() || lock.flush().is_err() {
        process::exit(1);
    }
}
