package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Paths never come from HTTP. A changed file gets a new session ID so a
// resumed request cannot silently switch to the next image at the same path.
type media struct {
	Name                   string `json:"n"`
	Path                   string `json:"p"`
	Size                   int64  `json:"s"`
	Time                   int64  `json:"t"`
	key, group, ext, local string
	info                   os.FileInfo
	id                     int
	video                  bool
}
type listing struct {
	OK     bool             `json:"ok"`
	Files  []*media         `json:"files"`
	Ledger []map[string]int `json:"ledger"`
	Config map[string]int   `json:"live_cfg"`
}

type album struct {
	records          []pairRecord
	roots            []string
	pair             bool
	mu               sync.RWMutex
	previous         map[string]*media
	index            map[string]*media
	view             listing
	serial, revision int
	busy             bool
	changed          chan struct{}
	preview          chan struct{}
}

func newAlbum(roots []string, pair bool) (*album, error) {
	if len(roots) < 1 || len(roots) > 2 {
		return nil, errors.New("select one or two DCIM directories")
	}
	a := &album{roots: roots, pair: pair, changed: make(chan struct{}), preview: make(chan struct{}, 1)}
	var prior os.FileInfo
	for _, root := range roots {
		st, e := os.Lstat(filepath.Clean(root))
		if e != nil || !st.IsDir() || !strings.EqualFold(filepath.Base(root), "DCIM") || prior != nil && os.SameFile(prior, st) {
			return nil, errors.New("expected distinct DCIM directories")
		}
		prior = st
	}
	// Require matching observations on consecutive scans before publishing.
	if err := a.refresh(); err != nil {
		return nil, err
	}
	return a, nil
}

func same(m *media, st os.FileInfo) bool {
	return m != nil && os.SameFile(m.info, st) && m.Size == st.Size() && m.info.ModTime().Equal(st.ModTime())
}
func mediaKey(card int, path string) string { return fmt.Sprintf("%d/%s", card, path) }
func (a *album) scan() (map[string]*media, error) {
	result := make(map[string]*media)
	for i, root := range a.roots {
		err := filepath.WalkDir(root, func(path string, d os.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if path == root {
				if !d.IsDir() {
					return errors.New("card unavailable")
				}
				return nil
			}
			if d.IsDir() {
				if filepath.Dir(path) != filepath.Clean(root) || strings.HasPrefix(d.Name(), ".") {
					return filepath.SkipDir
				}
				return nil
			}
			if !d.Type().IsRegular() || strings.HasPrefix(d.Name(), ".") {
				return nil
			}
			ext := strings.ToUpper(filepath.Ext(path))
			video := ext == ".MOV" || ext == ".MP4"
			if !video && ext != ".JPG" && ext != ".JPEG" {
				return nil
			}
			st, e := d.Info()
			if e != nil {
				return e
			}
			if !st.Mode().IsRegular() || st.Size() == 0 {
				return nil
			}
			if len(result) >= 8192 {
				return errors.New("too many media files")
			}
			key := mediaKey(i+1, path)
			group := fmt.Sprintf("%d/%s/%s", i+1, filepath.Dir(path), strings.ToUpper(strings.TrimSuffix(d.Name(), filepath.Ext(path))))
			result[key] = &media{key: key, group: group, info: st, ext: ext, video: video, Time: st.ModTime().Unix(), Size: st.Size(), local: path}
			return nil
		})
		if err != nil {
			return nil, err
		}
	}
	return result, nil
}

// Called by one polling goroutine. Existing HTTP readers retain an immutable snapshot.
func (a *album) refresh() error {
	scanned, err := a.scan()
	a.mu.Lock()
	defer a.mu.Unlock()
	if err != nil {
		a.busy = true
		a.previous = nil
		return err
	}
	next := make(map[string]*media)
	changed := false
	keys := make([]string, 0, len(scanned))
	for key := range scanned {
		keys = append(keys, key)
	}
	sort.Slice(keys, func(i, j int) bool {
		x, y := scanned[keys[i]], scanned[keys[j]]
		if x.Time != y.Time {
			return x.Time < y.Time
		}
		return keys[i] < keys[j]
	})
	for _, key := range keys {
		m := scanned[key]
		old := a.previous[key]
		if !same(old, m.info) {
			continue
		}
		if old.id == 0 {
			// Keep adjacent IDs apart so Lite never infers a pair from numbering.
			a.serial += 10
			m.id = a.serial
			changed = true
		} else {
			m.id = old.id
		}
		// Include an opaque version so old client cache entries cannot alias a different file after restart.
		if old.id != 0 {
			m.Name = old.Name
		} else {
			tag := sha256.Sum256([]byte(fmt.Sprintf("%s/%d/%d", key, m.Size, m.info.ModTime().UnixNano())))
			m.Name = fmt.Sprintf("C%c_%x_%d%s", key[0], tag[:8], m.id, m.ext)
		}
		m.Path = "DCIM/" + m.Name
		next[m.Path] = m
	}
	a.previous = scanned
	if a.busy && len(next) < len(scanned) {
		return nil
	}
	if !changed && len(next) == len(a.index) && a.view.OK {
		a.busy = false
		return nil
	}
	view := listing{OK: true, Files: []*media{}, Ledger: a.ledgerEntries(), Config: map[string]int{"ready": 1, "missed": 0, "base_seq": 0}}
	groups := map[string][]*media{}
	for _, m := range next {
		view.Files = append(view.Files, m)
		groups[m.group] = append(groups[m.group], m)
	}
	sort.Slice(view.Files, func(i, j int) bool { return view.Files[i].id > view.Files[j].id })
	if a.pair {
		for _, g := range groups {
			if len(g) != 2 || g[0].video == g[1].video {
				continue
			}
			photo, clip := g[0], g[1]
			if photo.video {
				photo, clip = clip, photo
			}
			if clip.Size <= 400000000 {
				view.Ledger = append(view.Ledger, map[string]int{"p": photo.id, "fv": clip.id})
			}
		}
	}
	sort.Slice(view.Ledger, func(i, j int) bool { return view.Ledger[i]["p"] < view.Ledger[j]["p"] })
	a.index = next
	a.view = view
	a.busy = false
	a.revision++
	close(a.changed)
	a.changed = make(chan struct{})
	return nil
}

func (a *album) watch(ctx context.Context) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			_ = a.refresh()
		}
	}
}

func (a *album) events(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	// The Lite app parses the raw socket itself and expects unchunked SSE.
	w.Header().Set("Transfer-Encoding", "identity")
	rc := http.NewResponseController(w)
	timer := time.NewTicker(8 * time.Second)
	defer timer.Stop()
	event := "hello"
	for {
		a.mu.RLock()
		seq, changed := a.revision, a.changed
		a.mu.RUnlock()
		if e := rc.SetWriteDeadline(time.Now().Add(15 * time.Second)); e != nil && !errors.Is(e, http.ErrNotSupported) {
			return
		}
		if _, e := fmt.Fprintf(w, "event: %s\ndata: {\"seq\":%d}\n\n", event, seq); e != nil {
			return
		}
		if rc.Flush() != nil {
			return
		}
		select {
		case <-r.Context().Done():
			return
		case <-changed:
			event = "shot"
		case <-timer.C:
			event = "hello"
		}
	}
}

func (a *album) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if r.Method != "GET" && r.Method != "HEAD" {
		w.WriteHeader(405)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	if r.URL.Path == "/api/ping" {
		io.WriteString(w, `{"ok":true,"mode":"dcim","ver":"nova-lite"}`)
		return
	}
	if r.URL.Path == "/api/events" && r.Method == "GET" {
		a.events(w, r)
		return
	}
	q := r.URL.Query()["p"]
	a.mu.RLock()
	view, busy := a.view, a.busy
	var m *media
	if len(q) == 1 {
		m = a.index[q[0]]
	}
	a.mu.RUnlock()
	if busy || !view.OK {
		w.WriteHeader(503)
		io.WriteString(w, `{"ok":false,"busy":true}`)
		return
	}
	if r.URL.Path == "/api/list" {
		json.NewEncoder(w).Encode(view)
		return
	}
	if m == nil || (r.URL.Path != "/api/file" && r.URL.Path != "/api/thumb") {
		w.WriteHeader(404)
		return
	}
	f, e := a.open(m)
	if e != nil {
		w.WriteHeader(503)
		return
	}
	defer f.Close()
	if r.URL.Path == "/api/thumb" {
		if m.video {
			w.WriteHeader(404)
			return
		}
		select {
		case a.preview <- struct{}{}:
			defer func() { <-a.preview }()
		default:
			w.WriteHeader(503)
			return
		}
		g, e := selected(f, m.Size)
		if e != nil {
			w.WriteHeader(422)
			return
		}
		w.Header().Set("Content-Type", "image/jpeg")
		http.ServeContent(w, r, "preview.jpg", time.Time{}, bytes.NewReader(g.thumb))
		return
	}
	if len(r.Header.Values("Range")) > 1 || strings.Contains(r.Header.Get("Range"), ",") {
		w.WriteHeader(416)
		return
	}
	mime := "image/jpeg"
	if m.ext == ".MOV" {
		mime = "video/quicktime"
	} else if m.video {
		mime = "video/mp4"
	}
	w.Header().Set("Content-Type", mime)
	http.ServeContent(w, r, m.Name, time.Time{}, io.NewSectionReader(f, 0, m.Size))
}

// Resolve each component relative to an open directory without following symlinks.
func (a *album) open(m *media) (*os.File, error) {
	root := filepath.Clean(a.roots[int(m.key[0]-'1')])
	rel, e := filepath.Rel(root, m.local)
	if e != nil || !filepath.IsLocal(rel) {
		return nil, errors.New("invalid selection")
	}
	flags := syscall.O_RDONLY | syscall.O_CLOEXEC | syscall.O_NOFOLLOW | syscall.O_NONBLOCK
	fd, e := syscall.Open(root, flags|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, e
	}
	for _, part := range strings.Split(rel, "/") {
		next, e := syscall.Openat(fd, part, flags, 0)
		syscall.Close(fd)
		if e != nil {
			return nil, e
		}
		fd = next
	}
	f := os.NewFile(uintptr(fd), "media")
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || !same(m, st) {
		f.Close()
		return nil, errors.New("selection changed")
	}
	return f, nil
}
