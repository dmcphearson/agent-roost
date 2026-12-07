// Package store reads and writes Agent Roost's files: projects, sub-projects, notes, Handoffs and
// tasks under ~/.roost. It reads everything Python roost has written and writes only forms Python
// reads back the same.
package store

import (
	"encoding/json"
	"strings"
	"unicode"
)

// ParseFrontmatter splits a Markdown file into its frontmatter and body. The frontmatter is the
// block between a first line of "---" and the next "---" line. Values are strings, or []any lists
// whose items are strings or map[string]string. An empty value or "[]" is an empty list. Without an
// opening "---" the map is empty and the whole text is the body.
func ParseFrontmatter(text string) (map[string]any, string) {
	fm := map[string]any{}
	lines := strings.SplitAfter(text, "\n")
	if len(lines) == 0 || strings.TrimRight(lines[0], "\r\n") != "---" {
		return fm, text
	}
	var key string // the last top-level key, for indented list items under it
	i := 1
	for ; i < len(lines); i++ {
		line := strings.TrimRight(lines[i], "\r\n")
		if line == "---" {
			i++
			break
		}
		trimmed := strings.TrimSpace(line)
		if trimmed == "" || strings.HasPrefix(trimmed, "#") {
			continue
		}
		if line[0] == ' ' || line[0] == '\t' {
			addListLine(fm, key, trimmed)
			continue
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		key = strings.TrimSpace(k)
		fm[key] = scalar(strings.TrimSpace(v))
	}
	return fm, strings.Join(lines[min(i, len(lines)):], "")
}

// addListLine adds an indented line to the list under key: "- k: v" starts a map, "k: v" adds to
// the last map, and "- x" appends a string.
func addListLine(fm map[string]any, key, line string) {
	list, ok := fm[key].([]any)
	if key == "" || !ok {
		return
	}
	if item, isItem := strings.CutPrefix(line, "-"); isItem {
		item = strings.TrimSpace(item)
		if k, v, ok := strings.Cut(item, ":"); ok && !strings.HasPrefix(item, `"`) {
			fm[key] = append(list, map[string]string{strings.TrimSpace(k): unquote(strings.TrimSpace(v))})
		} else {
			fm[key] = append(list, unquote(item))
		}
		return
	}
	k, v, ok := strings.Cut(line, ":")
	if !ok || len(list) == 0 {
		return
	}
	if m, isMap := list[len(list)-1].(map[string]string); isMap {
		m[strings.TrimSpace(k)] = unquote(strings.TrimSpace(v))
	}
}

// scalar reads a top-level value: an empty value or a [flow, list] is a list, anything else a string.
func scalar(v string) any {
	if v == "" {
		return []any{}
	}
	if strings.HasPrefix(v, "[") && strings.HasSuffix(v, "]") {
		inner := strings.TrimSpace(v[1 : len(v)-1])
		list := []any{}
		if inner == "" {
			return list
		}
		for _, part := range strings.Split(inner, ",") {
			if p := strings.TrimSpace(part); p != "" {
				list = append(list, unquote(p))
			}
		}
		return list
	}
	return unquote(v)
}

// unquote decodes a "JSON string" or a 'single-quoted' one (” is '); other text is returned as is.
func unquote(v string) string {
	if strings.HasPrefix(v, `"`) {
		var s string
		if json.Unmarshal([]byte(v), &s) == nil {
			return s
		}
		return v
	}
	if len(v) >= 2 && v[0] == '\'' && v[len(v)-1] == '\'' {
		return strings.ReplaceAll(v[1:len(v)-1], "''", "'")
	}
	return v
}

// YAMLText is how a frontmatter value is written: plain when it is a simple run of words, else a
// JSON string with non-ASCII characters kept. It writes what Python roost writes for the same value.
func YAMLText(s string) string {
	if plain(s) {
		return s
	}
	var b strings.Builder
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(s)
	return strings.TrimSuffix(b.String(), "\n")
}

// plain matches Python's [A-Za-z0-9][\w .()/+&,'@-]* with no trailing space, where \w is Unicode.
func plain(s string) bool {
	if s == "" || strings.HasSuffix(s, " ") {
		return false
	}
	first := s[0]
	if !(first >= 'A' && first <= 'Z' || first >= 'a' && first <= 'z' || first >= '0' && first <= '9') {
		return false
	}
	for _, r := range s[1:] {
		if r == '_' || unicode.IsLetter(r) || unicode.IsDigit(r) || unicode.IsNumber(r) || unicode.IsMark(r) {
			continue
		}
		if !strings.ContainsRune(" .()/+&,'@-", r) {
			return false
		}
	}
	return true
}
