package main

import (
	"encoding/json"
	"math"
	"os"
	"strconv"
	"strings"
	"time"
)

var notes = []string{
	"basis_refs 使用文件名、半开槽位窗口及周期和数量、闭区间心跳范围、零错误计数。",
	"无合法时间戳的损坏行无法排除，保守计入本文件的每个请求窗口。",
	"要求首心跳 <= start 且 end <= 末心跳，start 纳入槽位，end 排除。缺少心跳或有效周期时无法证明覆盖。",
	"同槽多条合法帧使覆盖为 false，不增加 record_errors，计入上限的合法帧总数。",
	"按 UTF-8 读取，可带 BOM，兼容 LF、CRLF 和 CR 换行。",
}

type bundle struct {
	Source   *bool    `json:"source_exhausted"`
	Errors   *int     `json:"record_errors"`
	Coverage *bool    `json:"scope_coverage_proven"`
	Pages    *bool    `json:"results_exhausted"`
	More     *bool    `json:"cap_has_more"`
	Refs     []string `json:"basis_refs"`
	Start    *string  `json:"declared_start"`
	End      *string  `json:"declared_end"`
	First    *string  `json:"observed_first"`
	Last     *string  `json:"observed_last"`
}

type assessment struct {
	Status       string   `json:"fetch_status"`
	Truncated    bool     `json:"is_truncated"`
	Complete     bool     `json:"complete_for_requested_scope"`
	Category     string   `json:"completeness_category"`
	Basis        string   `json:"completeness_basis"`
	Deficiencies []string `json:"deficiencies"`
}

type result struct {
	ID         string      `json:"id"`
	Bundle     *bundle     `json:"bundle,omitempty"`
	Assessment *assessment `json:"assessment,omitempty"`
	Error      string      `json:"error,omitempty"`
}

func ptr[T any](v T) *T { return &v }
func yes(v *bool) bool  { return v != nil && *v }

func utc(s string) (time.Time, bool) {
	// time.Parse also accepts one-digit hours and a decimal comma.
	if len(s) < 20 || s[13] != ':' || strings.Contains(s, ",") ||
		!(strings.HasSuffix(s, "Z") || strings.HasSuffix(s, "+00:00")) {
		return time.Time{}, false
	}
	t, err := time.Parse(time.RFC3339, s)
	return t.UTC(), err == nil
}

func construct(raw json.RawMessage) (bundle, string) {
	var b bundle
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || fields == nil {
		return b, "bundle must be an object"
	}
	// RawMessage distinguishes an absent key from explicit null. Decoding
	// straight to *int rejects floats (including 1.0), strings and booleans.
	for _, gate := range []struct {
		name string
		dst  any
	}{
		{"source_exhausted", &b.Source}, {"record_errors", &b.Errors},
		{"scope_coverage_proven", &b.Coverage}, {"results_exhausted", &b.Pages},
		{"cap_has_more", &b.More},
	} {
		v, ok := fields[gate.name]
		if !ok {
			return b, "missing " + gate.name
		}
		if json.Unmarshal(v, gate.dst) != nil {
			return b, "invalid " + gate.name
		}
	}
	if b.Errors != nil && *b.Errors < 0 {
		return b, "record_errors must be nonnegative"
	}
	if v, ok := fields["basis_refs"]; ok {
		var refs []*string
		if json.Unmarshal(v, &refs) != nil || refs == nil {
			return b, "basis_refs must be a string array"
		}
		for _, ref := range refs {
			if ref == nil {
				return b, "invalid basis_refs entry"
			}
			b.Refs = append(b.Refs, *ref)
		}
	}
	if yes(b.Coverage) && len(b.Refs) == 0 {
		return b, "proven coverage requires nonempty basis_refs"
	}
	for _, field := range []struct {
		name string
		dst  **string
	}{
		{"declared_start", &b.Start}, {"declared_end", &b.End},
		{"observed_first", &b.First}, {"observed_last", &b.Last},
	} {
		v, ok := fields[field.name]
		if !ok {
			continue
		}
		if json.Unmarshal(v, field.dst) != nil {
			return b, "invalid " + field.name
		}
		if *field.dst != nil {
			if _, ok := utc(**field.dst); !ok {
				return b, "invalid UTC RFC3339 " + field.name
			}
		}
	}
	return b, ""
}

// deficiencies lists every unmet gate in the fixed Wire v0.2 order (SPEC §3.3).
// The result is always non-nil so it encodes as [] when all gates pass.
func deficiencies(b bundle) []string {
	out := []string{}
	if !yes(b.Source) {
		out = append(out, "source_scan_incomplete")
	}
	if b.Errors == nil || *b.Errors != 0 {
		out = append(out, "record_errors")
	}
	if !yes(b.Coverage) {
		out = append(out, "scope_coverage_unproven")
	}
	if !yes(b.Pages) {
		out = append(out, "result_page_not_exhausted")
	}
	if b.More == nil {
		out = append(out, "result_limit_unknown")
	} else if *b.More {
		out = append(out, "result_limit_reached")
	}
	return out
}

func assess(b bundle, terminal *string) *assessment {
	if terminal != nil {
		return &assessment{
			Status:       *terminal,
			Truncated:    false,
			Complete:     false,
			Category:     *terminal,
			Basis:        *terminal,
			Deficiencies: []string{*terminal},
		}
	}
	defs := deficiencies(b)
	var category string
	switch {
	case b.Errors == nil || *b.Errors != 0:
		category = "record_errors"
	case !yes(b.Source):
		category = "source_scan_incomplete"
	case !yes(b.Coverage):
		category = "scope_coverage_unproven"
	case b.More == nil:
		return &assessment{
			Status:       "partial",
			Truncated:    true,
			Complete:     false,
			Category:     "result_limit_reached",
			Basis:        "result_limit_unknown",
			Deficiencies: defs,
		}
	case *b.More:
		category = "result_limit_reached"
	case !yes(b.Pages):
		category = "result_page_not_exhausted"
	default:
		return &assessment{
			Status:       "complete",
			Truncated:    false,
			Complete:     true,
			Category:     "complete",
			Basis:        "complete",
			Deficiencies: defs,
		}
	}
	return &assessment{
		Status:       "partial",
		Truncated:    true,
		Complete:     false,
		Category:     category,
		Basis:        category,
		Deficiencies: defs,
	}
}

type request struct {
	Path  string `json:"csv_path"`
	Start string `json:"start"`
	End   string `json:"end"`
	Limit *int   `json:"cap_limit"`
}

type capture struct {
	period              time.Duration
	firstBeat, lastBeat *time.Time
	frames              map[time.Time]int
	badFrames           []time.Time
	valid, errors       int
	failed              bool
}

func readCapture(data []byte, start, end time.Time) capture {
	c := capture{frames: make(map[time.Time]int)}
	text := strings.TrimPrefix(string(data), "\ufeff")
	text = strings.NewReplacer("\r\n", "\n", "\r", "\n").Replace(text)
	lines := strings.Split(strings.TrimSuffix(text, "\n"), "\n")
	for len(lines) > 0 && strings.HasPrefix(lines[0], "#") {
		line := strings.TrimSpace(lines[0])
		lines = lines[1:]
		if line == "# CAPTURE_ERROR" {
			c.failed = true
		}
		if value, ok := strings.CutPrefix(line, "# capture frame_period="); ok {
			c.period, _ = time.ParseDuration(value)
		}
	}
	if len(lines) > 0 && lines[0] == "kind,utc,payload" {
		lines = lines[1:]
	} else {
		c.errors++
	}
	for _, line := range lines {
		cols := strings.Split(line, ",")
		if len(cols) < 2 {
			c.errors++
			continue
		}
		t, ok := utc(cols[1])
		if !ok {
			c.errors++
			continue
		}
		if len(cols) == 3 && cols[0] == "heartbeat" && cols[2] == "" {
			if c.firstBeat == nil || t.Before(*c.firstBeat) {
				c.firstBeat = &t
			}
			if c.lastBeat == nil || t.After(*c.lastBeat) {
				c.lastBeat = &t
			}
			continue
		}
		if t.Before(start) || !t.Before(end) {
			continue
		}
		if cols[0] == "frame" {
			if len(cols) == 3 {
				n, err := strconv.ParseFloat(strings.TrimSpace(cols[2]), 64)
				if err == nil && !math.IsNaN(n) && !math.IsInf(n, 0) {
					c.frames[t]++
					c.valid++
					continue
				}
			}
			c.badFrames = append(c.badFrames, t)
		} else {
			c.errors++
		}
	}
	// Delay attribution until the heartbeat origin is known.
	for _, t := range c.badFrames {
		if c.firstBeat != nil && c.period > 0 && !t.Before(*c.firstBeat) && t.Sub(*c.firstBeat)%c.period == 0 {
			c.errors++
		}
	}
	return c
}

func (c capture) coverage(start, end time.Time) (*bool, int) {
	if c.failed || c.errors != 0 {
		return ptr(false), 0
	}
	if c.firstBeat == nil {
		return nil, 0
	}
	if start.Before(*c.firstBeat) || end.After(*c.lastBeat) {
		return ptr(false), 0
	}
	if c.period <= 0 {
		return nil, 0
	}
	// Round up to the first scheduled slot at or after start.
	slot := start
	if rem := start.Sub(*c.firstBeat) % c.period; rem != 0 {
		slot = start.Add(c.period - rem)
	}
	count := 0
	for ; slot.Before(end); slot = slot.Add(c.period) {
		if c.frames[slot] != 1 {
			return ptr(false), 0
		}
		count++
	}
	return ptr(true), count
}

func adapt(r request, terminal *string) (bundle, *string, string) {
	b := bundle{Source: ptr(false), Refs: []string{}, Start: &r.Start, End: &r.End}
	start, ok1 := utc(r.Start)
	end, ok2 := utc(r.End)
	if !ok1 || !ok2 || end.Before(start) {
		return b, nil, "invalid UTC window"
	}
	if r.Limit != nil && *r.Limit < 0 {
		return b, nil, "invalid cap_limit"
	}
	data, err := os.ReadFile(r.Path)
	if err != nil {
		if r.Limit == nil {
			b.Pages, b.More = ptr(true), ptr(false)
		}
		return b, ptr("failed"), ""
	}
	c := readCapture(data, start, end)
	b.Source, b.Errors = ptr(!c.failed), ptr(c.errors)
	more := r.Limit != nil && c.valid > *r.Limit
	b.More, b.Pages = ptr(more), ptr(!more)
	covered, count := c.coverage(start, end)
	b.Coverage = covered
	if yes(covered) {
		path := strings.ReplaceAll(r.Path, "\\", "/")
		b.Refs = []string{
			"file:" + path[strings.LastIndex(path, "/")+1:],
			"slots:[" + r.Start + "," + r.End + ")/" + c.period.String() + " count=" + strconv.Itoa(count),
			"heartbeat:[" + c.firstBeat.Format(time.RFC3339Nano) + "," + c.lastBeat.Format(time.RFC3339Nano) + "]",
			"record_errors=0",
		}
	}
	return b, terminal, ""
}

func process(task string, raw json.RawMessage) result {
	var entry struct {
		ID       string          `json:"id"`
		Bundle   json.RawMessage `json:"bundle"`
		Terminal json.RawMessage `json:"terminal_status"`
	}
	if json.Unmarshal(raw, &entry) != nil {
		return result{Error: "invalid case"}
	}
	out := result{ID: entry.ID}
	var terminal *string
	if entry.Terminal != nil && (json.Unmarshal(entry.Terminal, &terminal) != nil ||
		(terminal != nil && *terminal != "failed" && *terminal != "denied")) {
		out.Error = "invalid terminal_status"
		return out
	}
	var b bundle
	switch task {
	case "assess":
		b, out.Error = construct(entry.Bundle)
	case "adapter":
		var r request
		if json.Unmarshal(raw, &r) != nil {
			out.Error = "invalid adapter request"
			return out
		}
		b, terminal, out.Error = adapt(r, terminal)
		if out.Error == "" {
			out.Bundle = &b
		}
	default:
		out.Error = "invalid task"
	}
	if out.Error == "" {
		out.Assessment = assess(b, terminal)
	}
	return out
}

func main() {
	var input struct {
		Task  string            `json:"task"`
		Cases []json.RawMessage `json:"cases"`
	}
	var buf strings.Builder
	_, err := os.Stdin.WriteTo(&buf)
	if err != nil || json.Unmarshal([]byte(buf.String()), &input) != nil {
		os.Stderr.WriteString("invalid JSON input\n")
		os.Exit(1)
	}
	results := make([]result, len(input.Cases))
	for i, raw := range input.Cases {
		results[i] = process(input.Task, raw)
	}
	if err := json.NewEncoder(os.Stdout).Encode(map[string]any{"language": "go", "results": results, "notes": notes}); err != nil {
		os.Exit(1)
	}
}
