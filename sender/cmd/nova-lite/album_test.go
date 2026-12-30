package main

import (
	"bytes"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeFixture(t *testing.T, path string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("0123456789"), 0600); err != nil {
		t.Fatal(err)
	}
}
func get(a *album, path string) *httptest.ResponseRecorder {
	w := httptest.NewRecorder()
	req := httptest.NewRequest("GET", path, nil)
	a.ServeHTTP(w, req)
	return w
}
func scanOK(t *testing.T, a *album) {
	t.Helper()
	if err := a.refresh(); err != nil {
		t.Fatal(err)
	}
}
func TestCardScan(t *testing.T) {
	root := t.TempDir()
	x := filepath.Join(root, "A", "DCIM")
	y := filepath.Join(root, "B", "DCIM")
	for _, name := range []string{"A/DCIM/100/test.jpg", "A/DCIM/100/test.MOV", "B/DCIM/100/test.JPG", "A/DCIM/.skip.jpg", "A/DCIM/100/deep/z.JPG", "A/DCIM/unrelated.txt", "A/DCIM/.hidden/x.JPG"} {
		writeFixture(t, filepath.Join(root, name))
	}
	if err := os.Symlink(filepath.Join(x, "unrelated.txt"), filepath.Join(x, "link.JPG")); err != nil {
		t.Fatal(err)
	}
	if _, e := newAlbum([]string{x, x}, false); e == nil {
		t.Fatal("duplicate root")
	}
	for _, pair := range []bool{false, true} {
		a, e := newAlbum([]string{x, y}, pair)
		if e != nil {
			t.Fatal(e)
		}
		scanOK(t, a)
		if len(a.view.Files) != 3 || len(a.view.Ledger) == 1 != pair {
			t.Fatal(a.view)
		}
		resp := get(a, "/api/list")
		if resp.Code != 200 || strings.Contains(resp.Body.String(), "test") || strings.Contains(resp.Body.String(), root) {
			t.Fatal("metadata leak")
		}
		if pair {
			rec := a.view.Ledger[0]
			for _, m := range a.view.Files {
				if m.id == rec["p"] || m.id == rec["fv"] {
					if m.key[0] != '1' {
						t.Fatal("cross card")
					}
				}
			}
			writeFixture(t, filepath.Join(x, "100/test.mp4"))
			scanOK(t, a)
			scanOK(t, a)
			if len(a.view.Ledger) != 0 {
				t.Fatal("ambiguous clip")
			}
		}
	}
}
func TestReplaceAndRemove(t *testing.T) {
	x := filepath.Join(t.TempDir(), "DCIM")
	file := filepath.Join(x, "100/one.MOV")
	writeFixture(t, file)
	a, e := newAlbum([]string{x}, false)
	if e != nil {
		t.Fatal(e)
	}
	scanOK(t, a)
	id := a.view.Files[0].Path
	uri := "/api/file?p=" + id
	w := httptest.NewRecorder()
	req := httptest.NewRequest("GET", uri, nil)
	req.Header.Set("Range", "bytes=5-")
	a.ServeHTTP(w, req)
	if w.Code != 206 || !bytes.Equal(w.Body.Bytes(), []byte("56789")) {
		t.Fatal(w.Code)
	}
	for _, path := range []string{"/api/file?p=../one.MOV", uri + "&p=" + id, "/api/file?p=/etc/passwd"} {
		if get(a, path).Code != 404 {
			t.Fatal(path)
		}
	}
	if err := os.Rename(file, file+".saved"); err != nil {
		t.Fatal(err)
	}
	writeFixture(t, file)
	if get(a, uri).Code != 503 {
		t.Fatal("stale handle")
	}
	scanOK(t, a)
	if len(a.view.Files) != 0 {
		t.Fatal("published before stable")
	}
	scanOK(t, a)
	if len(a.view.Files) != 1 || get(a, uri).Code != 404 {
		t.Fatal("reused old alias")
	}
	if e := os.Rename(x, x+".removed"); e != nil {
		t.Fatal(e)
	}
	if a.refresh() == nil || get(a, "/api/list").Code != 503 {
		t.Fatal("incomplete view")
	}
	if e := os.Rename(x+".removed", x); e != nil {
		t.Fatal(e)
	}
	scanOK(t, a)
	if get(a, "/api/list").Code != 503 {
		t.Fatal("premature publication")
	}
	scanOK(t, a)
	if len(a.view.Files) != 1 || get(a, "/api/list").Code != 200 {
		t.Fatal("recovery")
	}
}

func TestCaptureRecords(t *testing.T) {
	root := filepath.Join(t.TempDir(), "DCIM")
	for _, f := range []string{"a.JPG", "pre.MOV", "post.MP4"} {
		writeFixture(t, filepath.Join(root, f))
	}
	a, err := newAlbum([]string{root}, false)
	if err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{
		`[{"card":2,"photo":"a.JPG","past":"pre.MOV"}]`,
		`[{"card":1,"photo":"a.JPG","past":"../pre.MOV"}]`,
		`[{"card":1,"photo":"a.JPG","past":"pre.MOV","future":"pre.MOV"}]`,
		`[{"card":1,"photo":"pre.MOV","past":"a.JPG"}]`,
	} {
		if a.readLedger(strings.NewReader(bad)) == nil {
			t.Fatal(bad)
		}
	}
	if e := a.readLedger(strings.NewReader(`[{"card":1,"photo":"a.JPG","past":"pre.MOV","future":"post.MP4"}]`)); e != nil {
		t.Fatal(e)
	}
	scanOK(t, a)
	if len(a.view.Ledger) != 1 || len(a.view.Ledger[0]) != 3 {
		t.Fatal(a.view.Ledger)
	}
	if e := os.Remove(filepath.Join(root, "pre.MOV")); e != nil {
		t.Fatal(e)
	}
	scanOK(t, a)
	if len(a.view.Ledger) != 0 {
		t.Fatal("partial pair")
	}
}
