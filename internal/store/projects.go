package store

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// SessionRef is one entry of a README's sessions: list.
type SessionRef struct{ Name, ID string }

// Project is a project or a sub-project, read from its folder's README.md.
type Project struct {
	ID          string // "<project>" or "<project>/<slug>"
	Parent      string // "" for a top-level project
	Dir         string
	Label       string // the README's first heading, else the folder name
	Description string
	Status      string
	Type        string
	Category    string
	Tags        []string
	Repo        string
	Sessions    []SessionRef
	Closed      bool
}

// ListProjects returns the top-level projects, sorted by ID. A missing Projects folder has none.
func ListProjects() ([]Project, error) {
	dir, err := ProjectsDir()
	if err != nil {
		return nil, err
	}
	names, err := folders(dir)
	if err != nil {
		return nil, err
	}
	projects := make([]Project, 0, len(names))
	for _, name := range names {
		p, err := readProject(filepath.Join(dir, name), name, "")
		if err != nil {
			return nil, err
		}
		projects = append(projects, p)
	}
	return projects, nil
}

// SubProjects returns a project's sub-projects, sorted by ID, done and closed ones included.
func SubProjects(id string) ([]Project, error) {
	parent, err := ReadProject(id)
	if err != nil {
		return nil, err
	}
	if parent.Parent != "" {
		return nil, fmt.Errorf("%s is a sub-project; sub-projects don't nest", id)
	}
	names, err := folders(filepath.Join(parent.Dir, "sub"))
	if err != nil {
		return nil, err
	}
	subs := make([]Project, 0, len(names))
	for _, name := range names {
		p, err := readProject(filepath.Join(parent.Dir, "sub", name), id+"/"+name, id)
		if err != nil {
			return nil, err
		}
		subs = append(subs, p)
	}
	return subs, nil
}

// ReadProject reads a project ("<project>") or a sub-project ("<project>/<slug>").
func ReadProject(id string) (Project, error) {
	dir, err := ProjectsDir()
	if err != nil {
		return Project{}, err
	}
	parts := strings.Split(id, "/")
	for _, part := range parts {
		if !validName(part) {
			return Project{}, fmt.Errorf("no project %q", id)
		}
	}
	var path, parent string
	switch len(parts) {
	case 1:
		path = filepath.Join(dir, parts[0])
	case 2:
		path, parent = filepath.Join(dir, parts[0], "sub", parts[1]), parts[0]
	default:
		return Project{}, fmt.Errorf("no project %q", id)
	}
	if info, err := os.Stat(path); err != nil || !info.IsDir() {
		return Project{}, fmt.Errorf("no project %q", id)
	}
	return readProject(path, id, parent)
}

// validName is a folder name roost treats as a project or sub-project.
func validName(name string) bool {
	return name != "" && name[0] != '_' && name[0] != '.'
}

// folders lists the project folders in dir, sorted, skipping files and names starting with _ or .
// A missing dir has none.
func folders(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var names []string
	for _, e := range entries {
		if !validName(e.Name()) {
			continue
		}
		if info, err := os.Stat(filepath.Join(dir, e.Name())); err == nil && info.IsDir() {
			names = append(names, e.Name())
		}
	}
	sort.Strings(names)
	return names, nil
}

func readProject(dir, id, parent string) (Project, error) {
	p := Project{ID: id, Parent: parent, Dir: dir, Label: filepath.Base(dir)}
	data, err := os.ReadFile(filepath.Join(dir, "README.md"))
	if err != nil && !os.IsNotExist(err) {
		return p, err
	}
	fm, body := ParseFrontmatter(string(data))
	p.Description = str(fm["description"])
	if p.Description == "" {
		p.Description = str(fm["summary"])
	}
	p.Status = str(fm["status"])
	p.Type = str(fm["type"])
	p.Category = str(fm["category"])
	p.Repo = str(fm["repo"])
	p.Tags = strList(fm["tags"])
	p.Sessions = sessionRefs(fm["sessions"])
	if label := heading(body); label != "" {
		p.Label = label
	}
	status := strings.ToLower(p.Status)
	if parent == "" {
		p.Closed = status == "closed" || closedMarker(id)
	} else {
		p.Closed = status == "closed" || status == "done"
	}
	return p, nil
}

// closedMarker reports whether ~/.roost/_done/<id>.md exists.
func closedMarker(id string) bool {
	home, err := RoostHome()
	if err != nil {
		return false
	}
	_, err = os.Stat(filepath.Join(home, "_done", id+".md"))
	return err == nil
}

// heading is the first "# " heading outside ``` and ~~~ fences.
func heading(body string) string {
	fence := ""
	for _, line := range strings.Split(body, "\n") {
		trimmed := strings.TrimSpace(line)
		for _, f := range []string{"```", "~~~"} {
			if strings.HasPrefix(trimmed, f) {
				switch fence {
				case "":
					fence = f
				case f:
					fence = ""
				}
			}
		}
		if fence != "" || strings.HasPrefix(trimmed, "```") || strings.HasPrefix(trimmed, "~~~") {
			continue
		}
		if title, ok := strings.CutPrefix(line, "# "); ok {
			if title = strings.TrimSpace(title); title != "" {
				return title
			}
		}
	}
	return ""
}

func str(v any) string {
	s, _ := v.(string)
	return s
}

// strList reads a list of strings; a plain "a, b" string is split on commas.
func strList(v any) []string {
	var out []string
	switch v := v.(type) {
	case []any:
		for _, item := range v {
			if s, ok := item.(string); ok && s != "" {
				out = append(out, s)
			}
		}
	case string:
		for _, part := range strings.Split(v, ",") {
			if s := strings.TrimSpace(part); s != "" {
				out = append(out, s)
			}
		}
	}
	return out
}

func sessionRefs(v any) []SessionRef {
	list, _ := v.([]any)
	var out []SessionRef
	for _, item := range list {
		if m, ok := item.(map[string]string); ok && m["id"] != "" {
			out = append(out, SessionRef{Name: m["name"], ID: m["id"]})
		}
	}
	return out
}
