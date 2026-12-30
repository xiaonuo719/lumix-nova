package main

import (
	"bytes"
	"context"
	"image"
	"image/jpeg"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const peers = `{"event":"ready"}
{"event":"receiver","id":"ab12","name":"iPhone","address":"[fe80::1%4]:8770"}
{"event":"receiver","id":"ab12","name":"iPhone"}
{"event":"receiver","id":"cd34","name":"iPhone"}
`

func TestBrowse(t *testing.T) {
	p, e := parse(strings.NewReader(peers))
	if e != nil || len(p) != 2 || p[1].ID != "cd34" {
		t.Fatal(p, e)
	}
	for _, bad := range []string{"", "oops", `{"event":"receiver","id":"-x"}`, `{"event":"receiver","id":"a\nb"}`} {
		if _, e := parse(strings.NewReader(bad)); e == nil {
			t.Fatal(bad)
		}
	}
}
func sample(t *testing.T) string {
	path := filepath.Join(t.TempDir(), "A B.JPG")
	f, e := os.Create(path)
	if e != nil {
		t.Fatal(e)
	}
	if e = jpeg.Encode(f, image.NewRGBA(image.Rect(0, 0, 8, 8)), nil); e != nil {
		t.Fatal(e)
	}
	f.Close()
	return path
}
func TestFlow(t *testing.T) {
	path := sample(t)
	for _, c := range []struct {
		input string
		sent  bool
		fail  bool
		ok    bool
	}{
		{"2\nYES\n", true, false, true}, {"1\nNO\n", false, false, false}, {"3\nYES\n", false, false, false}, {"2\nYES\n", true, true, false}, {"", false, false, false}} {
		dir := t.TempDir()
		bin := filepath.Join(dir, "owly")
		t.Setenv("LOGFILE", filepath.Join(dir, "out"))
		script := "#!/bin/sh\ncase $1 in\nbrowse) cat <<'EOF2'\n" + peers + "EOF2\n;;\nsend) printf '%s\\n' \"$@\" > \"$LOGFILE\"; exit " + map[bool]string{true: "1", false: "0"}[c.fail] + ";;\n*) exit 2;; esac\n"
		if e := os.WriteFile(bin, []byte(script), 0700); e != nil {
			t.Fatal(e)
		}
		var out bytes.Buffer
		e := run(context.Background(), bin, path, strings.NewReader(c.input), &out, 1, time.Second)
		got, err := os.ReadFile(os.Getenv("LOGFILE"))
		if (e == nil) != c.ok || (err == nil) != c.sent || c.sent && string(got) != "send\n--to\ncd34\n--\n"+path+"\n" {
			t.Fatalf("%+v %v %s %s", c, e, got, out.String())
		}
	}
}

func TestChangedFile(t *testing.T) {
	path := sample(t)
	p, e := inspect(path)
	if e != nil {
		t.Fatal(e)
	}
	os.WriteFile(path, []byte("incomplete"), 0600)
	if send(context.Background(), "/bin/true", p, receiver{}, time.Second) == nil {
		t.Fatal("changed file accepted")
	}
}
func TestTimeout(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	os.WriteFile(bin, []byte("#!/bin/sh\nexec sleep 10\n"), 0700)
	p, e := inspect(sample(t))
	if e != nil {
		t.Fatal(e)
	}
	if send(context.Background(), bin, p, receiver{}, 50*time.Millisecond) != context.DeadlineExceeded {
		t.Fatal("missing timeout")
	}
}
func TestRadio(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	os.WriteFile(bin, []byte("#!/bin/sh\necho '{\"event\":\"ready\"}'\nexec sleep 20\n"), 0700)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	cleanup, e := startRadio(ctx, bin, cancel)
	if e != nil {
		t.Fatal(e)
	}
	cleanup()
	select {
	case <-ctx.Done():
	case <-time.After(time.Second):
		t.Fatal("radio still active")
	}
}
