#include <algorithm>
#include <charconv>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <variant>
#include <vector>

using namespace std;
using Count = long long;

// Keep numeric tokens intact: 1, 1.0 and 1e0 have different wire types.
struct Number { string token; };
struct Json {
    using Array = vector<Json>;
    using Object = map<string, Json>;
    variant<nullptr_t, bool, Number, string, Array, Object> value;
    Json() : value(nullptr) {}
    Json(bool b) : value(b) {}
    Json(Number n) : value(move(n)) {}
    Json(Count n) : value(Number{to_string(n)}) {}
    Json(string s) : value(move(s)) {}
    Json(const char* s) : value(string(s)) {}
    Json(Array a) : value(move(a)) {}
    Json(Object o) : value(move(o)) {}
    bool nil() const { return holds_alternative<nullptr_t>(value); }
    template<class T> const T& as() const {
        auto p = get_if<T>(&value);
        if (!p) throw runtime_error("unexpected JSON type");
        return *p;
    }
    const Json& field(const string& key, bool required = true) const {
        const auto& obj = as<Object>();
        auto it = obj.find(key);
        if (it != obj.end()) return it->second;
        if (required) throw runtime_error("missing " + key);
        static const Json none;
        return none;
    }
};
using Array = Json::Array;
using Object = Json::Object;

bool validUtf8(string_view text) {
    for (size_t i = 0; i < text.size();) {
        unsigned char c = text[i++];
        if (c < 128) continue;
        if (c < 0xc2 || c > 0xf4) return false;
        int n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
        unsigned cp = c & (0x7f >> (n+1));
        for (int k = 0; k < n; ++k) {
            if (i == text.size() || (text[i] & 0xc0) != 0x80) return false;
            cp = cp * 64 + (text[i++] & 63);
        }
        if ((n == 2 && cp < 0x800) || (n == 3 && cp < 0x10000) ||
            (cp >= 0xd800 && cp <= 0xdfff) || cp > 0x10ffff) return false;
    }
    return true;
}

void appendUtf8(string& out, unsigned cp) {
    if (cp < 128) { out += char(cp); return; }
    if (cp < 0x800) out += char(0xc0 | (cp >> 6));
    else {
        if (cp < 0x10000) out += char(0xe0 | (cp >> 12));
        else {
            out += char(0xf0 | (cp >> 18));
            out += char(0x80 | ((cp >> 12) & 63));
        }
        out += char(0x80 | ((cp >> 6) & 63));
    }
    out += char(0x80 | (cp & 63));
}

bool decimalDigit(char c) { return c >= '0' && c <= '9'; }
struct Parser {
    string_view src;
    size_t i = 0;
    [[noreturn]] void fail() const { throw runtime_error("invalid JSON at byte " + to_string(i)); }
    char peek() const { return i < src.size() ? src[i] : '\0'; }
    bool take(char c) { if (peek() != c) return false; ++i; return true; }
    void need(char c) { if (!take(c)) fail(); }
    void ws() { while (take(' ') || take('\n') || take('\r') || take('\t')) {} }
    unsigned hex4() {
        unsigned n = 0;
        for (int j = 0; j < 4; ++j) {
            char c = peek();
            if (decimalDigit(c)) n = 16*n + c-'0';
            else if (c >= 'A' && c <= 'F') n = 16*n + c-'A'+10;
            else if (c >= 'a' && c <= 'f') n = 16*n + c-'a'+10;
            else fail();
            ++i;
        }
        return n;
    }
    string quotedText() {
        need('"');
        string out;
        while (!take('"')) {
            if (static_cast<unsigned char>(peek()) < 32) fail();
            if (!take('\\')) { out += src[i++]; continue; }
            if (take('u')) {
                unsigned cp = hex4();
                if (cp >= 0xd800 && cp <= 0xdbff) {
                    need('\\'); need('u');
                    unsigned lo = hex4();
                    if (lo < 0xdc00 || lo > 0xdfff) fail();
                    cp = 0x10000 + (cp-0xd800)*1024 + lo-0xdc00;
                } else if (cp >= 0xdc00 && cp <= 0xdfff) fail();
                appendUtf8(out, cp);
            } else {
                size_t pos = string_view("\"\\/bfnrt").find(peek());
                if (pos == string_view::npos) fail();
                out += "\"\\/\b\f\n\r\t"[pos];
                ++i;
            }
        }
        return out;
    }
    void digits() {
        if (!decimalDigit(peek())) fail();
        while (decimalDigit(peek())) ++i;
    }
    Json read(unsigned depth) {
        if (depth > 128) fail();
        ws();
        if (take('{')) {
            Object o;
            ws();
            if (!take('}')) {
                do {
                    ws(); string key = quotedText(); ws(); need(':');
                    if (!o.emplace(key, read(depth+1)).second) fail();
                    ws();
                } while (take(','));
                need('}');
            }
            return o;
        }
        if (take('[')) {
            Array a;
            ws();
            if (!take(']')) {
                do { a.push_back(read(depth+1)); ws(); } while (take(','));
                need(']');
            }
            return a;
        }
        if (peek() == '"') return quotedText();
        if (src.substr(i,4) == "null") { i += 4; return {}; }
        if (src.substr(i,4) == "true") { i += 4; return true; }
        if (src.substr(i,5) == "false") { i += 5; return false; }
        size_t begin = i;
        take('-');
        if (!take('0')) digits();
        if (take('.')) digits();
        if (take('e') || take('E')) { if (!take('-')) take('+'); digits(); }
        return Number{string(src.substr(begin,i-begin))};
    }
    Json parse() {
        if (!validUtf8(src)) throw runtime_error("invalid UTF-8");
        if (src.substr(0,3) == "\xef\xbb\xbf") i = 3;
        Json j = read(0);
        ws(); if (i != src.size()) fail();
        return j;
    }
};

void quote(ostream& out, const string& text) {
    constexpr char hex[] = "0123456789abcdef";
    out << '"';
    for (unsigned char c : text) {
        if (c < 32) out << "\\u00" << hex[c >> 4] << hex[c & 15];
        else { if (c == '"' || c == '\\') out << '\\'; out << c; }
    }
    out << '"';
}
void emit(ostream& out, const Json& j) {
    bool comma = false;
    if (j.nil()) out << "null";
    else if (auto b = get_if<bool>(&j.value)) out << (*b ? "true" : "false");
    else if (auto n = get_if<Number>(&j.value)) out << n->token;
    else if (auto s = get_if<string>(&j.value)) quote(out,*s);
    else if (auto a = get_if<Array>(&j.value)) {
        out << '[';
        for (const auto& v : *a) { if (comma) out << ','; emit(out,v); comma = true; }
        out << ']';
    } else {
        out << '{';
        for (const auto& [key,v] : j.as<Object>()) {
            if (comma) out << ',';
            quote(out,key); out << ':'; emit(out,v); comma = true;
        }
        out << '}';
    }
}

// Time in Gregorian seconds since 0001-01-01, with an exact decimal fraction.
struct Instant {
    Count seconds;
    string fraction;
    bool operator<(const Instant& t) const {
        return tie(seconds,fraction) < tie(t.seconds,t.fraction);
    }
};
optional<Instant> utc(string_view s) {
    if (s.size() < 20 || s[4]!='-' || s[7]!='-' || (s[10]!='T' && s[10]!='t') ||
        s[13]!=':' || s[16]!=':') return nullopt;
    auto part = [&](int pos, int len) {
        int n = 0;
        for (char c : s.substr(pos,len)) {
            if (!decimalDigit(c)) return -1;
            n = 10*n + c-'0';
        }
        return n;
    };
    int year = part(0,4), month = part(5,2), day = part(8,2);
    int h = part(11,2), m = part(14,2), sec = part(17,2);
    if (year < 1 || month < 1 || month > 12 || day < 1 || h < 0 || h > 23 ||
        m < 0 || m > 59 || sec < 0 || sec > 59) return nullopt;
    bool leap = year%4 == 0 && (year%100 != 0 || year%400 == 0);
    int lengths[] = {31,28+leap,31,30,31,30,31,31,30,31,30,31};
    if (day > lengths[month-1]) return nullopt;
    size_t i = 19;
    string frac;
    if (s[i] == '.') {
        size_t begin = ++i;
        while (i < s.size() && decimalDigit(s[i])) ++i;
        if (begin == i) return nullopt;
        frac = s.substr(begin,i-begin);
        while (!frac.empty() && frac.back()=='0') frac.pop_back();
    }
    auto zone = s.substr(i);
    if (zone != "Z" && zone != "z" && zone != "+00:00") return nullopt;
    Count y = year-1, days = y*365 + y/4 - y/100 + y/400 + day-1;
    for (int j = 0; j < month-1; ++j) days += lengths[j];
    return Instant{days*86400 + h*3600 + m*60 + sec, frac};
}

optional<Count> nonnegative(string_view text) {
    Count n;
    auto end = text.data()+text.size();
    auto result = from_chars(text.data(),end,n);
    if (result.ec != errc{} || result.ptr != end || n < 0) return nullopt;
    return n;
}
optional<Count> countField(const Json& obj, const string& key) {
    const auto& j = obj.field(key);
    if (j.nil()) return nullopt;
    auto n = get_if<Number>(&j.value);
    if (n) if (auto count = nonnegative(n->token)) return count;
    throw runtime_error(key + " must be a nonnegative integer or null");
}
optional<bool> gate(const Json& obj, const string& key) {
    const auto& j = obj.field(key);
    if (j.nil()) return nullopt;
    if (auto b = get_if<bool>(&j.value)) return *b;
    throw runtime_error(key + " must be boolean or null");
}
struct Gates {
    optional<bool> source;
    optional<Count> errors;
    optional<bool> coverage, pages, more;
};
Gates construct(const Json& b) {
    Gates g{gate(b,"source_exhausted"),countField(b,"record_errors"),
            gate(b,"scope_coverage_proven"),gate(b,"results_exhausted"),gate(b,"cap_has_more")};
    const Json& refs = b.field("basis_refs",false);
    if (b.as<Object>().count("basis_refs")) {
        for (const auto& ref : refs.as<Array>()) ref.as<string>();
    }
    if (g.coverage == true && (refs.nil() || refs.as<Array>().empty()))
        throw runtime_error("proven coverage requires nonempty basis_refs");
    for (const char* key : {"declared_start","declared_end","observed_first","observed_last"}) {
        const auto& value = b.field(key,false);
        if (!value.nil() && !utc(value.as<string>())) throw runtime_error(string("invalid UTC ")+key);
    }
    return g;
}
optional<string> terminalStatus(const Json& c) {
    const Json& t = c.field("terminal_status",false);
    if (t.nil()) return nullopt;
    const string& status = t.as<string>();
    if (status != "denied" && status != "failed") throw runtime_error("invalid terminal_status");
    return status;
}

Json assess(const Gates& g, const optional<string>& terminal) {
    auto verdict = [](string status, string category, string basis = "",
                      Array deficiencies = {}) -> Json {
        bool complete = status == "complete";
        return Object{{"fetch_status",status},{"is_truncated",status == "partial"},
                      {"complete_for_requested_scope",complete},{"completeness_category",category},
                      {"completeness_basis",basis.empty() ? category : basis},
                      {"deficiencies",move(deficiencies)}};
    };
    if (terminal) return verdict(*terminal,*terminal,"",Array{*terminal});
    // Compare optional values explicitly: an absent value fails either polarity.
    // deficiencies lists every unmet gate in the fixed SPEC §3.3 order,
    // independent of the first-match category priority.
    Array deficiencies;
    if (g.source != true) deficiencies.emplace_back("source_scan_incomplete");
    if (g.errors != 0LL) deficiencies.emplace_back("record_errors");
    if (g.coverage != true) deficiencies.emplace_back("scope_coverage_unproven");
    if (g.pages != true) deficiencies.emplace_back("result_page_not_exhausted");
    if (!g.more.has_value()) deficiencies.emplace_back("result_limit_unknown");
    else if (*g.more == true) deficiencies.emplace_back("result_limit_reached");
    if (g.errors != 0LL) return verdict("partial","record_errors","",move(deficiencies));
    if (g.source != true) return verdict("partial","source_scan_incomplete","",move(deficiencies));
    if (g.coverage != true) return verdict("partial","scope_coverage_unproven","",move(deficiencies));
    if (g.more != false) return verdict("partial","result_limit_reached",
                                      g.more.has_value() ? "result_limit_reached" : "result_limit_unknown",
                                      move(deficiencies));
    if (g.pages != true) return verdict("partial","result_page_not_exhausted","",move(deficiencies));
    return verdict("complete","complete","",move(deficiencies));
}

// The capture format has one physical line per record and three columns.
bool splitRow(string_view line, string (&fields)[3]) {
    size_t p = 0;
    for (int i = 0; i < 3; ++i) {
        if (i && (p == line.size() || line[p++] != ',')) return false;
        if (p < line.size() && line[p] == '"') {
            ++p;
            for (;;) {
                if (p == line.size()) return false;
                char c = line[p++];
                if (c == '"') {
                    if (p == line.size() || line[p] != '"') break;
                    ++p;
                }
                fields[i] += c;
            }
        } else {
            while (p < line.size() && line[p] != ',') {
                if (line[p] == '"') return false;
                fields[i] += line[p++];
            }
        }
    }
    return p == line.size();
}
bool finitePayload(string_view text) {
    if (!text.empty() && text.front() == '+') {
        text.remove_prefix(1);
        if (!text.empty() && text.front() == '-') return false;
    }
    if (text.empty()) return false;
    double x;
    const char* end = text.data() + text.size();
    auto r = from_chars(text.data(),end,x,chars_format::general);
    return r.ec == errc{} && r.ptr == end && isfinite(x);
}
struct Capture {
    optional<Count> period;
    optional<Instant> first, last;
    string firstText, lastText;
    map<Instant,Count> frames;
    Count valid = 0, errors = 0;
    bool captureError = false, header = false;

    void line(string_view text, const Instant& start, const Instant& end) {
        if (!header && !text.empty() && text.front() == '#') {
            if (text == "# CAPTURE_ERROR") captureError = true;
            constexpr string_view prefix = "# capture frame_period=";
            if (text.substr(0,prefix.size()) == prefix && text.back() == 's') {
                period = nonnegative(text.substr(prefix.size(),text.size()-prefix.size()-1));
                if (period == 0LL) period.reset();
            }
            return;
        }
        if (!header) {
            header = true;
            if (text != "kind,utc,payload") ++errors;
            return;
        }
        string f[3];
        bool shape = splitRow(text,f);
        auto stamp = utc(f[1]);
        if (!stamp) { ++errors; return; }
        if (shape && f[0] == "heartbeat" && f[2].empty()) {
            if (!first || *stamp < *first) { first = stamp; firstText = f[1]; }
            if (!last || *last < *stamp) { last = stamp; lastText = f[1]; }
            return;
        }
        if (*stamp < start || !(*stamp < end)) return;
        if (!shape || f[0] != "frame" || !finitePayload(f[2])) { ++errors; return; }
        ++frames[*stamp];
        ++valid;
    }
};

bool loadCapture(const filesystem::path& path, const Instant& start, const Instant& end, Capture& data) {
    ifstream file(path,ios::binary);
    if (!file) return false;
    string line;
    bool initial = true;
    while (getline(file,line)) {
        if (initial && line.compare(0,3,"\xef\xbb\xbf") == 0) line.erase(0,3);
        initial = false;
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (!validUtf8(line)) return false;
        data.line(line,start,end);
    }
    if (!data.header) ++data.errors;
    return file.eof() && !file.bad();
}

template<class T> Json wire(const optional<T>& v) { return v.has_value() ? Json(*v) : Json(); }
Json adapter(const Json& c, const string& id, optional<string> terminal) {
    const auto& startText = c.field("start").as<string>();
    const auto& endText = c.field("end").as<string>();
    auto start = utc(startText), end = utc(endText);
    if (!start || !end || *end < *start) throw runtime_error("invalid UTC window");
    auto cap = countField(c,"cap_limit");
    auto path = filesystem::u8path(c.field("csv_path").as<string>());
    Gates g;
    Array refs;
    Capture data;
    if (!loadCapture(path,*start,*end,data)) {
        g.source = false;
        terminal = "failed";
        if (!cap) { g.more = false; g.pages = true; }
    } else {
        g.source = !data.captureError;
        g.errors = data.errors;
        g.more = cap.has_value() && data.valid > *cap;
        g.pages = !*g.more;
        if (data.errors || data.captureError) g.coverage = false;
        else if (data.first && (*start < *data.first || *data.last < *end)) g.coverage = false;
        else if (data.first && data.period) {
            const Instant& origin = *data.first;
            Count step = *data.period;
            // Count the expected indices without iterating over a potentially huge gap.
            auto lower = [&](const Instant& t) {
                Count delta = t.seconds - origin.seconds;
                return delta / step + (delta % step != 0 || origin.fraction < t.fraction);
            };
            Count lo = lower(*start), hi = lower(*end), unique = 0;
            bool duplicate = false;
            for (const auto& [time,n] : data.frames) {
                if (time.fraction != origin.fraction || (time.seconds-origin.seconds)%step != 0) continue;
                if (n > 1) duplicate = true;
                ++unique;
            }
            g.coverage = !duplicate && unique == hi-lo;
            if (g.coverage == true) {
                refs = {"file:" + path.filename().u8string(),
                        "slots:[" + to_string(lo) + "," + to_string(hi) + ")@" + to_string(step) + "s;count_per_slot=1",
                        "heartbeat:[" + data.firstText + "," + data.lastText + "]",
                        "record_errors:0"};
            }
        }
    }
    Object bundle{{"source_exhausted",wire(g.source)},{"record_errors",wire(g.errors)},
                  {"scope_coverage_proven",wire(g.coverage)},{"results_exhausted",wire(g.pages)},
                  {"cap_has_more",wire(g.more)},{"basis_refs",refs},
                  {"declared_start",Json()},{"declared_end",Json()},
                  {"observed_first",Json()},{"observed_last",Json()}};
    return Object{{"id",id},{"bundle",bundle},{"assessment",assess(g,terminal)}};
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    Array results;
    Array notes{
        "basis_refs identifies the CSV basename, zero-based slot range [lo,hi) and period, heartbeat endpoints and zero errors.",
        "Rows without a valid timestamp count as errors in every requested window. Timestamped damage counts only inside [start,end).",
        "Require first heartbeat <= start and end <= last heartbeat. No heartbeat or period leaves coverage unknown absent known damage.",
        "Duplicate valid frames on an expected slot disprove coverage without increasing record_errors. All valid in-window frames count toward the cap.",
        "CSV uses UTF-8 with optional BOM and LF or CRLF. Unreadable files leave record_errors and coverage unknown.",
        "Descriptive timestamps are null. UTC accepts Z or +00:00 with optional fractional seconds and calendar seconds 00-59."
    };
    int status = 0;
    try {
        string input((istreambuf_iterator<char>(cin)),istreambuf_iterator<char>());
        Json root = Parser{input}.parse();
        const auto& task = root.field("task").as<string>();
        if (task != "assess" && task != "adapter") throw runtime_error("invalid task");
        for (const auto& c : root.field("cases").as<Array>()) {
            Json id;
            try {
                id = c.field("id");
                const auto& name = id.as<string>();
                auto terminal = terminalStatus(c);
                if (task == "adapter") results.push_back(adapter(c,name,terminal));
                else results.emplace_back(Object{{"id",id},{"assessment",assess(construct(c.field("bundle")),terminal)}});
            } catch (const exception& ex) {
                results.emplace_back(Object{{"id",id},{"error",ex.what()}});
            }
        }
    } catch (const exception& ex) {
        notes.emplace_back(ex.what());
        status = 1;
    }
    emit(cout,Object{{"language","cpp"},{"results",move(results)},{"notes",move(notes)}});
    cout << '\n';
    return status;
}
